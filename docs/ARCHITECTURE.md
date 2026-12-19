# MarketPulse architecture

How the system is built, as of 19 Dec 2026. [DESIGN.md](DESIGN.md) is the original design and its
reasoning. This file describes what was built and where it departs from that design.

Educational project. Not investment advice.

## 1. Shape of the system

```mermaid
flowchart LR
  subgraph GH["GitHub Actions"]
    direction TB
    ETL["ETL job"] --> AG["Agents job"]
    EXP["expire-approvals"]
    EV["evaluate · weekly-backtest"]
  end
  SRC["yfinance · NSE RSS · Google News RSS"] --> ETL
  DB[("Supabase Postgres<br/>pgvector · LangGraph checkpoints")]
  GH <--> DB
  AG <--> LLM["Groq · Gemini"]
  API["FastAPI (Render)"] <--> DB
  API <--> LLM
  EXP -- "POST /internal/expire-approvals" --> API
  WEB["Next.js (Vercel)"] -- "JWT" --> API
  WEB -- "/sb proxy" --> AUTH["Supabase Auth"]
  AG --> MAIL["Resend"]
  API --> MAIL
  TIMER["cron-job.org"] -. "workflow_dispatch<br/>scheduled=true" .-> GH
```

Four rules decide where each part runs:

1. **Runs happen on GitHub Actions, not on a server.** Free servers sleep, and a sleeping server
   would miss the run. An Actions job is started, does its work and exits.
2. **One Postgres database holds every piece of state**: market data, findings, verdicts, labels,
   chat log, evaluation reports and LangGraph's checkpoints. A run paused in an Actions job can
   be resumed by the API on Render because both see the same checkpoint tables.
3. **The dashboard never touches the database.** It talks to the API with a Supabase JWT. The only
   other thing it calls is Supabase Auth, through a same-origin `/sb` rewrite on Vercel.
4. **The API only reads, records decisions and resumes runs.** It never ingests data.

## 2. A run, end to end

| Step | Where | What happens |
| --- | --- | --- |
| Trigger | cron-job.org → `workflow_dispatch` (or a GitHub cron fallback) | `run-pre-market` at 07:37 IST, `run-post-close` at 16:47 IST, Monday–Friday |
| Gate | `runner.scheduled_gate` | NSE holiday → `skipped_holiday`. Before 06:30 / 16:00 → `too_early`. Session already covered → `already_done`. After 08:45 / 18:30 → `missed_late`. The first two touch nothing. |
| Migrate | ETL job | `db upgrade` (idempotent), so a merged migration applies itself on the next run |
| ETL | ETL job | extract → 12 DQ checks → load → features → volatility forecasts → embeddings. Retried once after 10 minutes. |
| Agents | Agents job (`needs: etl`) | the LangGraph workflow below, with `--skip-etl`. Also retried once. |
| Pause | Postgres checkpoint | if any verdict is HIGH, the graph interrupts and the job exits |
| Decide | Dashboard → `POST /runs/{id}/decision` | the API resumes the graph from its checkpoint, and the reporter emails the brief |
| Expire | `expire-approvals` at 09:12 / 20:02 IST | pending approvals become `expired`; the run finishes without emailing those alerts |

Pre-market runs only fetch news and filings, because no new price bar exists before the open.

## 3. Data pipeline (`app/etl`)

- **Extract:** one batched yfinance download (`.NS` tickers plus `^INDIAVIX`), the NSE
  announcements RSS (all companies, matched to the watchlist by name and symbol), and Google News
  RSS per ticker using its aliases. Raw payloads are kept for 30 days so any run can be replayed.
- **Validate:** 12 checks (`etl/checks.py`), detailed in DESIGN §4A. They cover freshness,
  uniqueness, OHLC sanity, volume, the NSE calendar, gaps, price jumps (with a corporate-action
  exemption), a cross-source close check, stale repeats, timestamps, filing match rate and news
  volume. Error-level failures send rows to `quarantine` and mark that ticker not analysed;
  warnings are shown on the Pipeline page.
- **Load:** idempotent upserts keyed by (ticker, day), URL hash and (ticker, url, published_at).
  Each item records the run that first saw it, so analysts only get new items.
- **Relevance:** a headline is kept only if it contains one of the ticker's must-match words.
- **Features and forecasts** (post-close): log returns, Parkinson and realised variance, India
  VIX, then the five volatility models (§4).
- **Embeddings:** headlines and filings without a vector are embedded with fastembed
  `BAAI/bge-small-en-v1.5` (384 dims) into pgvector before raw text is purged. A failure only
  shows in the counts; it never fails the run.

## 4. Volatility forecasting (`app/forecast`)

The target is one-day-ahead variance of daily log returns. The five models are 22-day
historical, EWMA (λ = 0.94), GARCH(1,1) and GJR-GARCH with Student-t errors (`arch`), and
LightGBM on HAR features (1/5/22-day realised vol, |return|, India VIX, weekday).

