# MarketPulse: System Design & Feasibility

Nov 10, 2026 · @Niket

## 1. Summary and goals

MarketPulse is feasible on free tiers, but only after 20 faults in v0.1 are fixed (section 10). The biggest ones: the pre-market run would fail every morning, holidays would look like data outages, the LLM budget would blow past Groq's free daily cap, and the scheduler and SQLite files would not survive on free hosting.

**Update Dec 3, 2026.** Build is still at v0.1. Four things changed since 10 Nov:

- **Daily ETL pipeline (new section 4A).** Data now flows extract → validate → load → features into Supabase, with 12 data-quality checks. The agents read only from the database and never fetch live.
- **Volatility forecasting (new section 4B).** The quant analyst now compares EWMA, GARCH(1,1), GJR-GARCH and a LightGBM model in a rolling backtest scored with QLIKE. Its alerts come from moves outside the forecast band instead of fixed thresholds.
- **Watchlist fix.** TATAMOTORS no longer exists. Since 24 Oct 2025 the old company trades as TMPV, and the commercial-vehicle arm has been listed as TMCV since 12 Nov 2025 ([source](https://hdfcsky.com/news/tata-motors-demerger-tata-motors-passenger-vehicles-begins-trading-under-new-symbol-tmpv)). The default list now uses TMPV.
- **New dates (section 13).** Build runs 4–19 Dec, the soak starts 15 Dec, and the event study lands after the 24–29 Dec trek. The open questions in section 14 now have defaults.

**Model change (11 Dec 2026).** Groq retired the Llama chat models this design was built on (llama-3.1-8b-instant, llama-3.3-70b-versatile, Llama 4 Scout) and Gemini 2.5 Flash-Lite is closed to new keys. The owner approved the replacements: `openai/gpt-oss-20b` for the analysts, `openai/gpt-oss-120b` for the critic and chat, `qwen/qwen3.8-27b` and `gemini-3.5-flash-lite` as overflow. Section 9.1 now uses the limits and token counts measured on the 11 Dec live run.

**What it is.** A multi-agent LangGraph workflow that watches a small list of NSE stocks twice each trading day. Three specialist agents (news, quant, filings) analyse each stock in parallel. A critic checks their work and can send it back, a human approves before high-severity alerts are emailed, and a reporter writes the brief.

**Who uses it.** Niket, as owner and approver, and a small invited list of brief readers. It is a private event-monitoring tool and a portfolio project, not a public product.

**Definition of done for v1:**

1. Runs unattended on real data twice per trading day for 5 straight trading days without a manual fix.
2. Every alert links to the exact news items, filings and numbers behind it.
3. High-severity alerts pause for approval on the dashboard and resume correctly.
4. Published evaluation: analyst accuracy on a hand-labelled set, against the rules baseline.
5. Deployed: public dashboard demo (demo mode), README, architecture doc, repo `NiKeT972/marketpulse`.

**Non-goals:** buy/sell calls, price targets or portfolio advice; intraday or real-time trading signals; more than about 15 stocks; paid data feeds; mobile app.

## 2. Architecture overview

Scheduled runs execute on GitHub Actions, everything is stored in one Supabase Postgres database, and the dashboard reaches it only through the API. No part depends on a free server staying awake.

&#91;embedded content: deployment · where each part runs\]

The run is the only part that writes market data; the API only reads it, records approvals and resumes paused runs from the shared checkpoints.

**One run, step by step:**

1. GitHub Actions starts the job; it checks the NSE calendar and its deadline, then records a `runs` row.
2. Ingestion upserts prices, news and filings and marks which items are new since the last run.
3. The supervisor plans one task per (ticker, agent) that has input; news and filings analysts run in parallel (2 at a time), and the quant step runs in code.
4. The critic reviews each ticker; if one analyst contradicts the others without support, it gets one redo with feedback.
5. Findings and verdicts are saved. If any verdict is high, the run pauses and the job ends; the checkpoint waits in Postgres.
6. You approve or reject on the dashboard; the API resumes the run from its checkpoint (or the expiry job closes it).
7. The reporter writes the brief, emails it, logs each sent alert's fingerprint, and marks the run done.

## 3. Agents and workflow

Six nodes do the work and only three of them call an LLM in the normal path. Numbers are always computed in code; LLMs only judge text and explain.

&#91;embedded content: LangGraph workflow · one run\]

The dashed line is the only loop and runs at most once; the approval pause happens only when a verdict is high.

| Node | Input | Output | LLM? | Model |
| --- | --- | --- | --- | --- |
| load\_data | run\_type, session\_date, tickers | one bundle per ticker: metrics, new news, new filings, stale flag | No | — |
| supervisor | bundles, critic requests | task list (ticker × agent), skipping agents with no input | No | — |
| news analyst | new headlines for one ticker, with source tier | signal, impact, confidence, summary, cited item IDs | Yes | openai/gpt-oss-20b |
| filings analyst | new NSE announcements for one ticker | event\_type, signal, impact, confidence, cited IDs | Yes | openai/gpt-oss-20b |
| quant analyst | price/volume metrics | signal, impact from the champion volatility forecast (4B) + a templated sentence | No (changed from v0.1) | — |
| critic | latest findings + metrics for one ticker | severity, direction, confidence, headline, rationale, revision requests | Only when any finding is medium+ or findings conflict | openai/gpt-oss-120b |
| approval gate | verdicts at or above the approval threshold | approve / reject / expired per ticker | No (human) | — |
| reporter | final verdicts | brief (markdown + HTML email), DB rows, email send | No | — |
| chat agent (separate graph) | a question + retrieved stored items | answer with citations | Yes | openai/gpt-oss-120b |

**Workflow state** (one LangGraph thread per run, `thread_id = run_id`): run\_id, run\_type, session\_date, tickers, bundles, tasks, findings (append-only list, one entry per attempt), revision\_round, verdicts, approvals, report, trace, token\_usage.

**Rules that make the loop safe:**

1. Parallel fan-out with `Send`, capped at 2 concurrent LLM calls (`max_concurrency`) so Groq's per-minute token limit is never burst.
2. The critic may send an analyst back only when it contradicts the others without support; at most 1 revision round in v1 (`MAX_REVISIONS=1`). The latest attempt per (ticker, agent) wins.
3. Every LLM output is a Pydantic object. Cited IDs are checked against the bundle; unknown IDs are dropped and the confidence capped at 0.5.
4. If an LLM call fails after retries, that agent falls back to rules and the finding is marked `method=rules`.
5. One ticker failing never fails the run: it gets an `error` verdict and the brief lists it.
6. Findings and verdicts are saved before the approval pause, so a run that is never approved still leaves a full record.

**Approval gate.** Its job is a publishing gate: every verdict appears on the private dashboard at once, but high-severity alerts are emailed to readers only after approval. Approval windows close at 09:10 IST for pre-market runs and 20:00 IST for post-close runs. An expired alert is not emailed and stays on the dashboard as `unreviewed`.

**Chat agent.** A separate small graph: embed the question → retrieve the top 8 stored news items, filings and verdicts for the named ticker and dates → answer only from them with citations, or say it doesn't know.

## 4. Data sources and ingestion

All three inputs are free; filings move from NSE's undocumented JSON API to NSE's official RSS feed, and every source has a defined failure behaviour.

| Input | Primary source | Fallback | When fetched | Failure behaviour |
| --- | --- | --- | --- | --- |
| Daily prices (OHLCV) | yfinance, one batched `download` for all tickers (`.NS` symbols) | NSE daily bhavcopy CSV (post-close only) | Each run | Retry 3× with backoff; ticker marked stale if the session's bar is missing |
| Company announcements | [NSE announcements RSS](https://www.nseindia.com/static/rss-feed) (all companies), filtered by company name and symbol | NSE JSON API (local runs only) | Each run | Run continues; filings agent skipped for that ticker; brief notes "filings unavailable" |
| News headlines | Google News RSS, one query per ticker using its configured aliases | None in v1 | Each run | Run continues; news agent skipped |

**Watchlist config** (a table, edited from the dashboard): symbol, display name, news aliases (e.g. ETERNAL → "Eternal Ltd", "Zomato"), alias words that must appear in a headline, active flag. Maximum 15 tickers in v1.

**Ingestion rules:**

1. **Idempotent upserts.** Prices by (ticker, day); news by URL hash; filings by (ticker, URL, published time).
2. **Novelty.** Each news item and filing records the run that first saw it. Analysts only receive items first seen since the previous successful run, so one story is not re-analysed every run.
3. **Relevance filter.** A headline is kept only if it contains one of the ticker's alias words. This stops generic names like "Eternal" from matching unrelated news.
4. **Source tiers.** 1 = exchange or regulator, 2 = major business outlet (allowlist), 3 = everything else. The tier is passed to the news analyst and shown in the brief.
5. **Timezones.** Everything is stored as UTC-aware timestamps and displayed in IST. RSS (GMT) and NSE (IST) times are converted at ingestion.
6. **Corporate actions.** Filings tagged as split, bonus or dividend set an `ex_date` flag; the quant analyst ignores moves on those dates.

**Demo mode** keeps the four fictional companies, so the public demo never invents news about real listed firms.

## 4A. Daily data pipeline and data quality

A scheduled ETL job loads every source into Supabase and checks it before any agent runs. Agents only read validated tables. A bad feed degrades one ticker and is logged; it never quietly reaches a prompt.

**Where it runs.** It's the first job of each run workflow on GitHub Actions. The agent job starts only if ETL succeeds (`needs: etl`). Prefect was considered and dropped: it adds a second service and account for no gain at two runs a day.

**Stages, in order:**

1. **Extract.** One batched yfinance download (`.NS` tickers plus `^INDIAVIX`), the NSE announcements RSS and Google News RSS per ticker. Post-close runs also pull the NSE bhavcopy CSV as a cross-check. Raw responses go to `raw_payloads` for 30 days so any run can be replayed.
2. **Validate.** Run the 12 checks below. Rows that fail an error-level check go to `quarantine`, not the clean tables.
3. **Load.** Idempotent upserts into `price_bars`, `news_items` and `filings`, with the keys from section 5. A re-run changes nothing.
4. **Features** (post-close only). Log returns, realised-vol estimators (squared return, Parkinson, 5- and 22-day) and India VIX, written to `features_daily`.
5. **Forecast** (post-close only). Fit or update the 4B models and write `vol_forecasts`. Weekly on Fridays, also re-score the backtest into `backtest_results` and re-pick each ticker's champion.
6. **Record.** One `etl_runs` row with counts in and out per stage, check results, duration and status.

Pre-market runs do steps 1–3 for news and filings only, since no new price bar exists before the open (fault F1).

**Data-quality checks.** "Error" marks that ticker not analysed for the run. "Warn" is logged and shown on the dashboard.

| # | Check | Rule | Level |
| --- | --- | --- | --- |
| DQ-1 | Freshness | Every active ticker has a bar for the expected session | Error |
| DQ-2 | Uniqueness | One row per (ticker, day); one news row per URL hash | Error |
| DQ-3 | OHLC sanity | 0 < low ≤ open, close ≤ high | Error |
| DQ-4 | Volume | Volume ≥ 0; zero volume on a trading day | Warn |
| DQ-5 | Calendar | Bars only on NSE trading days | Error |
| DQ-6 | Gaps | No missing sessions in the last 30; refill once from yfinance | Warn, then error |
| DQ-7 | Price jump | \|log return\| > 15% with no split, bonus or demerger filing → quarantine; with one → set ex-date flag | Error |
| DQ-8 | Cross-source | yfinance close vs bhavcopy close differs by > 0.5% | Warn |
| DQ-9 | Stale repeat | Same close and volume 3 sessions running | Error |
| DQ-10 | Timestamps | Timezone-aware, not in the future, inside the run window | Error |
| DQ-11 | Filing match rate | Share of NSE filings matched to a watchlist ticker; unmatched ones logged for alias fixes | Warn |
| DQ-12 | News volume | Today's count > 5× the ticker's 20-day median (a big event or a bad feed) | Warn |

The TMPV demerger is the real test case for DQ-7: its price series has a mechanical drop on the demerger date that must not look like a crash.

**Backfill.** `python -m app.cli etl backfill --since 2019-01-01` loads history once, then runs the same checks. It's idempotent, so running it twice is harmless. A ticker with under 500 clean sessions is excluded from forecasting.

**Seven new tables** (all permanent unless noted):

| Table | One row per | Key |
| --- | --- | --- |
| `etl_runs` | pipeline run | etl\_run\_id, linked to run\_id |
| `dq_results` | check per ticker per run | (etl\_run\_id, check, ticker) |
| `quarantine` | rejected row | (source, natural key, etl\_run\_id) |
| `raw_payloads` | raw response (kept 30 days) | (source, fetched\_at) |
| `features_daily` | ticker per day | (ticker, day) |
| `vol_forecasts` + `backtest_results` | forecast per ticker, day, model, horizon; score per ticker, model, window | (ticker, day, model, horizon); (ticker, model, window\_end) |

At 15 tickers × 7 years × 5 models this is about 130K forecast rows, under 30 MB. That's still far inside Supabase's 500 MB.

## 4B. Volatility forecasting

Each post-close run forecasts tomorrow's volatility for every ticker with five models, and each ticker's best recent model becomes its "champion". The quant analyst flags a stock when its move is far outside the champion's forecast band. This replaces the fixed z-score thresholds and reuses your CFM work on EWMA and GARCH.

**What is forecast.** One-day-ahead variance of daily log returns, in % squared. Two "actual" values score it: squared returns (noisy but standard) and the Parkinson high–low estimator from the day's OHLC (less noisy). Both are reported; QLIKE against Parkinson is the headline number.

| Model | How | Library | Why it's in |
| --- | --- | --- | --- |
| Historical vol (baseline) | 22-day rolling variance | pandas | The number every model must beat |
| EWMA | RiskMetrics, λ = 0.94 | pandas | The CFM M2 model; no fitting |
| GARCH(1,1) | Student-t errors, constant mean | `arch` | Standard volatility model |
| GJR-GARCH(1,1,1) | Adds a leverage term (bad days raise vol more) | `arch` | Tests asymmetry on NSE stocks |
| LightGBM (HAR features) | Predicts next-day log Parkinson variance from 1-, 5- and 22-day realised vol, the absolute return, India VIX and day-of-week | `lightgbm` | The ML model; shows feature work, not just econometrics |

**Rolling backtest.** About 7 years of history are loaded once (from Jan 2019). The last 2 years (\~500 trading days) are out of sample.

1. Forecast one day ahead with only data up to that day (no look-ahead).
2. Refit GARCH models every 5 trading days on an expanding window. Retrain LightGBM every 20 days on the trailing 3 years.
3. Score each forecast with QLIKE (primary, robust to noisy "actual" values), RMSE on volatility, and the 95% VaR breach rate. Breaches should land near 5%; Kupiec's test checks that.
4. Use a Diebold–Mariano test against EWMA so "GARCH is better" is a tested claim, not an eyeballed one.

The `arch` package does the GARCH fitting and forecasting, including fixed-window and recursive schemes ([docs](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_forecasting.html)).

**Champion per ticker.** The model with the lowest QLIKE over the trailing 60 trading days. This is re-chosen weekly, so the system adapts when a stock's behaviour changes.

**How the quant agent uses it.** Two signals, both computed in code:

- **Shock**: |today's return| / champion σ̂ ≥ 2.5 → medium, ≥ 3.5 → high. Ex-dates and demerger dates are ignored (4A check DQ-7).
- **Regime change**: the champion's 5-day-ahead σ̂ is above its own 1-year 90th percentile → low-severity note in the brief.

The templated sentence names the model and band, e.g. "ADANIENT fell 6.1%, 3.8× its GJR-GARCH forecast of 1.6%". The critic sees that number alongside news and filings.

**Cost.** Five models × 15 tickers take under 2 minutes on a GitHub runner, and there are no LLM calls. Forecasting adds nothing to the Groq budget.

**Portfolio framing.** The Metrics page shows a QLIKE table (model × ticker), VaR breach rates and the champion history. This is the "time-series forecasting with rolling backtests" evidence on the resume. It is never shown as a trading signal (9.4).

## 5. Data model

Ten tables (plus the pipeline and forecasting tables in 4A) in one Supabase Postgres database, plus LangGraph's own checkpoint tables; at 15 tickers the data stays far under the 500 MB free limit for well over a year.

| Table | One row per | Key / unique | Main columns | Retention |
| --- | --- | --- | --- | --- |
| watchlist | tracked stock | symbol | name, aliases\[\], must\_match\[\], active | Permanent |
| price\_bars | ticker per trading day | (ticker, day) | OHLCV, adj\_close, source | Permanent (about 4 KB per ticker per year) |
| news\_items | headline | url\_hash | ticker, title, summary, source, tier, published\_at (UTC), first\_seen\_run, embedding vector(384) | 180 days |
| filings | NSE announcement | (ticker, url, published\_at) | subject, details, event\_hint, ex\_date, first\_seen\_run, embedding vector(384) | Permanent |
| runs | workflow run | run\_id | run\_type, session\_date, trigger, status, started/finished, revisions, tokens\_in/out, llm\_calls, error | Permanent |
| findings | final analyst view per ticker per run | (run\_id, ticker, agent) | signal, impact, confidence, summary, evidence\_ids\[\], attempt, method, model | Permanent |
| verdicts | critic decision per ticker per run | (run\_id, ticker) | severity, direction, confidence, headline, rationale, fingerprint, approval (n/a, pending, approved, rejected, expired), decided\_by, decided\_at | Permanent |
| alert\_log | email actually sent | (ticker, fingerprint) | run\_id, severity, sent\_to, sent\_at | Permanent |
| labels | hand-labelled eval item | (item\_type, item\_id) | true signal, impact, event\_type, labelled\_at | Permanent |
| app\_users | dashboard login | email | role (owner, reader) | Permanent |

**Alert fingerprint** = ticker + event\_type + direction + the sorted IDs of the evidence items. The same story keeps the same fingerprint, so `alert_log` stops it from being emailed twice, the same dedup idea as the attendance system's `(FS_Code, alert_type, streak_start)` key.

**Checkpoints.** `langgraph-checkpoint-postgres` tables in the same database. A run paused in a GitHub Actions job can then be resumed by the API on Render. Checkpoints older than 14 days are purged weekly.

## 6. Run schedule and timing

Two runs per NSE trading day, each with its own definition of "today", fixing the v0.1 bug where the pre-market run looked for a price bar that cannot exist yet.

| Run | Scheduled (IST) | Cron (UTC) | Analyses session | News and filings window | Must start by | Approval closes |
| --- | --- | --- | --- | --- | --- | --- |
| pre\_market | 07:37 | `7 2 * * 1-5` | previous trading day's close | since the last post\_close run | 08:45 | 09:10 |
| post\_close | 16:47 | `17 11 * * 1-5` | today's session | since today's pre\_market run | 18:30 | 20:00 |

**Why these times.** GitHub Actions schedules can be delayed 15 to 30 minutes or more around the top of the hour, so both runs sit at odd minutes with slack before their deadline ([source](https://cronuru.com/dialects/github-actions)). Markets open at 09:15, so the pre-market brief must be out by 09:10.

**Timing rules:**

1. **Trading days.** Before anything else, the job checks the NSE holiday calendar (the `holidays` package's NSE financial calendar). Weekends and exchange holidays exit cleanly with status `skipped_holiday`, never as a failure.
2. **Validity windows replace misfire grace.** A job that starts after its "must start by" time records `missed_late` and sends nothing. Same lesson as the attendance system (a late alert is worse than none), but enforced in code because GitHub's delay is outside our control.
3. **One automatic retry.** If a run fails before the deadline, the workflow retries once 10 minutes later. A second failure emails the owner through GitHub's failure notice.
4. **Heartbeat.** The dashboard header shows the last successful run per type and turns red if a scheduled run is missing by its deadline.
5. **Approval expiry.** At the approval-close time, a small scheduled job marks pending approvals `expired` and finishes those runs without emailing the high alerts.
6. **Manual runs** (dashboard button or CLI) use the same rules but skip the validity window and never email readers, only the owner.
7. **Keep-alive.** GitHub disables schedules after 60 days without repository activity, and Supabase pauses free projects after 7 idle days; the twice-daily runs plus a monthly keep-alive commit cover both.

## 7. Interfaces

People touch the system in four places: the dashboard, the email brief, the chat box and the API underneath them. The dashboard only talks to the API, never to the database directly.

**API (FastAPI).** All routes except `/health` need a signed-in owner or reader; actions marked owner-only need the owner.

| Method | Path | Who | Purpose |
| --- | --- | --- | --- |
| GET | /health | public | version, mode, last successful run per type |
| GET | /runs, /runs/{id} | reader | run history; one run's trace, findings, verdicts, tokens |
| POST | /runs | owner | start a manual run (owner email only) |
| POST | /runs/{id}/decision | owner | approve or reject paused alerts; 409 if not paused or expired |
| GET | /alerts | reader | verdicts filtered by severity, ticker, date |
| GET, PUT | /watchlist | reader / owner | view or edit tickers and aliases |
| POST | /chat | reader | question in, answer + citations out |
| POST | /labels | owner | save an evaluation label |
| GET | /metrics | public | evaluation and ops numbers for the demo page |
| POST | /internal/expire-approvals | GitHub Actions secret | mark overdue approvals expired |

**Dashboard pages (Next.js on Vercel):**

1. **Today** — latest brief, severity counts, heartbeat badge, "Approve / Reject" cards for pending high alerts.
2. **Run detail** — the live step trace (supervisor → analysts → critic → revisions), each finding with its evidence links, tokens and duration.
3. **Stock** — price chart with alert markers, past verdicts, latest news and filings.
4. **Ask** — the chat agent.
5. **Label** — one item at a time with keyboard shortcuts, for building the evaluation set.
6. **Metrics** — analyst accuracy against labels, alert backtest, run success rate, tokens per run.
7. **Settings** — watchlist, readers, approval threshold.

The public demo URL runs the same app in demo mode with fictional companies; the live instance needs a login.

**Email brief.** Sent by the reporter through Resend after approval or when nothing needs approval. Subject: `MarketPulse · pre-market · 11 Nov · 1 high, 2 medium`. Body: the same content as the dashboard Today page, every claim linked to its source, plus a not-advice footer. Quiet days send a one-line brief, or nothing if the reader opts out.

**Chat.** Answers only from stored items and verdicts, cites them inline, and refuses buy/sell/target questions with a fixed reply.

## 8. Tech stack and hosting

The key decision is to split "runs" from "serving": scheduled runs execute as GitHub Actions jobs, and the always-sleeping free web host only serves the dashboard API. A sleeping server can't be trusted to fire a cron job.

| Concern | Choice | Why | Rejected |
| --- | --- | --- | --- |
| Orchestration | LangGraph 1.x + LangChain core | parallel `Send`, conditional loops, `interrupt()` approvals, checkpoints | CrewAI (less control over state and resume) |
| Analyst LLM | Groq `openai/gpt-oss-20b` (reasoning effort low) | small, fast, JSON mode; on the free tier | the large model for everything (daily cap); retired Llama 3.1 8B |
| Critic + chat LLM | Groq `openai/gpt-oss-120b` (reasoning effort low) | better judgement, used only where needed | retired Llama 3.3 70B |
| LLM fallback | Groq `qwen/qwen3.8-27b`, then Gemini `gemini-3.5-flash-lite`, then rules | a second model and a second free provider if Groq rate-limits | OpenAI (paid) |
| Scheduled runs | GitHub Actions cron | free, runs `python -m app.cli run`, logs kept, failure emails built in | APScheduler inside a free web service (it sleeps); Render cron (needs paid instance) |
| API | FastAPI on Render free web service | Python, same code as the runs; a cold start of about a minute is acceptable for a personal dashboard | Vercel Python functions (timeouts unverified) |
| Dashboard | Next.js on Vercel | matches the existing portfolio setup; Vercel + Supabase auth are free | Streamlit (looks less like a product) |
| Database | Supabase Postgres + pgvector | one free database for data, embeddings and checkpoints; stays awake with daily writes | SQLite (lost on ephemeral runners); Render Postgres (expires after 90 days) |
| Checkpointer | `langgraph-checkpoint-postgres` | pause in GitHub Actions, resume from the API | SQLite saver (file vanishes with the runner) |
| Embeddings | `fastembed` with bge-small-en (384-dim), run locally | no API key, no rate limits | Gemini embeddings (another quota to manage) |
| Auth | Supabase Auth magic link; API verifies the JWT | free, no passwords to store | none (the attendance system's open API) |
| Email | Resend free plan | simple API; 100 emails a day is plenty | Gmail SMTP (app passwords, deliverability) |
| Tracing | LangSmith free developer plan | every node, prompt and token count visible for debugging and demos | custom logging only |
| Calendar | `holidays` (NSE financial calendar) | maintained, offline | hard-coded holiday list |
| Tests / CI | pytest on every push via GitHub Actions | the 14 v0.1 tests carry over | — |

**Repo layout change.** One repo with `backend/` (the current `app/`, tests, CLI) and `web/` (Next.js), plus `.github/workflows/` for `ci.yml`, `run-pre-market.yml`, `run-post-close.yml`, `expire-approvals.yml` and `keepalive.yml`.

## 9. Feasibility analysis

Feasible at ₹0 a month for up to 15 tickers. LLM limits are the tightest part, and only work with the model split in section 8; the regulatory boundary is the main non-technical constraint.

### 9.1 LLM budget (15 tickers, 2 runs a day)

Groq free-tier limits for this key, read from the rate-limit response headers on 11 Dec 2026. The headers give per-minute tokens and requests per day; daily token caps are not in the headers, so check them in the Groq console (Settings → Limits).

| Model | Role | Requests/day | Tokens/min |
| --- | --- | --- | --- |
| openai/gpt-oss-20b | analysts | 1,000 | 8,000 |
| openai/gpt-oss-120b | critic, chat | 1,000 | 8,000 |
| qwen/qwen3.8-27b | overflow | 1,000 | 8,000 |

Measured on the 11 Dec live post-close run with a full day's news (15 news + 8 filings calls, 6 critic reviews): about 1,060 tokens per analyst call (gpt-oss spends 50–150 output tokens on hidden reasoning) and about 870 per critic review.

| Use | Calls/run | Tokens/run | Per-run cap | Calls/day (2 runs) |
| --- | --- | --- | --- | --- |
| News + filings analysts (gpt-oss-20b) | about 23 | about 25K | 30K | about 46 |
| Critic (gpt-oss-120b), at most 6 tickers | up to 6 | about 5K | 15K | up to 12 |
| Chat (gpt-oss-120b), capped at 15 questions/day | — | — | — | up to 15 |

Requests stay far below the 1,000 a day per model.

**Verdict: feasible, with four guards.**

1. 8,000 tokens per minute means a run's 25K analyst tokens take about 3–4 minutes. Calls go through a token-aware limiter (concurrency 2, read Groq's rate-limit headers, back off on 429).
2. The critic LLM reviews at most 6 tickers per run, highest rule-based severity first; the rest use the rules critic.
3. Overflow order when a cap is hit: gpt-oss → qwen3.8-27b → Gemini 3.5 Flash-Lite → rules. The brief shows which model produced each verdict.
4. Per-run caps are booked before each call (not charged after), so two calls in flight cannot overshoot the cap together.

The all-70B design in v0.1 would have needed about 130K tokens a day at 10 tickers, more than the then 100K daily cap on the large model.

### 9.2 Hosting and storage

| Service | Free limit that matters | Our use | Verdict |
| --- | --- | --- | --- |
| GitHub Actions | schedules can be delayed or dropped at peak; disabled after 60 days of repo inactivity ([source](https://cronuru.com/dialects/github-actions)) | 2 runs + 1 expiry job per trading day, about 8 min each | OK with odd-minute crons, deadlines and keep-alive |
| Supabase | 500 MB database, paused after 7 idle days ([source](https://www.jetadmin.io/blog/supabase-pricing-2026-guide-to-plans-limits-and-real-world-costs/)) | well under 50 MB in year one | OK; runs keep it active |
| Render web service | sleeps after 15 min idle, about 1 min cold start ([source](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026)) | API for dashboard and approvals | OK for one owner; the dashboard shows a "waking up" state |
| Resend | 100 emails/day, 3,000/month ([source](https://resend.com/docs/knowledge-base/resend-sending-limits)) | 2 briefs × under 10 readers | OK; sending to readers needs a verified domain, so v1 emails only the owner |
| Vercel | Hobby plan | static + server-rendered dashboard | OK |

### 9.3 Data reliability

- **yfinance** is unofficial and gets rate-limited. One batched request per run, retries, and an NSE bhavcopy fallback for post-close runs keep it workable. Prices are end-of-day, which is all this design needs.
- **NSE announcements RSS** is official ([source](https://www.nseindia.com/static/rss-feed)) but covers all companies, so matching to tickers by name can miss or mis-match. Mitigation: match on symbol and configured aliases, log unmatched filings for review.
- **Google News RSS** has no API guarantee and returns short snippets only. Acceptable for headline-level judgement; the analyst prompt says so.

### 9.4 Regulatory boundary (India)

SEBI treats buy/sell recommendations, price targets and trading signals as investment advice or research that needs registration, and using AI does not change who is accountable ([source](https://www.sansalegal.com/post/sebi-rules-education-courses-providing-buy-sell-calls-constitute-unregistered-investment-advisory-ac)). So MarketPulse stays an event monitor:

- No buy/sell/hold, targets or position sizing anywhere: prompts forbid it, output schemas have no field for it, and the chat refuses it.
- Briefs go only to the owner and invited readers; no public sign-up, no payment, no social posting of live alerts.
- The public demo uses fictional companies only.
- Every brief carries a "not investment advice, informational only" footer.

This is a design boundary, not legal advice; get a professional opinion before any public or paid version.

## 10. Faults in v0.1 and their fixes

20 faults found by reviewing the v0.1 code against real operating conditions; 6 would have broken the system in its first week. Every fix is already reflected in sections 3 to 9.

| # | Fault in v0.1 | What would happen | Severity | Fix |
| --- | --- | --- | --- | --- |
| F1 | Pre-market run uses today's date | No price bar exists before the open, so every morning run aborts | Critical | `run_type` + `session_date`: pre-market analyses the previous session (s6) |
| F2 | No exchange-holiday calendar | Every NSE holiday looks like a data outage and fails loudly | Critical | NSE calendar check; exit as `skipped_holiday` (s6) |
| F3 | APScheduler inside the web process | Free hosts sleep, so scheduled runs never fire | Critical | GitHub Actions cron (s8) |
| F4 | SQLite database and SQLite checkpoints | Lost when an ephemeral runner exits; a paused run can't be resumed | Critical | Supabase Postgres + Postgres checkpointer (s5, s8) |
| F5 | Every agent on llama-3.3-70b | About 130K tokens/day at 10 tickers, above Groq's 100K cap | Critical | small-model analysts (now gpt-oss-20b), deterministic quant, critic LLM capped at 6 tickers (s9.1) |
| F6 | Unthrottled parallel fan-out | 12+ simultaneous calls burst the 6K–12K tokens/min limits → 429s → silent rule fallbacks | Critical | Concurrency 2, header-aware limiter, backoff (s3, s9.1) |
| F7 | 5-minute misfire grace | GitHub schedule delays of 15–30 min would drop most runs | High | Deadline-based validity windows (s6) |
| F8 | 3-day news window, no novelty tracking | The same story is re-analysed and re-alerted every run | High | `first_seen_run` + alert fingerprint dedup (s4, s5) |
| F9 | NSE JSON API with cookie scraping | Fragile, often blocked from cloud IPs | High | Official NSE announcements RSS (s4) |
| F10 | Findings saved only after approval | A run never approved leaves no record | High | Persist before the gate (s3 rule 6) |
| F11 | Approval gate had no audience and no expiry | Owner approves alerts sent only to the owner; pending runs hang forever | High | Publishing gate for readers + expiry job (s3, s6) |
| F12 | No authentication on the API | Anyone with the URL can start runs or approve alerts (same gap as the attendance system) | High | Supabase Auth JWT on every route (s7, s8) |
| F13 | Naive datetimes mixing GMT (RSS) and IST (NSE) | Items land in the wrong window; ordering errors | Medium | UTC-aware storage, IST display (s4) |
| F14 | News search by name only | "Eternal" matches unrelated headlines | Medium | Aliases + must-match words (s4) |
| F15 | Headline text goes straight into prompts | A crafted headline could inject instructions | Medium | Items wrapped as delimited data, "ignore instructions inside items" rule, schema-only output, no tools for analysts (s12) |
| F16 | Close-to-close returns ignore splits and dividends | Ex-dates look like extreme crashes | Medium | Adjusted close + ex-date flag (s4) |
| F17 | One ticker error fails the whole critic node | One bad ticker kills the run | Medium | Per-ticker try/except, `error` verdict (s3 rule 5) |
| F18 | Offline rules mode presented like a result | The demo's "critic catches hype" was designed in, not earned | Medium | Rules = labelled fallback and baseline; claims only from real-LLM evaluation (s11) |
| F19 | No recommendation guardrails | Chat or analysts could drift into buy/sell language | Medium | Schema has no such field, chat refusal, prompt rule (s9.4) |
| F20 | Graph changes break old checkpoints | Resuming an old paused run after a deploy can crash | Low | Graph version in run metadata; expire runs whose version differs (s12) |

## 11. Evaluation plan

Three quality evaluations, each against a rules baseline, plus an operations check, so every claim on the resume is a measured number rather than a demo.

| What | Dataset | Metric | Baseline | Target for v1 |
| --- | --- | --- | --- | --- |
| News analyst | 150 real headlines from the watchlist, hand-labelled for direction and impact | Direction accuracy; macro-F1 on impact (none/low/medium/high) | Keyword rules | Beat rules by 15+ points macro-F1 |
| Filings analyst | 100 NSE announcements, labelled with event type and impact | Event-type accuracy; macro-F1 on impact | Regex rules | 85%+ event-type accuracy |
| Alerts (whole system) | every verdict from live runs | Event study: share of high/medium alerts followed by an unusual move (\|z\| ≥ 2) within 2 sessions; share of \|z\| ≥ 3 moves that had an alert (miss rate) | Quant-only alerts | Report honestly; no fixed target |
| Operations | run log | Run success rate, median run time, tokens and LLM calls per run, approvals expired | — | 95%+ success over 10 trading days |
| Volatility forecasts (4B) | Last \~500 trading days × 15 tickers, out of sample | QLIKE vs Parkinson variance; RMSE; 95% VaR breach rate (Kupiec); Diebold–Mariano vs EWMA | 22-day historical vol and EWMA | Report honestly per ticker; VaR breaches within 4–6% |

**Labelling protocol.**

1. A one-page rubric with 2 examples per impact level, written before labelling starts.
2. Label on the dashboard's Label page, blind to the model's answer.
3. Re-label a random 30 items a week later; report self-agreement so readers know the label noise.
4. Freeze the set before comparing prompts or models; never tune on it. Use a separate 30-item dev set for prompt changes.

**Getting data quickly.** Live collection gives roughly 30 to 60 new headlines a day across 15 tickers, so 150 labels take about a week. The news set can start from day 1 of live ingestion; the event study needs at least 10 trading days of runs before it means anything.

**Reported on the Metrics page and in the README:** confusion matrices per analyst; the rules vs gpt-oss-20b vs gpt-oss-120b comparison; how often the critic's revisions changed the final verdict and whether that matched the label; tokens and latency per run.

## 12. Security, reliability and compliance

The main rules: secrets never touch the repo, every route is authenticated, untrusted text is treated as data, and every failure is visible.

**Secrets.** Groq, Gemini, Supabase, Resend and LangSmith keys live in GitHub Actions secrets and Render environment variables only. `.env` is git-ignored, and `.env.example` holds names only. The Supabase service-role key is used only by the backend; the dashboard uses the anon key + row-level security.

**Access.** Owner and reader roles (section 7). The internal expiry endpoint takes a separate shared secret. Approval actions are recorded with who and when (`decided_by`, `decided_at`), fixing the attendance system's "no record of who changed it" problem.

**Prompt injection.** News and filings text is wrapped in delimited blocks marked as untrusted data. Analysts have no tools and can only return the schema. Cited IDs are validated against the bundle. The chat agent can only read stored items, never fetch URLs.

**Reliability checklist:**

- [ ] Every external call has a timeout, retries with backoff, and a logged failure reason.
- [ ] Partial failure degrades one ticker or one agent, never the whole run.
- [ ] Missing data shows as "not analysed", never as a quiet day (kept from v0.1).
- [ ] Ingestion and persistence are idempotent, so a retried run is harmless.
- [ ] The run record stores graph version, model per finding, and token usage.
- [ ] Heartbeat on the dashboard; GitHub emails the owner on any failed run.
- [ ] Old checkpoints purged after 14 days; runs from an older graph version are expired, not resumed.

**Compliance.** Section 9.4 boundaries, plus: only public data is stored, reader emails are the only personal data (deleted on request), and the NSE and Google News terms are respected by fetching twice a day, not scraping continuously.

## 13. Build plan

Revised 3 Dec: about 13 build days from 4 Dec get v1 live on 19 Dec, before the 24–29 Dec Kuari Pass trek. The trek doubles as a real unattended test. Runs keep going without you, high alerts expire unapproved, and the event study finishes on 2 Jan.

&#91;embedded content: build plan · 8 build phases, then soak, labelling and event study\]

The top eight rows are build work; the bottom four need calendar time. Each build step is done only when its exit check passes. Each one is a phase in the Claude Code build spec:

1. **Core fixes** — all 14 v0.1 tests pass, plus new tests for F1, F2, F8, F10, F13, F16 and F17. Postgres runs locally via Docker.
2. **ETL pipeline** — the backfill from 2019 loads 15 tickers. Every DQ check has a test, including a TMPV demerger fixture for DQ-7. Re-running a day changes nothing.
3. **Volatility forecasting** — a backtest table covers 5 models × 15 tickers. A test proves no forecast uses data from its own day or later. EWMA on ADANIENT matches your CFM project's numbers.
4. **Live data + Groq** — one real local run on 15 tickers stays inside the token limits. Quant findings name their champion model.
5. **Cloud deploy** — a GitHub Actions run (etl → agents) pauses for approval, and the Render API resumes it from Postgres.
6. **Dashboard + email** — you approve from your phone and receive the brief in your inbox. A Pipeline page shows each run's DQ results.
7. **Chat, labels, metrics** — chat answers with citations. 30 dev-set labels are saved. The metrics page shows the QLIKE table and VaR breach rates.
8. **v1 launch** — README, architecture doc and public demo URL are done. The repo is pinned on your portfolio and added to your project tracker and resume.

The soak and event study count trading days only. Christmas (25 Dec) is an NSE holiday, so 10 trading days from 15 Dec end on 29 Dec, and the write-up follows on 2 Jan. A slip of a day or two in the build is fine; the trek is the hard edge.

## 14. Decision log and open questions

Every decision below is settled for v1 unless an open question reopens it.

| Decision | Chosen | Reason |
| --- | --- | --- |
| Domain | NSE stock event monitoring | Real free data, a clear multi-agent split, builds on the CFM volatility project |
| Pattern | Supervisor → parallel specialists → critic loop → human gate → reporter | Shows fan-out, self-correction and human-in-the-loop in one graph |
| Quant analysis | Deterministic code, no LLM | LLMs shouldn't compute numbers; it also saves tokens |
| Runs vs serving | GitHub Actions for runs, Render for the API | Free web hosts sleep; cron must not depend on them |
| Storage | Supabase Postgres for data, vectors and checkpoints | One free service survives every host |
| Models | gpt-oss-20b analysts, gpt-oss-120b critic and chat, Qwen and Gemini as overflow | Fits Groq's free limits with headroom (changed from Llama, 11 Dec) |
| Revisions | At most 1 round | Enough to show self-correction; bounded cost |
| Approval | Publishing gate with expiry | Gives the human step a real job |
| Output boundary | Events and evidence only, no recommendations | SEBI registration rules |
| Demo | Fictional companies | Never invent news about real firms |

**Open questions (answers change the plan):**

- [ ] **Watchlist (default set, confirm or swap).** ADANIENT, HDFCBANK, TMPV, ETERNAL, RELIANCE, TCS, INFY, ICICIBANK, SBIN, BHARTIARTL, ITC, LT, SUNPHARMA, MARUTI, NTPC. That's 15 stocks across 9 sectors.
- [ ] **Brief readers in v1.** Default: you only. No Resend domain is needed; readers can be added after launch.
- [ ] **Repo visibility.** Default: public `NiKeT972/marketpulse`, for the portfolio and unlimited Actions minutes. Check no secrets are in history before the first push.
- [ ] **Critic model.** gpt-oss-120b vs qwen3.8-27b, decided from the 30-item dev set on 17 Dec (Llama 4 Scout is retired).
- [ ] **Target date.** Now 19 Dec (section 13). It was 17 Nov, which slipped with the PL-300 reschedule and end-sems.

## Sources

Limits checked 10 Nov 2026; free tiers change, so re-check before relying on them.

- [Groq free-tier limits table (March 2026)](https://grizzlypeaksoftware.com/articles/p/groq-api-free-tier-limits-in-2026-what-you-actually-get-uwysd6mb)
- [GitHub Actions cron delays and 60-day disable](https://cronuru.com/dialects/github-actions)
- [Supabase free plan: 500 MB, pause after 7 idle days](https://www.jetadmin.io/blog/supabase-pricing-2026-guide-to-plans-limits-and-real-world-costs/)
- [Render free web services sleep after 15 minutes](https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026)
- [Resend sending limits](https://resend.com/docs/knowledge-base/resend-sending-limits)
- [NSE RSS feeds (announcements)](https://www.nseindia.com/static/rss-feed)
- [SEBI position on buy/sell calls and AI accountability](https://www.sansalegal.com/post/sebi-rules-education-courses-providing-buy-sell-calls-constitute-unregistered-investment-advisory-ac)
- FS Attendance Voice Agent technical documentation, v2.1 (uploaded file) (the pattern this design borrows from)
- [arch: volatility forecasting docs](https://arch.readthedocs.io/en/stable/univariate/univariate_volatility_forecasting.html) (checked 3 Dec 2026)
- [Tata Motors renamed TMPV on NSE, 24 Oct 2025](https://hdfcsky.com/news/tata-motors-demerger-tata-motors-passenger-vehicles-begins-trading-under-new-symbol-tmpv)
- [Groq free-tier limits in 2026](https://www.grizzlypeaksoftware.com/articles/p/groq-api-free-tier-limits-in-2026-what-you-actually-get-uwysd6mb) (checked 3 Dec 2026)
