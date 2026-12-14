# MarketPulse — build spec for Claude Code

Version 2 (3 Dec 2026). This replaces the 10 Nov build prompt: it adds the ETL pipeline (design §4A),
volatility forecasting (§4B) and the new dates. docs/DESIGN.md is the source of truth. If this spec and
the design disagree, the design wins, so flag the conflict instead of guessing.

How to use it: open the repo in Claude Code and paste the prompt under each phase, one phase per session
or per sitting. Claude Code stops after each phase so you can review the diff, run the exit check yourself
and commit.

---

## 0. Before Phase 0 (you, 10 minutes)

1. Create an empty public repo `NiKeT972/marketpulse` with no README or .gitignore. Skip this if it
   already exists.
2. Clone it. Copy in the v0.1 code (the `marketpulse/` folder from the 10 Nov zip), plus `CLAUDE.md`
   and `docs/` from this pack.
3. Commit: `git add . && git commit -m "baseline: v0.1 + design v2"` and push.
4. Get the free keys and keep them in a local `.env` (never commit it):
   GROQ_API_KEY, GEMINI_API_KEY, LANGSMITH_API_KEY. Supabase, Resend and Render come in Phase 5–6.
5. Install Docker Desktop, Python 3.11+, Node 20+, and `make` (on Windows, use WSL or Git Bash).

---

## Target layout (end state)

```
marketpulse/
  CLAUDE.md  Makefile  docker-compose.yml  .env.example  README.md
  docs/  DESIGN.md  BUILD_SPEC.md  PROGRESS.md  ARCHITECTURE.md  EVALUATION.md
  backend/
    pyproject.toml
    app/
      config.py  llm.py  runner.py  cli.py  calendar.py
      api/main.py  api/auth.py
      agents/  graph.py  analysts.py  quant.py  critic.py  reporter.py  chat.py  prompts.py  schemas.py
      etl/     extract/{yfinance_src,nse_rss,google_news,bhavcopy}.py
               validate.py  checks.py  load.py  features.py  pipeline.py
      forecast/ models.py  backtest.py  metrics.py  champion.py
      db/      models.py  session.py  migrations/ (alembic)
      demo/    fictional companies + fixtures
    tests/
  web/          Next.js dashboard
  .github/workflows/  ci.yml  run-pre-market.yml  run-post-close.yml  expire-approvals.yml  weekly-backtest.yml  keepalive.yml
```

## Environment variables (.env.example)

```
MODE=demo|live
DATABASE_URL=postgresql+psycopg://...        # Supabase pooled URL in the cloud
GROQ_API_KEY=
GEMINI_API_KEY=
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=marketpulse
RESEND_API_KEY=
OWNER_EMAIL=niket.korgaonkar0305@gmail.com
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=                   # backend only
SUPABASE_JWT_SECRET=
INTERNAL_CRON_SECRET=
API_BASE_URL=
```

## Default watchlist (seed data; editable later)

ADANIENT, HDFCBANK, TMPV, ETERNAL, RELIANCE, TCS, INFY, ICICIBANK, SBIN, BHARTIARTL, ITC, LT, SUNPHARMA,
MARUTI, NTPC. yfinance symbols take a `.NS` suffix. Each ticker gets news aliases and must-match words, e.g.
ETERNAL: aliases ["Eternal Ltd", "Zomato", "Blinkit"], must_match ["Eternal", "Zomato"].
TMPV: aliases ["Tata Motors Passenger Vehicles", "Tata Motors", "TMPV", "JLR"]. TATAMOTORS was renamed
TMPV on 24 Oct 2025, so the history needs checking around the demerger (DQ-7).

---

## Phase 1 — Core fixes (target 4–5 Dec)

**Goal:** v0.1 restructured into `backend/` on Postgres, with the 20 faults in DESIGN §10 fixed where they
don't depend on later phases (F1, F2, F4 locally, F8, F10, F13, F14, F15, F16, F17, F19, F20).

**Exit check:** `make test` is green, with all 14 old tests plus new tests for F1, F2, F8, F10, F13, F16
and F17. `make dev-db` starts Postgres with pgvector, and a demo run completes against it.

