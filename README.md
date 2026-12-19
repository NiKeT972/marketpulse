# MarketPulse

**A multi-agent LLM system that watches up to 15 NSE stocks twice every trading day, explains what
happened and why, and asks a human before it sends any high-severity alert.**

MarketPulse runs on its own before the market opens and after it closes. A daily ETL pipeline loads
prices, NSE filings and news into Postgres and checks them with 12 data-quality rules. Five
volatility models forecast each stock's next-day risk in a rolling backtest. A LangGraph workflow
then sends each stock's new headlines and filings to LLM analysts, adds a quant view computed in
code, has a critic agent review the findings, pauses for human approval on high-severity alerts,
and emails a brief in which every claim links to its source. A dashboard shows the runs, lets the
owner approve alerts from a phone, label data for evaluation and ask questions about past alerts.

> **Educational project. Not investment advice.** MarketPulse is an event monitor. It never gives
> buy/sell/hold calls, price targets or position sizes, and its chat refuses to.

**Live:** [public site](https://marketpulse-demo.vercel.app) (live NIFTY 50 board, the real pipeline's daily
totals, and a walkthrough of a full run on fictional companies; no login) ·
[evaluation](docs/EVALUATION.md) · [architecture](docs/ARCHITECTURE.md) · [design doc](docs/DESIGN.md)

![The public front page: the three NIFTY 50 stocks that moved most against their expected range](docs/images/front-page.webp)

<table>
<tr>
<td width="50%"><img src="docs/images/nifty50-board.webp" alt="The NIFTY 50 board: search, sector filters, AI-monitored badges, and each stock's move on its range gauge"></td>
<td width="50%"><img src="docs/images/walkthrough-today.webp" alt="The walkthrough: a post-close run on fictional companies, paused for the owner to approve a high alert"></td>
</tr>
<tr>
<td><sub>Live NIFTY 50 board (Yahoo Finance): each move against the range forecast from earlier days.</sub></td>
<td><sub>Walkthrough on fictional companies: a high alert waits for the owner's approval.</sub></td>
</tr>
</table>

Real-stock AI verdicts stay on the private dashboard, behind a login: publishing AI views on
specific listed stocks would cross into SEBI-regulated research. The public site shows prices,
computed ranges and pipeline totals only.

---

## What it does

| | |
| --- | --- |
| **Monitors** | up to 15 NIFTY 50 stocks, picked by the owner in Settings, twice per trading day (07:37 and 16:47 IST), skipping NSE holidays |
| **Ingests** | Daily OHLCV (yfinance), NSE announcements, Google News RSS, India VIX |
| **Checks data** | 12 data-quality rules (freshness, OHLC sanity, calendar, price jumps vs corporate actions…); bad rows go to quarantine, never to a prompt |
| **Forecasts** | Next-day volatility with EWMA, GARCH(1,1), GJR-GARCH, 22-day historical and LightGBM (HAR features); champion model per ticker by trailing QLIKE |
| **Analyses** | LLM news and filings analysts, a quant analyst (code only), a critic agent |
| **Asks a human** | High-severity alerts pause the workflow; the owner approves on the dashboard; the run resumes from its Postgres checkpoint on another machine |
| **Reports** | An email brief and dashboard where every alert cites the headline, filing or price bar behind it |
| **Answers questions** | RAG chat over stored items (pgvector + bge-small) that must cite, and refuses advice questions |
| **Measures itself** | A blind labelling page and an evaluation pipeline: analysts vs a rules baseline, critic model choice, event study, ops and forecasting metrics |

## Architecture

```mermaid
flowchart LR
  subgraph GH["GitHub Actions (scheduled + manual)"]
    ETL["ETL job<br/>extract → 12 DQ checks → load<br/>→ features → vol forecasts → embeddings"]
    AG["Agents job<br/>LangGraph workflow"]
    ETL -- "needs: etl" --> AG
  end
  SRC["yfinance · NSE RSS<br/>Google News RSS"] --> ETL
  DB[("Supabase Postgres<br/>+ pgvector<br/>+ LangGraph checkpoints")]
  ETL --> DB
  AG <--> DB
  LLM["Groq: gpt-oss-20b · Qwen 3.8 27B<br/>gpt-oss-120b · Gemini overflow"]
  AG <--> LLM
  API["FastAPI on Render<br/>auth · approvals · resume · chat"] <--> DB
  WEB["Next.js on Vercel<br/>Supabase Auth"] --> API
  AG -- "brief" --> MAIL["Resend email"]
  API -- "brief after approval" --> MAIL
  TIMER["cron-job.org timer"] -. "workflow_dispatch" .-> GH
```