The rolling backtest covers the last 500 sessions. A forecast for day *t* uses data up to *t − 1*
only, and a test enforces this. GARCH models are refit every 5 days, LightGBM every 20. Forecasts
are scored by QLIKE against Parkinson variance, by RMSE, and by the 95% VaR breach rate with
Kupiec's test. Each ticker's champion is the model with the lowest trailing-60-day QLIKE,
re-picked weekly.

The quant analyst uses the champion's σ̂: **shock** = |return| / σ̂, rated ≥ 2.5 medium and ≥ 3.5
high. Ex-dates are skipped. No LLM is involved.

## 5. The agent graph (`app/agents/graph.py`)

`load_data → supervisor → (Send) analyst × N → critic → [supervisor once] → persist →
approval_gate → reporter`, with one LangGraph thread per run (`thread_id = run_id`) and the
Postgres checkpointer.

- **supervisor** plans one task per (ticker, agent) that has new input, and fans them out with
  `Send`. At most 2 LLM calls are in flight at a time.
- **news / filings analysts** see the ticker's new items inside a delimited
  `<<<UNTRUSTED_DATA>>>` block and return a Pydantic `Finding`: signal, impact, confidence,
  summary, cited IDs and, for filings, an event type. Unknown cited IDs are dropped and confidence
  is capped at 0.5. They have no tools.
- **quant** is code only (§4).
- **critic** first builds a rules verdict, then reviews it with the LLM. It does this for at most
  6 tickers a run: those with a medium-or-higher finding or with conflicting findings, highest
  first. The LLM may lower severity and rewrite the headline. When two analysts contradict each
  other without support from the quant view, the weaker one gets **one** redo
  (`MAX_REVISIONS = 1`); the latest attempt wins.
- **persist** saves findings and verdicts *before* any pause, so an unapproved run still leaves a
  full record.
- **approval_gate** calls `interrupt()` when a verdict is HIGH. The resume value is
  {ticker: approve | reject}.
- **reporter** writes the markdown and HTML brief, emails it with Resend, and logs each alert's
  fingerprint (ticker + event + direction + sorted evidence IDs) so a story is never emailed twice.

If one ticker fails, it gets an `error` verdict and the brief lists it; the run continues.

## 6. The LLM layer (`app/llm.py`, `app/llm_clients.py`)

- **Structured calls only.** Every call requests a JSON schema and validates it into a Pydantic
  model. An invalid answer counts as a failure.
- **Chains.**

  | Purpose | Chain |
  | --- | --- |
  | Analysts | gpt-oss-20b → Qwen 3.8 27B → Gemini 3.5 Flash-Lite → rules |
  | Critic | Qwen 3.8 27B → gpt-oss-120b → Gemini → rules. Qwen was chosen on the dev set on 19 Dec ([EVALUATION](EVALUATION.md)). |
  | Chat | gpt-oss-120b → Qwen → Gemini → rules |

  Each client retries with exponential backoff. A model that raises `SkipModel` (budget spent,
  daily cap hit, missing key) is skipped at once. Every finding records `method` (llm or rules)
  and `model`.
- **Per-run token budgets:** gpt-oss-20b 30K, gpt-oss-120b 15K, Qwen 30K (critic plus
  overflow). These keep two runs a day inside Groq's free daily caps. A measured full run uses
  about 29K tokens and 25 calls. `eval run` has its own 400K budget per model.
- **Rate limiter:** at most 2 calls in flight. It reads Groq's `x-ratelimit-remaining-tokens`
  header and waits when the next call would not fit in the current minute. On a 429 it waits for
  `retry-after` if that is short; a long wait means a daily cap, so the model is skipped.
- **Tracing:** each call is a LangSmith `llm` run. `cli trace RUN_ID` prints tokens per model,
  method and model per node, and fallbacks.

## 7. API and dashboard

FastAPI (`app/api`) runs as one Render free web service.

| Route | Who | Purpose |
| --- | --- | --- |
| `GET /health` | anyone | liveness check |
| `GET /metrics` | anyone (demo-safe) | run stats, forecasting table, latest evaluation |
| `GET /monitored` | anyone | symbols the pipeline monitors (no verdicts); the public board's AI-monitored badges |
| `GET /me` | signed in | email and role |
| `GET /runs`, `GET /runs/{id}`, `GET /alerts`, `GET /stocks/{t}`, `GET /pipeline`, `GET /watchlist` | reader | dashboard data |
| `POST /chat` | reader | RAG chat (§8) |
| `POST /runs/{id}/decision` | owner | approve or reject, then resume from the checkpoint |
| `PUT /watchlist` | owner | switch NIFTY 50 stocks on or off (at most 15 on) and edit aliases |
| `GET /labels/next`, `POST /labels` | owner | blind labelling |
| `POST /internal/expire-approvals` | shared secret | approval expiry |

Auth checks Supabase JWTs against the project's JWKS (with a legacy HS256 secret as a fallback).
Roles come from `app_users`, and the owner is set by `OWNER_EMAIL`. CORS is limited to the
dashboard origins.