**Prompt:**
> Read CLAUDE.md, docs/DESIGN.md and docs/BUILD_SPEC.md. Do Phase 1 only.
> Move the v0.1 code into backend/ following the target layout. Switch storage from SQLite to Postgres
> (SQLAlchemy 2 + Alembic, docker-compose with the pgvector image) and the checkpointer to
> langgraph-checkpoint-postgres. Implement the data model in DESIGN §5.
> Fix F1 (run_type + session_date), F2 (NSE holiday calendar via the holidays package, exit as
> skipped_holiday), F8 (first_seen_run novelty + alert fingerprint), F10 (persist findings and verdicts
> before the approval pause), F13 (UTC-aware timestamps), F14 (aliases + must_match), F15 (untrusted text
> wrapped as data, cited-ID validation), F16 (adjusted close + ex_date flag), F17 (per-ticker isolation),
> F19 (no recommendation fields; chat refusal) and F20 (graph version in run metadata).
> Write a test for each fix. Keep demo mode working with the four fictional companies.
> Create docs/PROGRESS.md and a Makefile with dev-db and test targets. Stop when the exit check passes
> and show me the test output.

---

## Phase 2 — ETL pipeline + data quality (target 6–7 Dec)

**Goal:** design §4A. The pipeline is extract → validate → load → features → (forecast in Phase 3) →
record. Agents read only from the database.

**Tables to add:** etl_runs, dq_results, quarantine, raw_payloads (30-day retention), features_daily.
- etl_runs: etl_run_id, run_id (nullable), run_type, session_date, started_at, finished_at, status,
  counts jsonb (per stage, in/out), error.
- dq_results: (etl_run_id, check_id, ticker) key, level (error|warn), passed bool, detail jsonb.
- features_daily: (ticker, day) key, log_ret, sq_ret, parkinson_var, rv_5, rv_22, india_vix, is_ex_date.

**The 12 checks** (DESIGN §4A table): DQ-1 freshness, DQ-2 uniqueness, DQ-3 OHLC sanity, DQ-4 volume,
DQ-5 calendar, DQ-6 gaps (refill once), DQ-7 price jump > 15% without a corporate-action filing,
DQ-8 yfinance vs bhavcopy > 0.5%, DQ-9 stale repeat, DQ-10 timestamps, DQ-11 filing match rate,
DQ-12 news volume spike. Error-level failures mark the ticker `not analysed` for the run.

**Exit check:** `etl backfill --since 2019-01-01` loads the 15 tickers and `^INDIAVIX`. Every check has a
passing and a failing test, including a TMPV demerger fixture for DQ-7. Running the same day twice
leaves row counts unchanged (there's a test for this). The agents' load_data node reads from the database.

**Prompt:**
> Read CLAUDE.md and DESIGN §4 and §4A. Do Phase 2 only.
> Build backend/app/etl as a staged pipeline: extract (one batched yfinance download for all .NS tickers
> plus ^INDIAVIX with retries/backoff; NSE announcements RSS; Google News RSS per ticker; NSE bhavcopy on
> post-close runs), validate (the 12 DQ checks in DESIGN §4A as small pure functions in checks.py, each
> returning a CheckResult), load (idempotent upserts; failing rows go to quarantine), features
> (log returns, squared returns, Parkinson variance, 5- and 22-day realised vol, India VIX, ex-date flag),
> record (etl_runs + dq_results).
> Pre-market runs only extract and load news and filings. Raw responses go to raw_payloads.
> Add CLI commands `etl run --type ...` and `etl backfill --since ...`. Exclude tickers with under 500
> clean sessions from forecasting. If India VIX isn't available from yfinance, say so and propose the
> NSE source instead of silently skipping it.
> Change the graph's load_data node to read only from the database. Write tests with recorded fixtures,
> no live network in tests. Stop at the exit check and show me the backfill summary and dq_results counts.

---

## Phase 3 — Volatility forecasting (target 8–9 Dec)

**Goal:** design §4B. Five models, a rolling backtest, a champion per ticker, and the quant analyst
switched to forecast-band signals.

**Tables:** vol_forecasts (ticker, day, model, horizon, sigma2_hat, fitted_through, created_at) and
backtest_results (ticker, model, window_end, n, qlike, rmse_vol, var95_breach_rate, kupiec_p, dm_stat_vs_ewma,
dm_p, is_champion).

**Models** (returns in percent):
1. hist22: 22-day rolling variance.
2. ewma: RiskMetrics, λ = 0.94.
3. garch11: `arch_model(r, mean='Constant', vol='GARCH', p=1, q=1, dist='t')`.
4. gjr: `arch_model(r, mean='Constant', vol='GARCH', p=1, o=1, q=1, dist='t')`.
5. lgbm_har: LightGBM on log Parkinson variance. Features: log rv_1, rv_5, rv_22, |r|, India VIX and
   weekday. The target is the next day's log Parkinson variance. Retrain every 20 days on a trailing
   3-year window.

**Backtest:** the out-of-sample period is the last ~500 sessions. One-step-ahead forecasts. GARCH models
are refit every 5 sessions on an expanding window. Score with QLIKE (L = y/x − log(y/x) − 1, with
y = Parkinson variance; also report it against squared returns), RMSE on vol, the 95% VaR breach rate
with Kupiec's POF test, and Diebold–Mariano against EWMA on QLIKE. The champion is the lowest QLIKE over
the trailing 60 sessions, re-picked weekly.

**Quant analyst change:** shock = |r_t| / σ̂_champion ≥ 2.5 → medium, ≥ 3.5 → high (skip ex-dates).
Regime note = the 5-day σ̂ is above its own 1-year 90th percentile → low. The templated sentence names the
model, e.g. "ADANIENT fell 6.1%, 3.8× its GJR-GARCH forecast of 1.6%".

**Exit check:** `forecast backtest` writes a model × ticker table, which is printed and saved to
docs/EVALUATION.md. A no-look-ahead test passes: perturbing day t's data doesn't change the forecast for
day t. EWMA σ on ADANIENT matches the CFM project's spreadsheet to 3 decimals on 3 spot dates (you give
the dates and values). The whole post-close forecast step takes under 2 minutes for 15 tickers.