Nothing depends on a free server staying awake: runs execute on GitHub Actions, state lives in one
Postgres database, and the API on Render only reads, records approvals and resumes paused runs.

## The agent workflow

```mermaid
flowchart TD
  S([start]) --> L[load_data<br/>one bundle per ticker: new news, new filings, metrics]
  L --> SUP[supervisor<br/>plans ticker × agent tasks with input]
  SUP -- "Send (fan-out, 2 at a time)" --> A[news / filings analysts<br/>LLM · Pydantic output · cited IDs checked]
  SUP --> C
  A --> C[critic<br/>reviews findings with the quant view<br/>can lower severity, may request 1 redo]
  C -- "redo (max 1 round)" --> SUP
  C --> P[persist<br/>findings + verdicts saved first]
  P --> G{{approval gate<br/>interrupt on HIGH}}
  G -- "owner approves / rejects<br/>(resume from checkpoint)" --> R[reporter<br/>brief + email + alert log]
  R --> E([end])
```

| Node | Uses an LLM? | Model |
| --- | --- | --- |
| News and filings analysts | yes | `openai/gpt-oss-20b` → Qwen 3.8 27B → Gemini 3.5 Flash-Lite → rules |
| Quant analyst | no: shock = \|return\| / champion σ̂ | — |
| Critic | when a finding is medium+ or findings conflict | `qwen/qwen3.8-27b` → `gpt-oss-120b` → Gemini → rules (chosen on the dev set) |
| Chat | yes | `openai/gpt-oss-120b` → Qwen → Gemini → rules |

**Design choices worth knowing**

- **Numbers are computed in code, never by an LLM.** Models only judge text and explain.
- **Every LLM call returns a validated Pydantic object**, with retry → overflow model → rules
  fallback, and each finding records the `method` and `model` that produced it.
- **The analysts have no tools.** Headlines are untrusted text, so they go into prompts inside
  delimited data blocks, and every cited ID is checked against the input bundle.
- **One ticker failing never fails the run**: it gets an error verdict and the brief lists it.
- **Idempotent everywhere**: re-running a day changes nothing; the same story is never emailed
  twice (alert fingerprint = ticker + event + direction + evidence IDs).
- **Per-run token budgets** keep a full day inside Groq's free tier (about 29K tokens per run).

## Results so far

From [docs/EVALUATION.md](docs/EVALUATION.md) (19 Dec 2026). Small samples: read the caveats there.

**Analysts vs a keyword-rules baseline** (35 headlines labelled blind by the owner):

| | Rules | LLM (gpt-oss-20b) |
| --- | ---: | ---: |
| Direction accuracy | 60.0% | **77.1%** |
| Impact macro-F1 (none/low/medium/high) | 0.241 | **0.470** |

**Critic model choice** (30-item dev set, 0 failed calls): Qwen 3.8 27B, severity macro-F1 0.413
with 17.8K tokens, against gpt-oss-120b at 0.359 with 21.5K tokens.

**Volatility forecasting** (rolling one-step-ahead backtest, last 500 sessions, 15 tickers):

| Model | Mean QLIKE ↓ | VaR95 breach (target 5%) | Kupiec rejections | Best on |
| --- | ---: | ---: | ---: | ---: |
| EWMA (λ = 0.94) | **0.420** | 4.9% | 0 / 15 | 8 tickers |
| GJR-GARCH | 0.448 | 3.4% | 6 / 15 | 1 |
| GARCH(1,1) | 0.450 | 3.4% | 8 / 15 | 3 |
| LightGBM (HAR) | 0.460 | 7.8% | 8 / 15 | 3 |
| 22-day historical | 0.460 | 5.5% | 0 / 15 | 0 |

**Operations** (last 30 days): median run 182 s, about 29K LLM tokens and 25 LLM calls per run.
77.8% of runs that GitHub started inside their window succeeded; GitHub's free cron started many
others hours late, which is why an external timer now triggers the runs.

Pending until enough data exists: the alert event study (needs 10 trading days of runs) and the
full 150-headline / 100-filing test set.