The Next.js dashboard (`web/`) runs on Vercel with Supabase Auth (password or magic link). Its
pages are Today, Runs, Stocks, Pipeline, Metrics, Ask, Label and Settings. The public demo is the
same app built with `NEXT_PUBLIC_DEMO=1`, serving static JSON exported from a demo run of the
four fictional companies.

## 8. Chat agent (`app/agents/chat_agent.py`)

1. **Guard:** a buy/sell/hold, target, timing or sizing question gets a fixed refusal and never
   reaches a model.
2. **Parse:** find tickers (symbol, name, aliases) and dates ("10 Dec", "Dec 3rd", ISO dates,
   today, yesterday).
3. **Retrieve:** first the latest verdicts for those tickers and dates, plus the items they cite.
   Then news and filings, ranked by pgvector cosine distance (or by keywords when no vector is
   available), keeping the top 8. Demo and live data never mix.
4. **Answer:** gpt-oss-120b sees the items as a fenced data block and must cite them.
   - Citations to items it wasn't given are dropped.
   - An answer with no valid citation becomes "can't answer from stored items".
   - An answer that drifts into advice becomes the refusal.
   - After 15 model answers a day, it switches to a rules answer.
5. **Log:** every exchange is written to `chat_log`.

On Render the API does not load the embedding model (`API_EMBED=false`), because the API peaks at
about 437 MB with it, against a 512 MB limit. There, chat retrieves by ticker, date and keywords.
Verdict retrieval is the same either way.

## 9. Evaluation (`app/evaluation.py`, `app/labels.py`)

- **Labels** are made blind on the Label page: the model's answer is never shown. The first 30
  labels form the dev set, used for model and prompt choices; the rest form the test set.
- **`eval run`** (the `evaluate` workflow) reports:
  - news and filings analysts, LLM vs rules: direction accuracy, impact macro-F1, a confusion
    matrix, event-type accuracy and tokens;
  - the critic comparison on the dev set (best severity macro-F1, ties going to fewer tokens). It
    reports *inconclusive* if any finding fell back to rules or any call failed;
  - an event study: the share of alerts followed by a move with |z| ≥ 2 within 2 sessions, and
    the miss rate on |z| ≥ 3 moves, once 10 trading days exist;
  - ops: success rate, run time, tokens and expiries;
  - forecasting: the latest backtest.

  The report is stored in `eval_reports` for the Metrics page and written to
  [EVALUATION.md](EVALUATION.md).

## 10. Data model

There are 19 tables (SQLAlchemy models plus Alembic migrations `0001`–`0005`), plus LangGraph's
checkpoint tables:

- **Market data:** `watchlist`, `price_bars`, `news_items` (vector 384), `filings` (vector 384),
  `features_daily`.
- **Pipeline:** `etl_runs`, `dq_results`, `quarantine`, `raw_payloads`.
- **Forecasting:** `vol_forecasts`, `backtest_results`.
- **Runs:** `runs`, `findings`, `verdicts` (with approval state, `decided_by` and `decided_at`),
  `alert_log`.
- **People and evaluation:** `app_users`, `labels`, `chat_log`, `eval_reports`.

Timestamps are UTC-aware in storage and shown in IST.

## 11. Security

- **Secrets:** GitHub Actions secrets and Render environment variables only. `.env` is
  git-ignored and `.env.example` holds names only. On CI and Render, a missing required secret
  exits with code 2 and names it. A gitleaks scan of the full history found no leaks (19 Dec
  2026).
- **Prompt injection:** untrusted text is fenced as data, analysts have no tools, cited IDs are
  validated, and chat reads stored items only.
- **Access:** owner and reader roles, approvals recorded with who and when, and a separate
  shared secret for the expiry endpoint.
- **Compliance:** no buy/sell/hold calls, targets or sizing anywhere. The analyst and critic
  prompts forbid them, their output schemas have no field for them, and chat checks both the
  question and the model's answer. Every brief and page carries "Educational project. Not
  investment advice." Demo mode uses only fictional companies.

## 12. Where the build departs from DESIGN.md

| Design | Built | Why |
| --- | --- | --- |
| Llama 3.x / 4 Scout on Groq, Gemini 2.5 | gpt-oss-20b / 120b, Qwen 3.8 27B, Gemini 3.5 Flash-Lite | the Llama models were retired; replacements approved 11 Dec |
| Critic: gpt-oss-120b | Critic: Qwen 3.8 27B, with 120b as backup | dev-set evaluation on 19 Dec, owner approved |
| GitHub cron at odd minutes | external cron-job.org dispatch, with GitHub cron as a fallback and a window gate | GitHub's free cron started runs 3–9 h late |
| Vector chat everywhere | keyword retrieval on the hosted API | Render's 512 MB limit |
| Browser → Supabase Auth directly | through a `/sb` same-origin proxy | protection against networks that block supabase.co |
| Prefect for ETL | plain Actions job (`needs: etl`) | DESIGN §4A already dropped it |