**Prompt:**
> Read CLAUDE.md and DESIGN §4B. Do Phase 3 only.
> Build backend/app/forecast: models.py (the five models behind one interface:
> fit(history) -> self, forecast(h) -> sigma2), backtest.py (rolling one-step-ahead, refit schedule as in
> the spec, strictly no look-ahead), metrics.py (QLIKE, RMSE, VaR breach + Kupiec, Diebold–Mariano),
> champion.py (trailing-60 QLIKE pick). Write vol_forecasts and backtest_results. Add the forecast step to
> the post-close ETL, and a weekly backtest/champion refresh.
> Switch the quant analyst to the shock and regime signals in the spec. Keep it deterministic, with no LLM.
> Add CLI `forecast backtest`. Tests: the no-look-ahead perturbation test, the metric functions against
> hand-computed values, and the champion pick. Then stop and print the backtest table. Ask me for the 3
> ADANIENT EWMA reference values from my CFM project.

---

## Phase 4 — Live data + Groq (target 10 Dec)

**Goal:** a real local run on 15 tickers inside the free-tier limits (DESIGN §9.1).

**Exit check:** one live post-close run completes. The LangSmith trace shows the model per node, tokens,
and any fallbacks. Total tokens are inside budget: analyst model under 30K a run, critic model under 15K a run. Quant
findings name their champion model.

**Prompt:**
> Read CLAUDE.md and DESIGN §3 and §9.1. Do Phase 4 only.
> Wire the real LLMs: analysts on openai/gpt-oss-20b, critic and chat on openai/gpt-oss-120b,
> overflow order gpt-oss → qwen/qwen3.8-27b → Gemini 3.5 Flash-Lite → rules. (Originally the Llama
> 8B/70B/Scout models and Gemini 2.5 Flash-Lite; swapped on 11 Dec 2026 when they were retired.) Add a token-aware limiter:
> concurrency 2, read Groq's x-ratelimit headers, back off on 429. The critic LLM reviews at most 6
> tickers a run, highest rule severity first; the rest use the rules critic. Enable LangSmith tracing.
> Record tokens_in/out and llm_calls on runs. Run one live post-close run locally and show me the trace
> summary and token totals. Stop.

---

## Phase 5 — Cloud deploy (target 11–12 Dec)

**Goal:** scheduled runs on GitHub Actions, data and checkpoints on Supabase, and the API on Render.

**Workflows** (crons in UTC; odd minutes on purpose):
- run-pre-market.yml: `7 2 * * 1-5` (07:37 IST). Jobs: `etl` → `agents` (needs: etl). Deadline 08:45 IST.
- run-post-close.yml: `17 11 * * 1-5` (16:47 IST). Jobs: `etl` (includes forecast) → `agents`.
  Deadline 18:30 IST.
- expire-approvals.yml: `42 3 * * 1-5` and `32 14 * * 1-5` (09:12 and 20:02 IST). Calls
  POST /internal/expire-approvals.
- weekly-backtest.yml: `27 13 * * 5` (Friday 18:57 IST).
- keepalive.yml: monthly, plus `workflow_dispatch`.
- ci.yml: pytest on push and PR.
Each run workflow retries once after 10 minutes on failure and writes `missed_late` if started after its
deadline.

**Exit check:** a manually dispatched post-close workflow runs etl → agents on Supabase and pauses on a
high verdict. POST /runs/{id}/decision on Render resumes it from the Postgres checkpoint. The holiday
check exits `skipped_holiday` on a known NSE holiday date (test with a dry-run flag).

