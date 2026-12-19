# MarketPulse — rules for Claude Code

MarketPulse is a multi-agent LangGraph system that monitors up to 15 NSE stocks (owner-picked from the NIFTY 50) twice per trading day.
It has a daily ETL pipeline with data-quality checks, volatility forecasting (EWMA / GARCH / GJR-GARCH /
LightGBM with a rolling backtest), news/filings/quant analysts, a critic, a human approval gate and a reporter.

The full design is in docs/DESIGN.md (an export of "MarketPulse: System Design & Feasibility").
The build plan, phase by phase, is in docs/BUILD_SPEC.md. Read both before starting any phase.

## Hard rules

1. Work one phase at a time, in order. Do not start a phase until the previous phase's exit check passes.
   At the end of each phase: run the full test suite, show the exit-check evidence, update
   docs/PROGRESS.md, and stop for review. Commit with message `phase N: <summary>`.
2. Never output buy/sell/hold calls, price targets or position sizing anywhere: not in prompts,
   schemas, the chat agent, the brief or the README. This is an event monitor, not advice (SEBI).
   Every brief and page footer: "Educational project. Not investment advice."
3. Numbers are computed in code, never by an LLM. LLMs only judge text and explain.
4. Every LLM call returns a validated Pydantic object. On failure: retry with backoff, then
   overflow model, then rules fallback, and record `method` and `model` on the finding.
5. Secrets never go in the repo. Use `.env` (git-ignored) locally and GitHub/Render secrets in the
   cloud. `.env.example` holds names only. Before any push, check `git log -p` has no keys.
6. All timestamps are UTC-aware in storage and shown in IST. Never use naive datetimes.
7. Ingestion and persistence are idempotent: re-running a day changes nothing.
8. One ticker failing never fails the run; it gets an error verdict and the brief lists it.
9. No look-ahead in forecasting: a forecast for day t uses only data up to and including day t-1.
   Keep the test that proves this green.
10. Demo mode uses only the four fictional companies (ACMEINFRA, BHARATFIN, ZENFOODS, VAYUMOTORS).
    Never generate fake news about real listed companies.
11. Untrusted text (headlines, filings) goes into prompts wrapped in delimited blocks marked as data.
    Analysts have no tools. Cited IDs are validated against the input bundle.
12. Prefer small, readable modules with type hints and docstrings. Add or update tests with every change.

## Stack (do not swap without asking)

Python 3.11+, LangGraph 1.x + langchain-core, langgraph-checkpoint-postgres, FastAPI, SQLAlchemy 2,
pydantic-settings, Supabase Postgres + pgvector (local: Docker postgres with pgvector), yfinance,
feedparser, holidays (NSE calendar), arch, lightgbm, statsmodels, fastembed (bge-small-en),
Groq (openai/gpt-oss-20b analysts, qwen/qwen3.8-27b critic + overflow, openai/gpt-oss-120b chat and
critic backup; the Llama models were retired, swap approved 11 Dec 2026; Qwen critic chosen on the
dev set and approved 19 Dec 2026), Gemini 3.5 Flash-Lite overflow,
Resend email, LangSmith tracing, pytest. Dashboard: Next.js on Vercel with Supabase Auth.
Scheduled runs: GitHub Actions (never an in-process scheduler). API: Render free web service.

## Commands

- `make install` — create .venv and install backend with dev extras
- `make dev-db` — start local Postgres + pgvector (docker compose) and migrate both databases
- `make test` — run pytest
- `make demo` — one demo post-close run (on a weekend or holiday: the latest trading day)
- `python -m app.cli run --type pre_market|post_close [--demo] [--date YYYY-MM-DD]` (from backend/)
- `python -m app.cli resume RUN_ID --approve T1 --reject T2 [--by EMAIL]`
- `python -m app.cli expire RUN_ID`
- `python -m app.cli expire-overdue` — expire every paused run past its approval window (09:10 / 20:00 IST)
- `python -m app.cli trace RUN_ID [--no-langsmith]` — token totals per model, method/model per node,
  fallbacks, and the LangSmith trace summary
- `python -m app.cli db upgrade`, `python -m app.cli seed watchlist` (all NIFTY 50; the owner switches up to 15 on in Settings)
- `python -m app.cli watchdog --type pre_market|post_close [--date YYYY-MM-DD]` — email the owner if the
  session has no completed run (the `watchdog` workflow runs it at 09:37 and 19:37 IST)
- `make backfill` — live price history since 2019 (15 tickers + India VIX) with DQ checks
- `python -m app.cli run ... --skip-etl` — analyse what the database already holds
- `python -m app.cli run ... --scheduled` — cron run: only inside its IST window (pre-market 06:30–08:45,
  post-close 16:00–18:30). Early start → `too_early`, session already covered → `already_done` (both touch
  nothing), late start records `missed_late`; `--dry-run` prints the decision and touches nothing.
  `etl run ... --scheduled` applies the same gate
- On GitHub Actions (`CI=true`) and Render (`RENDER=true`) a missing required secret exits 2 and names it
- `python -m app.cli etl run --type pre_market|post_close [--demo] [--date YYYY-MM-DD]`
- `python -m app.cli etl backfill --since 2019-01-01 [--demo] [--date YYYY-MM-DD]`
- `make backtest` / `python -m app.cli forecast backtest [--ticker T1,T2] [--oos 500] [--out FILE]`
  — rolling volatility backtest, champion per ticker, table (writes docs/EVALUATION.md via make)

- `make embed` / `python -m app.cli embed backfill` — embed stored items missing a vector (ETL also does it)
- `python -m app.cli chat "Why was INFY flagged on 10 Dec?" [--demo] [--no-llm]` — the chat agent from the shell
- `make evaluate` / `python -m app.cli eval run [--llm] [--critic] [--split dev|test|all] [--out FILE] [--demo]`
  — DESIGN §11 report (analysts vs rules on the owner's labels, critic choice on the dev set, event
  study, ops, forecasting); stored in eval_reports for the Metrics page. Cloud: the `evaluate` workflow
- `make demo-export` / `python -m app.cli export-demo --out ../web/public/demo` — static JSON for the
  public demo site (fresh database recommended; fictional companies only)
- `make web-install`, `make web-dev`, `make web-test` — dashboard (web/, Next.js); `NEXT_PUBLIC_DEMO=1`
  serves web/public/demo with no login
- `npm run smoke` (from web/, against a running site; `BASE_URL` to point elsewhere) — browser smoke
  test of the public site, also run in CI

Keep this list in sync with the Makefile as commands are added.