## Run the demo locally (3 commands)

Needs Docker and Python 3.11+. Demo mode uses four **fictional** companies (ACMEINFRA, BHARATFIN,
ZENFOODS, VAYUMOTORS) and no API keys: the LLM steps fall back to rules.

```bash
make install   # .venv with the backend and dev extras
make dev-db    # Postgres + pgvector in Docker, migrated
make demo      # one post-close run: ETL, forecasts, agents; pauses on the HIGH alerts
```

The run pauses at the approval gate (the demo data has two HIGH alerts) and prints a `resume`
command; run it from `backend/` to approve and see the brief, e.g.
`../.venv/bin/python -m app.cli resume <run_id> --approve ACMEINFRA,BHARATFIN`. On a weekend or
holiday the demo analyses the latest trading day.

The dashboard: `make web-install && NEXT_PUBLIC_DEMO=1 make web-dev`, then open
http://localhost:3000. Tests: `make test` (196 backend tests) and `make web-test`.

With keys in `.env` (see `.env.example`, names only) the same commands use the real models, and
`MODE=live` runs on the real watchlist. All commands are listed in [CLAUDE.md](CLAUDE.md#commands).

## Tech stack

| Layer | Choice |
| --- | --- |
| Agents | LangGraph 1.x (`Send` fan-out, `interrupt`, Postgres checkpointer), langchain-core |
| LLMs | Groq (gpt-oss-20b, Qwen 3.8 27B, gpt-oss-120b), Gemini 3.5 Flash-Lite overflow; LangSmith tracing |
| Data | Supabase Postgres + pgvector, SQLAlchemy 2, Alembic; fastembed (bge-small-en-v1.5) |
| Ingestion | yfinance, feedparser (NSE + Google News RSS), `holidays` NSE calendar |
| Forecasting | `arch` (GARCH / GJR-GARCH), LightGBM, statsmodels, pandas |
| API | FastAPI on Render (free), JWT auth against Supabase |
| Dashboard | Next.js on Vercel, Supabase Auth, owner / reader roles |
| Scheduling | GitHub Actions (ETL → agents jobs, retries), external cron trigger |
| Email | Resend |
| Tests | pytest (196), node test runner, actionlint, gitleaks |

## Limits

- **Free tiers shape everything.** GitHub's free cron can start hours late (hence the external
  timer); Render's free API sleeps and takes up to a minute to wake; Groq's free daily token caps
  bound how much the LLMs can do.
- **Headline-level news.** Analysts see Google News titles and summaries, not full articles, and a
  ticker alias can occasionally match the wrong company (e.g. "ITC" as Input Tax Credit).
- **Small evaluation set.** 35 labels so far, all headlines, none rated high-impact. The numbers
  above will move as the 150-headline and 100-filing test sets fill in.
- **Chat retrieval on the free API.** The embedding model needs about 220 MB more than the API
  itself, too much for Render's 512 MB, so the hosted chat finds items by ticker, date and
  keywords; vector search runs locally and in the GitHub jobs (`API_EMBED=true` turns it on).
- **Daily bars only.** No intraday data; this is an end-of-day event monitor, not a trading system.
- **15 stocks at a time.** The budget and the free tiers are sized for a small watchlist, so the owner can
  swap stocks in from the NIFTY 50 but never monitor more than 15 at once.

## Repository layout

```
backend/app/
  agents/      graph, analysts, quant, critic, reporter, chat agent, prompts, schemas
  etl/         extract, 12 DQ checks, load, features, corporate actions
  forecast/    models, rolling backtest, champion choice, metrics
  api/         FastAPI routes (runs, approvals, chat, labels, metrics)
  db/          SQLAlchemy models, Alembic migrations
  llm*.py      structured calls, overflow chains, rate limiter, token budgets
  evaluation.py  DESIGN §11 metrics; labels.py, embed.py, runner.py, cli.py
backend/tests/ 196 tests (no look-ahead, idempotency, guardrails, resume, …)
web/           Next.js dashboard (Today, Runs, Stocks, Pipeline, Metrics, Ask, Label, Settings)
.github/workflows/  scheduled runs, approval expiry, evaluation, backtest, CI
docs/          DESIGN, BUILD_SPEC, ARCHITECTURE, EVALUATION, PROGRESS, SCHEDULER
```

---

Educational project. Not investment advice.