**Prompt:**
> Read CLAUDE.md and DESIGN §6, §8 and §9.2. Do Phase 5 only.
> Create the GitHub Actions workflows in the spec, using secrets for all keys. Make the CLI fail fast
> with clear messages when a secret is missing. Add a render.yaml for the FastAPI service. Add Supabase
> Auth JWT verification to every route except /health, with owner/reader roles. Add the
> /internal/expire-approvals endpoint protected by INTERNAL_CRON_SECRET. Run Alembic migrations against
> Supabase. Give me a numbered checklist of what I must click in GitHub, Supabase and Render (secrets,
> env vars, project settings), then wait while I do it. After that, dispatch a test run and verify the
> pause-and-resume path. Stop.

---

## Phase 6 — Dashboard + email (target 13–15 Dec)

**Goal:** a Next.js dashboard on Vercel with the pages in DESIGN §7, plus a new Pipeline page, and the
email brief through Resend (owner only in v1).

**Pages:** Today, Run detail, Stock (price chart with alert markers and forecast band), Pipeline
(etl_runs + dq_results per run, freshness heartbeat), Ask, Label, Metrics, Settings. Styling: formal dark
blue and white, matching your portfolio site. A public demo deployment runs with MODE=demo.

**Exit check:** you approve a pending high alert from your phone, and the brief arrives in your inbox.
The Pipeline page shows today's DQ results. The demo URL works without login.

**Prompt:**
> Read CLAUDE.md and DESIGN §7. Do Phase 6 only.
> Build web/ in Next.js (App Router, TypeScript, Tailwind), talking only to the FastAPI API with Supabase
> Auth magic-link login. Build the pages in the spec, including the Pipeline page and a Stock page chart
> with the champion's ±2σ band and alert markers. Use a formal dark-blue and white design, and make it
> mobile-friendly so approvals work on a phone. Add the reporter's HTML email via Resend to OWNER_EMAIL,
> with the not-advice footer. Set up two Vercel projects: live (login) and demo (MODE=demo, no login).
> Give me the Vercel steps, then stop.

---

## Phase 7 — Chat, labels, metrics (target 16–17 Dec)

**Goal:** the chat agent (RAG over stored items with citations), the labelling page and the metrics
page, with evaluation scripts for DESIGN §11, including the forecasting row.

**Exit check:** chat answers "why was ADANIENT flagged on <date>?" with citations and refuses
"should I buy X?". 30 dev-set labels are saved. The metrics page shows analyst accuracy vs rules, the
QLIKE table, VaR breach rates and run success rate. The critic model choice (gpt-oss-120b vs Qwen) is decided on
the dev set and recorded in docs/EVALUATION.md.

**Prompt:**
> Read CLAUDE.md and DESIGN §3 (chat agent) and §11. Do Phase 7 only.
> Build the chat graph: embed with fastembed bge-small-en, retrieve the top 8 stored news, filings and
> verdicts for the named ticker and dates from pgvector, and answer only from them with citations,
> refusing buy/sell/target questions with the fixed reply. Build the Label page flow and POST /labels.
> Build evaluation scripts writing docs/EVALUATION.md: analyst accuracy and macro-F1 vs rules, the
> forecasting table from backtest_results, the alert event study (runs once 10 trading days exist) and
> ops metrics. Run the gpt-oss-120b vs qwen3.8-27b critic comparison on the dev set and record the decision.
> Stop.

---

## Phase 8 — v1 launch (target 18–19 Dec)

**Exit check:** README (what it is, architecture diagram, how to run the demo, evaluation numbers,
limits, not-advice note), docs/ARCHITECTURE.md, demo URL live, repo public with no secrets in history,
pinned on GitHub, and linked from the portfolio site.

**Prompt:**
> Read CLAUDE.md. Do Phase 8 only. Write a recruiter-friendly README: a one-paragraph pitch, an
> architecture diagram (mermaid), the agent workflow, the data pipeline and DQ checks, forecasting
> results (pull from docs/EVALUATION.md, and leave "pending" where the soak hasn't produced numbers),
> how to run demo mode in 3 commands, the tech stack, limits and the not-advice note. Write
> docs/ARCHITECTURE.md from DESIGN.md. Scan the git history for secrets (gitleaks or similar) and
> report. Give me 3 resume bullets with real numbers from EVALUATION.md, no invented ones. Stop.

---

## After launch (calendar time, no prompts needed)

- **Soak 15–19 Dec:** 5 straight trading days with no manual fix. Note any failure in PROGRESS.md.
- **Labelling 15–23 Dec:** 150 headlines and 100 filings on the Label page, blind to the model.
- **Trek 24–29 Dec:** leave it running. Approvals will expire, which is expected and gets recorded.
- **Event study:** 10 trading days from 15 Dec end on 29 Dec (25 Dec is a holiday). Re-run the
  evaluation scripts on 2 Jan and refresh the README numbers.
