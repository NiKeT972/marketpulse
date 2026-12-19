# MarketPulse progress

## Phase 0: setup checklist (waiting on the owner)

- [ ] v0.1 code pushed to the repo (still not available; Phase 1 was rebuilt from DESIGN.md, see below)
- [ ] Supabase project (Mumbai, ap-south-1); pgvector enabled
- [ ] Groq API key; free-tier limits checked in the console
- [ ] Google AI Studio key (Gemini overflow)
- [ ] Resend account and API key
- [ ] Render account linked to GitHub (needed in Phase 5)
- [ ] Vercel projects for `web/` (live + demo; steps in the Phase 6 section)
- [ ] LangSmith key (optional)
- [ ] GitHub Actions secrets (needed in Phase 4)
- [ ] Decision: Supabase new API keys + JWKS JWT verification (see below)

### Changes to the plan, waiting for approval

1. **Supabase keys.** Supabase is replacing the legacy `anon` / `service_role` keys and the
   shared JWT secret with publishable (`sb_publishable_…`) and secret (`sb_secret_…`) keys and
   asymmetric JWT signing keys; the legacy keys are due to be deprecated by the end of 2026.
   Proposal: use `SUPABASE_PUBLISHABLE_KEY` / `SUPABASE_SECRET_KEY` and verify user JWTs against
   the project's JWKS endpoint, dropping `SUPABASE_JWT_SECRET`.
2. **DATABASE_URL** uses the shared pooler in **session mode (port 5432)**. GitHub Actions and
   Render are IPv4-only, the direct host is IPv6-only on the free plan, and session mode keeps
   prepared statements working for `PostgresSaver`.

## Phase log

| Phase | Status | Commit | Notes |
| --- | --- | --- | --- |
| 0 | waiting on owner | | checklist given |
| 1 | exit check passed, awaiting review | `phase 1: ...` | rebuilt from the design; the 14 v0.1 tests don't exist |
| 4 | exit check passed, awaiting review | `phase 4: ...` | models swapped to gpt-oss/Qwen/Gemini 3.5 (owner approved) |
| 5 | exit check passed (18 Dec), awaiting review | `phase 5: ...` | approve over the Render API worked; scheduling fix merged (PR #4) |
| 6 | deployed (Vercel, Render); exit check pending (phone approval + email) | `phase 6: ...` | dashboard, email, demo site |
| 7 | exit check passed (19 Dec), awaiting review | `phase 7: ...` | started before 6's exit check (owner approved, 18 Dec) |
| 8 | README, ARCHITECTURE, secret scan done (19 Dec); repo public + pin are the owner's steps | `phase 8: ...` | |

## Phase 1: core fixes (3 Dec 2026)

**Deviation from the spec.** Neither the build pack nor the repo contains the v0.1 code, so there was
nothing to move into `backend/` and the "14 old tests" don't exist. Phase 1 was built from
DESIGN.md instead. If the v0.1 zip turns up, its tests can be ported against this code.

**Exit check.**
- `make test`: 66 passed (54 unit, 12 database tests against Postgres + the Postgres checkpointer).
- `make dev-db` starts `pgvector/pgvector:pg16` (vector 0.8.7) and migrates `marketpulse` and
  `marketpulse_test`.
- Demo run against it: `run --type post_close --demo --date 2026-12-03` pauses on BHARATFIN (high);
  `resume … --approve BHARATFIN` finishes with the brief "1 high, 1 medium" and the not-advice footer.

**Faults fixed, and the tests that prove them**

| Fault | Fix | Tests |
| --- | --- | --- |
| F1 | `session_date_for(run_type, today)`; pre-market analyses the previous trading day | test_calendar, test_runs::test_pre_market_run_analyses_previous_session |
| F2 | `holidays` XNSE calendar; run exits `skipped_holiday` with the holiday name | test_calendar, test_runs::test_holiday_exits_as_skipped_not_failed |
| F4 (local) | Postgres + Alembic; `PostgresSaver` checkpointer | test_runs (checkpoints rows asserted) |
| F8 | `first_seen_run` novelty; fingerprint + "evidence already covered by a sent alert" dedup | test_runs::test_rerun_does_not_reanalyse_or_realert, test_critic |
| F10 | `persist` node saves findings and verdicts before `approval_gate` | test_runs::test_demo_run_pauses_and_findings_are_saved_before_the_gate |
| F13 | `UTCDateTime` column type rejects naive values; RSS/NSE converted to UTC; IST display | test_timeutil, test_runs::test_naive_timestamp_cannot_be_stored |
| F14 | aliases + whole-word `must_match` filter; source tiers | test_relevance |
| F15 | untrusted data block with delimiter neutralising; cited IDs validated, confidence capped at 0.5 | test_prompts |
| F16 | returns from adjusted close; ex-dates from split/bonus/dividend/demerger filings skipped | test_quant, ZENFOODS bonus in the demo |
| F17 | per-ticker try/except in load_data, analysts and critic → `error` verdict listed in the brief | test_critic, test_runs::test_one_ticker_failing_never_fails_the_run |
| F19 | no advice fields, `extra="forbid"` schemas, chat refusal, footer on every brief | test_guardrails |
| F20 | `GRAPH_VERSION` on the run row and checkpoint metadata; mismatched paused runs are expired | test_runs::test_old_graph_version_is_expired_not_resumed |

Also done: the LLM fallback chain (retry with backoff → overflow → rules, recording method/model;
test_llm), approval expiry (`expire` command), a minimal API (`/health`, `/runs`, `/runs/{id}`,
`POST /runs/{id}/decision` with 409 when not paused; test_api).

**Notes for review**
- Analysts and the critic run on rules until Phase 4 wires Groq; every finding says `method=rules`.
- The quant sigma is a 60-day historical vol placeholder until Phase 3's champion model.
- Live mode refused to run until the Phase 2 ETL existed (now superseded, see Phase 2).
- The API has **no auth yet** (F12 is Phase 5). Do not deploy it before then.
- Added columns beyond DESIGN §5: `runs.brief_md`, `runs.mode`, `watchlist.yf_symbol`,
  `watchlist.is_demo`, `verdicts.already_alerted/event_type/evidence_ids/method/model`,
  `findings.event_type`.
- F8 refinement: a later run that sees only part of an already-sent story (e.g. the next morning's
  pre-market run sees the same price shock but no new news) has a different fingerprint, so the
  dedup also treats a verdict as already alerted when all its evidence was in a sent alert with
  the same direction.

## Data source check (5 Dec 2026)

Prices come from Yahoo Finance through `yfinance` (free; an unofficial client, so the Phase 2
retries and the bhavcopy cross-check stay). A batched download from the cloud environment worked
on 5 Dec: ADANIENT.NS, TMPV.NS and ^INDIAVIX each returned 10 sessions through 4 Dec 2026.
India VIX is available from Yahoo (`^INDIAVIX`), so no NSE fallback is needed for it.
The cloud environment "marketpulse" allows only the Yahoo Finance hosts so far; NSE and Google News
hosts get added when Phase 2 needs them.

## Phase 2 — ETL pipeline and data quality (6 Dec 2026)

**What was built**
- `app/etl/pipeline.py`: staged pipeline (extract → validate → load → features → record) for
  `pre_market` (news + filings), `post_close` (filings, news, prices + India VIX, bhavcopy
  cross-check, features) and `backfill` (filings, prices, features). Each execution is an
  `etl_runs` row with per-stage counts; check results go to `dq_results`, bad rows to
  `quarantine`, raw payloads to `raw_payloads` (purged after 30 days), features to
  `features_daily` (log return, squared return, Parkinson variance, rv_5, rv_22, India VIX,
  ex-date flag). Migration `0002`.
- Extractors (`app/etl/extract/`): Yahoo Finance via yfinance (batched, retries), Google News RSS
  per ticker (aliases + `must_match` filter, outlet suffix stripped, source tier), NSE
  announcements RSS, NSE bhavcopy (UDiFF format from 8 Jul 2024 and the legacy archive before).
  `DemoExtractor` serves the four fictional companies through the same interface.
- The 12 checks in `app/etl/checks.py`. Blocking (ticker "not analysed" for that session):
  DQ-1, 2, 3, 5, 6, 7, 9. Warnings: DQ-4, 8, 11, 12. DQ-10 quarantines bad items only.
- Runs now load data first: `start_run` checks the holiday calendar, runs the ETL, then creates
  the run row (so its start time is after the ETL, which novelty relies on), and `load_data`
  reads only from Postgres. A DQ-blocked ticker gets an error verdict listed in the brief.
- CLI: `etl run`, `etl backfill`, `run --skip-etl`; `make backfill`.

**Exit check evidence**
- Live backfill since 2019-01-01 (`etl-2026-12-04-backfill-f7d9c148`, status `ok`): 30,677 bars
  for 15 tickers + ^INDIAVIX (from 2019-01-01, 1,938 VIX days); 29,763 feature rows. All 15
  tickers have ≥ 500 clean returns and are forecast-eligible (1,957 each; ETERNAL 1,324 since its
  2021 listing; TMPV 1,950).
- dq_results for that backfill:

  | Check | Passed | Failed |
  | --- | --- | --- |
  | DQ-1 freshness | 15 | 0 |
  | DQ-2 uniqueness | 16 | 0 |
  | DQ-3 OHLC | 16 | 0 |
  | DQ-4 volume (warn) | 1 | 15 |
  | DQ-5 calendar | 16 | 0 |
  | DQ-6 gaps | 15 | 0 |
  | DQ-7 jumps | 15 | 0 |
  | DQ-9 stale | 15 | 0 |
  | DQ-11 filing match (warn) | 0 | 1 |

- Re-running the same backfill: 0 bars inserted, 0 updated, 0 features inserted or updated;
  table counts unchanged (`etl-2026-12-04-backfill-c97a1f33`). Test:
  test_etl_pipeline::test_rerunning_a_day_changes_nothing, test_runs::test_ingestion_is_idempotent.
- Every check has a passing and a failing test (tests/test_dq_checks.py). DQ-7 on the recorded
  TMPV demerger (test_tmpv_demerger_is_an_ex_date_not_a_crash) and on ADANIENT's real Jan/Feb 2023
  crash confirmed by the recorded 1 Feb 2023 bhavcopy.
- A live post-close run for 4 Dec 2026 completed end to end (ETL `ok`: 681 headlines in,
  206 dropped by the relevance filter, 468 stored; brief with footer).
- Tests: 94 passed (`make test`).

**Decisions to review**
- **DQ-7 as written would quarantine real crashes** (ADANIENT has 12 real moves > 15% since 2019,
  e.g. −28% on 1 Feb 2023). Implemented: a jump within ±3 days of a split/bonus/demerger is an
  ex-date (kept, return nulled in features); a jump the NSE bhavcopy shows too (returns agree
  within 1 point) is a real move (kept); anything else is quarantined and blocks the ticker.
  Bhavcopy is compared on returns, not price levels, because Yahoo restates history for later
  bonuses. Old bhavcopies use former symbols (TATAMOTORS → TMPV, ZOMATO → ETERNAL); mapped in
  `corporate_actions.FORMER_SYMBOLS`.
- **TMPV demerger (14 Oct 2025)** is unadjusted in Yahoo (−51%). The NSE RSS feed is too recent to
  know it, so it is a seeded reference record (`corporate_actions.KNOWN_ACTIONS`,
  `source="seed"`). Seeded records inform DQ-7 but are never analysed as news.
- **Special sessions** (muhurat trading, the 1 Feb 2025 Budget Saturday) have real Yahoo bars, so
  DQ-5 allows an explicit list (`calendar.SPECIAL_SESSIONS`).
- **DQ-10**: naive or future timestamps are quarantined without blocking the ticker; items older
  than the window (feeds repeat old items) are dropped and counted, not treated as errors.
- **DQ-4** fails as a warning for all 15 tickers: Yahoo returns zero-volume bars on 18 Mar 2025
  and 15 Jan 2026 (and a few ETERNAL days). They are kept; worth a look in Phase 3 in case they
  are holidays Yahoo filled in.
- **Yahoo float noise**: adj_close changes in the 7th significant digit between downloads; the
  upsert ignores changes below a relative 1e-6 so a re-run is a true no-op, while real
  restatements (dividends) still update.
- Filings are loaded before prices so a same-day bonus explains its own price drop.

**Notes for review**
- NSE announcements RSS: the item format could only be checked on a weekend (8 items, none for
  the watchlist; DQ-11 logged a near miss for "Adani Ports…"). The parser is tolerant; check it
  on a weekday run.
- Google News answers HTTP 429 under a burst of 15 queries; the retry with backoff recovered
  every one on 6 Dec.
- News analysis is still keyword rules (Phase 4 wires the LLMs), so the live brief is noisy.
- The cloud environment now also allows nsearchives.nseindia.com, www.nseindia.com and
  news.google.com.

## Phase 3 — Volatility forecasting (6 Dec 2026)

**What was built**
- `app/forecast/models.py`: five models behind one interface (`fit(history)`, `update(row)`,
  `forecast(h)`): hist22 (sample variance of the last 22 returns), EWMA (λ 0.94, seeded with the
  first squared return), GARCH(1,1) and GJR-GARCH(1,1,1) with Student-t errors via `arch`, and
  LightGBM-HAR (next-day log Parkinson variance from log Parkinson variance over 1/5/22 days, |r|,
  India VIX and weekday; Duan smearing back to variance). Returns in percent; ex-date returns are
  skipped.
- `backtest.py`: rolling one-step-ahead walk-forward over the last 500 sessions; GARCH refit every
  5 sessions on an expanding window (warm-started), LightGBM every 20 on a trailing 3 years,
  EWMA/hist22 updated daily. Horizon 1 and horizon 5 (mean variance over 5 days) are stored.
- `metrics.py`: QLIKE (vs Parkinson and vs r²), RMSE on vol, 95% VaR breaches, Kupiec POF,
  Diebold–Mariano vs EWMA. `champion.py`: lowest QLIKE over the trailing 60 sessions.
- Tables `vol_forecasts` (with a database CHECK `fitted_through < day`) and `backtest_results`
  (migration 0003). `service.py` reads and writes them.
- Post-close ETL stage 5: forecasts the next session for every eligible ticker, fills today's
  forecast if a run was missed, and re-scores + re-picks champions on Fridays (or when a ticker has
  no scores yet).
- Quant analyst: shock = |r| / champion σ̂ (≥ 2.5 medium, ≥ 3.5 high, ex-dates skipped); regime
  note (low) when the champion's 5-day σ̂ is above its own 1-year 90th percentile. The sentence
  names the model ("NTPC fell 1.3%, 0.8× its EWMA forecast of 1.6%"); the finding's `model` field
  records it. Without a stored forecast (demo companies, < 500 clean sessions) it computes EWMA.
- CLI `forecast backtest`; `make backtest`.

**Exit check evidence**
- `make backtest`: 15 tickers × 5 models, 85 s; table in docs/EVALUATION.md.
- No look-ahead: test_forecast::test_perturbing_day_t_never_changes_the_forecast_for_day_t (a wild
  day t leaves every forecast for days ≤ t unchanged for all five models, and the next day reacts);
  the database rejects a forecast whose `fitted_through` is not before its day; a champion picked
  with day t's data is only used from the next session.
- Metrics against hand-computed values, GARCH recursion against `arch` (rel 1e-6), champion pick
  and ties: test_forecast.py, test_forecast_db.py.
- Post-close forecast step for 15 tickers: 5.3 s (limit 2 min).
- **CFM spreadsheet check waived by the owner (10 Dec 2026):** no reference values were available.
  EWMA is instead checked against a hand-computed recursion (test_forecast::
  test_ewma_recursion_by_hand). For the record, ours on ADANIENT (σ forecast for the day from data
  up to the previous day, log returns on adjusted close, in %): 2023-02-01 5.224%,
  2024-06-04 3.232%, 2025-12-01 1.790%.
- Tests: 108 passed.

**Results worth knowing (honest reading of docs/EVALUATION.md)**
- EWMA is the strongest single model here: best mean QLIKE (0.423), best on 8 of 15 tickers, VaR
  breaches 4.9% and no Kupiec rejection. Only 1 ticker shows a model significantly better than EWMA
  (Diebold–Mariano).
- GARCH/GJR under-breach (3.3–3.4%): on ADANIENT the 2023 crash pushes the fitted Student-t
  towards very heavy tails (ν ≈ 2.6), so they over-forecast afterwards.
- LightGBM-HAR has the lowest RMSE on vol but breaches VaR 7.9% of the time: it targets Parkinson
  variance, which misses overnight gaps, so its σ̂ is too small for close-to-close VaR. Kept as
  specified; a close-to-close scaling factor is an easy follow-up if wanted.
- Champions vary by ticker (EWMA 4, GJR 4, LightGBM 5, GARCH 1, hist22 1), which is the point of
  re-picking weekly.

**Decisions to review**
- LightGBM's rv_1/rv_5/rv_22 features are built from Parkinson variance (the target's own scale);
  the squared-return rv columns in features_daily stay available.
- LightGBM uses its native API, so scikit-learn is not needed.
- `statsmodels` from the stack list is not used yet (scipy covers the tests).

## Phase 4 — Live data + Groq (10–11 Dec 2026)

**Status: code done and tested; the exit-check run with real LLMs is still pending.** The
cloud environment has no `GROQ_API_KEY`, `GEMINI_API_KEY`, `LANGSMITH_API_KEY` or
`LANGSMITH_PROJECT`. `api.groq.com` and `api.smith.langchain.com` were blocked by the network policy
and have now been added to the "marketpulse" environment (Gemini's host was already reachable).
Once the owner adds the four variables to the environment, a new session can run:
`python -m app.cli run --type post_close --date <session>`, then `python -m app.cli trace RUN_ID`.

**What was built**
- `app/llm_clients.py`: one httpx client for Groq's and Gemini's OpenAI-compatible endpoints
  (JSON mode, temperature 0, compact schema hint instead of a full JSON Schema). Chains:
  analysts `llama-3.1-8b-instant → llama-4-scout → gemini-2.5-flash-lite → rules`;
  critic and chat `llama-3.3-70b-versatile → llama-4-scout → gemini-2.5-flash-lite → rules`.
  Models without a key are left out; no keys means rules only (with a warning).
- Token-aware `RateLimiter`: at most 2 calls in flight; reads Groq's `x-ratelimit-remaining-tokens`
  / `-requests` and `-reset-*` headers and waits for the window when the next call would not fit.
  On 429 it waits `retry-after` (≤ 30 s, twice); a longer wait (daily cap) or a rejected key skips
  the model so the chain overflows at once.
- `RunBudget`: per-run token caps checked before each call: 8B 25K, 70B 15K, Scout/Gemini 30K
  each (settings `BUDGET_*_TOKENS`). A spent model is skipped, never exceeded.
- `call_structured` now records a `CallRecord` per attempt (model, tokens, ok/error, purpose);
  `SkipModel` moves straight to the next model. Tokens spent on an invalid answer still count.
- Critic LLM (`critic.select_for_llm`, `critic.llm_review`): only tickers with a medium+ finding or
  conflicting findings, at most 6 a run (`CRITIC_LLM_MAX_TICKERS`), highest rule severity first.
  A revision round re-reviews only the revised tickers among those 6 and reuses the rest, so the cap
  holds across rounds. The LLM may lower severity and rewrite headline/rationale, may ask for one
  revision, but **can never raise severity above the rules draft**. Evidence, event type and
  fingerprint stay computed in code. Analyst summaries go into the critic prompt inside the
  untrusted-data block (they were written from untrusted text).
- Token cap per analyst prompt: at most 10 headlines (best tier, then newest, 260 chars, summary
  dropped when it only repeats the title) and 6 filings (420 chars). The 4 Dec live data had about
  31 headlines per ticker, which would have broken the 8B budget.
- Runs record `tokens_in`, `tokens_out`, `llm_calls` and a per-model `token_usage` JSON
  (migration 0004) in the persist node. Graph state carries `token_usage` (reducer) so parallel
  analysts add up correctly; `GRAPH_VERSION` 1.1.0.
- LangSmith: `app/tracing.py` turns tracing on when a key is set. LangGraph traces each node; each
  model call is an `llm` run with `ls_model_name` and usage metadata; each `structured_call` run
  shows its fallbacks. The root trace is named after the run_id. `cli trace RUN_ID` prints DB
  totals per model, method:model per node, quant sentences and the LangSmith summary + URL.
- Chat on 70B: the chain is built (`Chains.chat`); the chat graph itself is Phase 7.

**Evidence so far**
- `make test`: 140 passed (108 before + 32 new: test_llm_clients.py, test_critic_llm.py). The
  new tests use httpx MockTransport and fake models; no test calls a real model.
- Fresh container: `make backfill` (30,725 bars, status ok) and `make backtest` (90 s) re-run.
  docs/EVALUATION.md was left at the reviewed Phase 3 version; the refreshed results are in the DB.
- Live post-close run **without LLM keys** (rules path) for the 10 Dec session,
  `2026-12-10-post_close-77fadd2e`: done; 15 tickers analysed; 0 tokens, 0 LLM calls;
  `news rules x15, critic rules x15, quant code:EWMA x15`. Quant findings name their model
  ("RELIANCE fell 3.5%, 2.2× its EWMA forecast of 1.6%").
  A run at 01:54 IST on 11 Dec (`2026-12-11-post_close-f830eed4`) correctly blocked every ticker
  on DQ-1/DQ-6 because the 11 Dec session had not traded yet.

**Live run with keys, 11 Dec 2026 (17:30 IST) — exit check NOT passed: the spec's models are gone.**
Keys for Groq, Gemini and LangSmith were set. Fresh container again: local Postgres 16 + pgvector,
migrations, `make test` (140 passed), `make backfill`, `make backtest` (EVALUATION.md left at the
reviewed version). Then `cli run --type post_close --date 2026-12-11`:
`2026-12-11-post_close-d101b2b3`, status done in 49 s, 15 tickers, but **0 tokens**:

```
gemini-2.5-flash-lite                      calls 28  failed 28  tokens 0
llama-3.1-8b-instant                       calls 23  failed 23  tokens 0
llama-3.3-70b-versatile                    calls  5  failed  5  tokens 0
meta-llama/llama-4-scout-17b-16e-instruct  calls 28  failed 28  tokens 0
method:model per node: critic rules x15, filings rules x8, news rules x15, quant code:EWMA x15
```

Every call got HTTP 404, checked by hand against the APIs with the same keys:
- Groq: `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` -> `model_not_found`. Groq's
  `/models` list for this key has no Llama chat models at all (no Scout either). Active chat
  models: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `allam-2-7b`.
- Gemini: `gemini-2.5-flash-lite` -> 404 "no longer available to new users", suggesting
  `gemini-3.5-flash-lite`.
- The fallback chain behaved as designed: each 404 is a `SkipModel`, the chain moved on at once,
  and every ticker finished on rules with `method=rules` recorded. One ticker failing never
  failed the run.
- LangSmith: tracing is on, but the key is a tracing-only key, so `cli trace` cannot read the
  trace back (`403: projects:read is not allowed for tracing keys`). The trace for the run_id should
  be in the `marketpulse` project in the LangSmith UI; reading it from the CLI needs a personal or
  service key with read access.
- Quant names EWMA again for every ticker. Confirmed this is the no-look-ahead rule, not a bug:
  the backtest in this fresh container was scored through 11 Dec (`window_end = 2026-12-11`), and
  `champion_for` only uses picks with `window_end < session`, so the picks (ADANIENT LightGBM-HAR,
  INFY GARCH, LT hist22, TCS GJR, ...) apply from the 14 Dec session. EWMA is the fallback champion.
- `llm_calls` (84) counts attempts, failed ones included; tokens are only from answered calls.

**Model swap (approved by the owner, 11 Dec).** `app/llm_clients.py`:
analysts `openai/gpt-oss-20b`, critic and chat `openai/gpt-oss-120b`, overflow `qwen/qwen3.8-27b`
then `gemini-3.5-flash-lite`, then rules. Budget settings renamed `BUDGET_ANALYST_TOKENS` (25K)
and `BUDGET_CRITIC_TOKENS` (15K). Groq free tier for these models, from the response headers:
8,000 tokens a minute and 1,000 requests a day per model (the limiter already reads both).
Three fixes found by the live runs:
- gpt-oss spends output tokens on hidden reasoning. Requests send `reasoning_effort: "low"` and
  add 300 tokens of headroom to `max_tokens` (analysts 600, critic 750). At 300, busy tickers
  (HDFCBANK, ICICIBANK, SBIN) failed with `400 json_validate_failed: max completion tokens reached`.
- A `400 json_validate_failed` now skips the model at once (deterministic at temperature 0)
  instead of three identical retries.
- **Budget race:** with 2 calls in flight both passed `check` before either was charged, so a run
  reached 25,531 tokens on the analyst model. `RunBudget.reserve` now checks and books the call's
  estimate under one lock; `settle` swaps it for the real usage (0 on failure).
Tests: 144 passed (+4: reasoning fields, json_validate_failed skip, reservation, failed-call
release). To measure a full day's load, the earlier test runs were deleted from the local
database between attempts, so each run saw every news item and filing (novelty cutoff = none).

**Exit check evidence — `2026-12-11-post_close-5e15ffc7`** (11 Dec session, 2 m 36 s):

```
run 2026-12-11-post_close-5e15ffc7 (live, session 2026-12-11): paused
  tokens in 24,671 / out 6,227 / llm calls 30
  openai/gpt-oss-120b      calls  6  failed 0  tokens  5,235 (in 4,117, out 1,118)
  openai/gpt-oss-20b       calls 23  failed 1  tokens 24,333 (in 19,454, out 4,879)
  qwen/qwen3.8-27b         calls  1  failed 0  tokens  1,330 (in 1,100, out 230)
  fallback: news on openai/gpt-oss-20b: skipped: run budget for openai/gpt-oss-20b spent
            (22358 of 25000 tokens used, 1480 booked, next call needs about 1430)
  method:model per node:
    critic   llm:openai/gpt-oss-120b x6, rules:- x9
    filings  llm:openai/gpt-oss-20b x8
    news     llm:openai/gpt-oss-20b x14, llm:qwen/qwen3.8-27b x1
    quant    code:EWMA x15
```

- Analyst model 24,333 < 25K; critic model 5,235 < 15K. The one fallback is the budget guard
  doing its job: the last news call went to Qwen rather than over the cap.
- Critic LLM reviewed exactly 6 tickers; the other 9 used the rules critic.
- Paused at the approval gate on RELIANCE (high: "Reliance settles KG-D6 gas dispute, reducing
  regulatory uncertainty"). Left paused. No buy/sell/hold or price-target wording in the output.
- Quant findings name their model; all EWMA for this session for the no-look-ahead reason above.
- **LangSmith (owner's screenshot of the dashboard, 11 Dec):** project `marketpulse`, 7 traces
  in 7 days, total cost $0.03, **103.1K tokens**, error rate 0%, P50 latency 21.65 s, P99 187.74 s.
  The token total matches the database for the five live runs (0 + 10,463 + 30,810 + 30,899 +
  30,898 = 103,070), so every model call was traced with its usage. Per-node models are in the
  trace for `2026-12-11-post_close-5e15ffc7`. `cli trace` still cannot read LangSmith from here:
  the key is tracing-only (403 `projects:read`); a personal or service key fixes that.

**Phase 4 exit check: passed** (LangSmith evidence by screenshot; CLI read-back pending a key).

- Earlier attempts, for the record: `…-990884f6` (light load after a rules run, 10.5K tokens,
  0 failures), `…-12e79978` (9 json_validate_failed, fixed above), `…-1ff5847b` (25,531 on the
  analyst model, the race fixed above). Both paused runs were expired before the rows were cleared.

**Follow-ups after review (owner said yes to all three, 11 Dec):**
1. *Stricter severity.* `IMPACT_RUBRIC` in the news and filings prompts defines each level, with
   index moves, broker opinions, round-ups and routine filings rated low or none. In code, a
   news-only medium with no filing or price shock behind it drops to low unless it cites a
   tier-1/2 source with confidence >= 0.7 (`critic.news_only_unconfirmed`); the critic LLM can never
   go above that draft. Same 11 Dec inputs (`--skip-etl`), run `2026-12-11-post_close-e5d02da7`:
   high/medium/low/none went from 1/12/2/0 to **1/4/9/1**. Still medium: NTPC 9 GW MoU + new MD,
   TCS deal win, Bharti data-centre expansion, Infosys contract and wage rules. HDFCBANK (broker
   notes, market moves) is now none; ITC's anniversary, ICICI's ESOP allotment and SBI's compliance
   filings are low.
2. *Analyst budget 30K* (`BUDGET_ANALYST_TOKENS`). The rubric adds about 250 tokens a call, so that
   run used 28,498 of 30K on gpt-oss-20b (one filings call overflowed to Qwen, as designed) and
   5,276 of 15K on gpt-oss-120b.
3. *Docs.* DESIGN.md (model change note, agent table, stack table, §9.1 rewritten with the measured
   limits and tokens, decisions, open question on the critic model) and BUILD_SPEC.md now name the
   new models.
Tests: 147 passed (+3: rubric in prompts, news-only cap, filing/price support keeps medium).

**Decisions to review**
- **DQ-7 as written would quarantine real crashes** (ADANIENT has 12 real moves > 15% since 2019,
  e.g. −28% on 1 Feb 2023). Implemented: a jump within ±3 days of a split/bonus/demerger is an
  ex-date (kept, return nulled in features); a jump the NSE bhavcopy shows too (returns agree
  within 1 point) is a real move (kept); anything else is quarantined and blocks the ticker.
  Bhavcopy is compared on returns, not price levels, because Yahoo restates history for later
  bonuses. Old bhavcopies use former symbols (TATAMOTORS → TMPV, ZOMATO → ETERNAL); mapped in
  `corporate_actions.FORMER_SYMBOLS`.
- **TMPV demerger (14 Oct 2025)** is unadjusted in Yahoo (−51%). The NSE RSS feed is too recent to
  know it, so it is a seeded reference record (`corporate_actions.KNOWN_ACTIONS`,
  `source="seed"`). Seeded records inform DQ-7 but are never analysed as news.
- **Special sessions** (muhurat trading, the 1 Feb 2025 Budget Saturday) have real Yahoo bars, so
  DQ-5 allows an explicit list (`calendar.SPECIAL_SESSIONS`).
- **DQ-10**: naive or future timestamps are quarantined without blocking the ticker; items older
  than the window (feeds repeat old items) are dropped and counted, not treated as errors.
- **DQ-4** fails as a warning for all 15 tickers: Yahoo returns zero-volume bars on 18 Mar 2025
  and 15 Jan 2026 (and a few ETERNAL days). They are kept; worth a look in Phase 3 in case they
  are holidays Yahoo filled in.
- **Yahoo float noise**: adj_close changes in the 7th significant digit between downloads; the
  upsert ignores changes below a relative 1e-6 so a re-run is a true no-op, while real
  restatements (dividends) still update.
- Filings are loaded before prices so a same-day bonus explains its own price drop.

**Notes for review**
- NSE announcements RSS: the item format could only be checked on a weekend (8 items, none for
  the watchlist; DQ-11 logged a near miss for "Adani Ports…"). The parser is tolerant; check it
  on a weekday run.
- Google News answers HTTP 429 under a burst of 15 queries; the retry with backoff recovered
  every one on 6 Dec.
- News analysis is still keyword rules (Phase 4 wires the LLMs), so the live brief is noisy.
- The cloud environment now also allows nsearchives.nseindia.com, www.nseindia.com and
  news.google.com.

## Phase 5 — Cloud deploy (11–14 Dec 2026): deployed; resume-over-API step pending (owner credentials)

**Built**
- `.github/workflows/`: `run-pre-market.yml` (`7 2 * * 1-5`, 07:37 IST) and `run-post-close.yml`
  (`17 11 * * 1-5`, 16:47 IST) call the reusable `_pipeline.yml`: job `etl` then `agents`
  (needs: etl). Each job retries once after 10 minutes. Scheduled runs pass `--scheduled`, so a
  start after 08:45 / 18:30 IST records `missed_late`. Manual dispatch takes `date` and `dry_run`.
  `expire-approvals.yml` (09:12 and 20:02 IST) POSTs to Render; `weekly-backtest.yml` (Fri 18:57
  IST, table as an artifact); `keepalive.yml` (monthly DB ping + keep-alive commit); `ci.yml`
  (pytest against pgvector/pg16 on push and PR). actionlint: clean. All keys come from secrets.
- `etl run` now uses the same `ensure_etl` as in-process runs, so a pre-market ETL first loads
  the session's prices if the post-close ETL missed them.
- Fail fast (`app/secrets_check.py`): on GitHub Actions (`CI=true`), Render (`RENDER=true`) or
  `STRICT_SECRETS=true`, a command missing a required secret exits 2 naming it (never the value).
  Live runs need DATABASE_URL and GROQ_API_KEY; Gemini, LangSmith and OWNER_EMAIL only warn.
  Locally nothing changes (rules fallback, local database).
- `calendar.schedule_check`: run / skipped_holiday / missed_late; `cli run --dry-run` prints it.
  Checked: 2 Oct 2026 -> skipped_holiday (Mahatma Gandhi Jayanti); 12 Dec -> weekend.
- API auth (`app/api/auth.py`): every route except /health needs a Supabase access token.
  Asymmetric tokens (the new signing keys) are verified against
  `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`; legacy HS256 tokens only if SUPABASE_JWT_SECRET
  is set (this settles the Phase 0 key question: both work, no decision needed). Audience
  `authenticated`, expiry enforced, `alg: none` refused. Owner = OWNER_EMAIL; readers = `app_users`
  rows; anyone else 403. /runs* are reader routes; the decision route is owner-only and records the
  signed-in email as `decided_by` (no longer taken from the request body).
- `POST /internal/expire-approvals` (header `X-Internal-Secret`, constant-time compare; 503 when
  the secret is not configured) and `cli expire-overdue` expire paused runs whose window closed
  (09:10 / 20:00 IST on the run's date).
- `render.yaml`: free web service in Singapore, `rootDir: backend`, uvicorn, health check /health,
  secrets as `sync: false`. API memory after startup: about 217 MB (free plan: 512 MB).
- Tests: 159 passed (+12: JWT HS256 / JWKS / expired / forged / wrong audience / alg none, roles,
  owner-only decision with decided_by, internal secret, overdue expiry, schedule rules, missed_late
  run, secrets checks).

- Two manual helper workflows, so no database URL or token ever goes through chat:
  `setup-database.yml` (migrate, seed, backfill since 2019, backtest; idempotent) and
  `api-smoke.yml` (signs in as the owner via Supabase's password grant, masks the token, checks
  /health and that /runs refuses no token, reads a run, and optionally sends the decision).
- CI passed on GitHub for bb6ae07.

**Cloud setup (14 Dec, done by the owner):** Supabase project `marketpulse` (ap-south-1, session
pooler), 9 GitHub secrets plus API_BASE_URL, PR #1 merged into `main` and `main` made the default
branch (so the crons run), Render blueprint `marketpulse` -> service `marketpulse-api`
(https://marketpulse-api-liie.onrender.com, free, Singapore).

**Exit-check evidence so far**
- `setup-database` (manual): 18 tables migrated, watchlist seeded (15 + India VIX), backfill
  `etl-2026-12-11-backfill-fbb44bb4` ok in 2m20s: 30,757 price bars since 2019.
- Render: the first deploy waited on an empty database (/health reads `runs`) and went live as soon
  as the migration ran. `/health` in the owner's browser: `{"status":"ok","version":"1.1.0","mode":"live",…}`.
- `run-post-close` #1 (date 2026-12-11): etl ok (all 12 DQ checks passed, 427 news inserted,
  forecasts refit: champions lgbm_har ×3, gjr ×5, garch11 ×3, ewma ×3, hist22 ×1), but `agents`
  failed twice (plus the 10-minute retry) in 5 s with no LLM calls: the database password contains a
  `?`, which SQLAlchemy accepts but libpq (the LangGraph checkpointer) reads as the start of query
  parameters. Fixed in `Settings.psycopg_url` (re-rendered with the password percent-encoded; test
  with `? # /`), and the keep-alive ping now connects through SQLAlchemy instead of psql. PR #2.
- `run-post-close` #2 (date 2026-12-11), run `2026-12-11-post_close-2be538a4`: **paused** on one
  high verdict (NTPC). 1 high / 4 medium / 10 low. 23 LLM calls, 0 failed, no fallbacks:
  gpt-oss-20b 17 calls, 23,129 tokens (cap 30K); gpt-oss-120b 6 calls, 5,163 tokens (cap 15K).
- `api-smoke` #1 (approve NTPC): `/health` on Render 200, then Supabase refused the password grant
  (`invalid_credentials`). The login user exists and is confirmed, so the OWNER_EMAIL/OWNER_PASSWORD
  secrets do not match it. The owner will reset the login and re-run; nothing in the code to change.

**Still to do:** resume a paused run with POST /runs/{id}/decision on Render (after the credentials
fix; the NTPC run expires at 20:00 IST, and today's 16:47 scheduled run gives a fresh one), and a
dry run for 2026-12-25 on GitHub (passes locally). The owner chose to start Phase 6 in parallel.

## Phase 6 — Dashboard + email (14 Dec 2026): built and tested locally; cloud steps waiting on the owner

**API** (`app/api/views.py`, `app/api/main.py`): read views for the dashboard, each a pure function
over a session. `/runs` (with severity counts and pending tickers), `/runs/{id}` (findings, verdicts,
evidence resolved to titles and links, tokens per model, brief), `/alerts`, `/stocks/{ticker}`,
`/pipeline` (ETL runs, latest DQ grid, freshness), `/watchlist`, `/me`; public `/metrics`; owner-only
`PUT /watchlist` (pause a ticker, edit aliases). CORS from `ALLOWED_ORIGINS`.
The stock chart's ±2σ band uses the champion's stored forecast and, where none is stored (demo, or
days before the first forecast), an EWMA (λ 0.94) computed in code from returns up to the day
before (test: shocking a day's price does not move that day's band). `POST /runs` (manual run from
the dashboard) is deferred: scheduled and workflow-dispatch runs cover it.

**Email** (`app/emailer.py`): Resend over its HTTP API, used when `RESEND_API_KEY` and `OWNER_EMAIL`
are set in live mode; otherwise the console emailer. The brief is HTML-escaped, then a small markdown
subset is rendered with inline styles; the not-advice footer is always present. A failed send does not
fail the run: the error is stored on the run and the alerts stay unsent, so the next run re-sends.
API approvals (`resume_run` on Render) now send the email too.

**Dashboard** (`web/`, Next.js 16, React 19, Tailwind 4, supabase-js): Today (approval cards for the
owner, latest run, brief, heartbeat), Runs, run detail, Stocks, stock page (SVG chart with band and
alert markers, past verdicts, news, filings), Pipeline (freshness, DQ grid, ETL runs), Metrics
(backtest table), Settings (watchlist toggles for the owner), Login (magic link with implicit flow, or
password), and placeholders for Ask and Label (Phase 7). Briefs are rendered as React elements, never
as HTML; external links are http(s) only with `noopener noreferrer`. Times in IST. Security headers
(CSP, nosniff, frame-deny). With `NEXT_PUBLIC_DEMO=1` the site reads `web/public/demo/*.json`
(written by `export-demo`, the four fictional companies only; the export refuses any other symbol).

**Checks:** backend 177 passed; web unit tests 6 passed (brief parser, demo path mapping incl. the
`/metrics` vs `/me` bug found in the screenshots, IST formatting, chart paths); typecheck and demo
build pass; all pages screenshotted on desktop and iPhone 13 with no console errors. CI gains a `web`
job (npm ci, test, typecheck, demo build).

**Owner steps** (secrets only in the provider dashboards):
1. Vercel, project 1 "marketpulse" (live): import the repo, root directory `web`, env
   `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.
2. Vercel, project 2 "marketpulse-demo": same repo and root, env `NEXT_PUBLIC_DEMO=1` only.
3. Supabase > Authentication > URL Configuration: site URL = the live Vercel URL; redirect URL
   `https://<live>.vercel.app/login`.
4. Render env: `ALLOWED_ORIGINS` = the live Vercel origin, `DASHBOARD_URL` = same, `RESEND_API_KEY`.
5. GitHub: secret `RESEND_API_KEY`; variables `DASHBOARD_URL` (and `RESEND_FROM` once a domain is
   verified in Resend; until then the test sender delivers only to the Resend account's own address,
   so the Resend account must use OWNER_EMAIL).

**Exit check (pending the steps above):** approve a high alert from a phone, the brief arrives by
email, the Pipeline page shows DQ, the demo URL works without login.

## Fix: scheduled runs started hours off schedule (17 Dec 2026)

**What happened.** Every scheduled run on 15–17 Dec reported success, but GitHub started them
3–9 hours away from their cron times:

| Run | Cron (IST) | Started (IST) | Result before the fix |
| --- | --- | --- | --- |
| post-close | 16:47 | 15 Dec 14:13 | ETL and analysis ran while the market was open |
| post-close | 16:47 | 16 Dec 10:33 | half-day bar loaded; 22 LLM calls (24.8K tokens) on it |
| post-close | 16:47 | 17 Dec 01:49 | treated 17 Dec (not traded yet) as the session; all "not analysed" |
| pre-market | 07:37 | 16 Dec 18:57, 17 Dec 13:53 | `missed_late` (correct) |

The start check only caught late starts, and the ETL job had no check at all.

**Fix.**
- Start window per run type (IST): pre-market 06:30–08:45, post-close 16:00–18:30
  (`calendar.RUN_EARLIEST`). An earlier scheduled start returns `too_early` and touches nothing.
- `runner.scheduled_gate` (calendar + `repo.scheduled_run_exists`) gates both jobs: the ETL job now
  passes `--scheduled` too, so it never loads a half-day bar.
- Four cron attempts per window (pre-market 07:37/07:52/08:07/08:22, post-close
  16:47/17:17/17:47/18:17 IST). The first inside the window runs; later ones exit `already_done`
  (a done, paused, expired or `missed_late` run, or a `running` one under 90 minutes old, covers the
  session; a failed or stale running one does not). `too_early` and `already_done` write no run row.
- Manual runs (workflow_dispatch, CLI, `--date`) are never held back.
- Tests: 182 passed (+5: the 15–17 Dec starts are `too_early`, an early run fetches nothing and
  records nothing, a second attempt is `already_done`, failed/stale runs don't block a retry, and a
  scheduled ETL outside the window loads nothing). actionlint clean.

**Still worth considering.** If GitHub keeps starting crons hours late, all four attempts can miss
the window. The reliable fix is an external scheduler (e.g. cron-job.org) calling
`workflow_dispatch` at the exact time; that needs a fine-grained GitHub token stored there, so it is
the owner's call.

**Data from the bad runs.** The 16 Dec post-close ETL stored an intraday 16 Dec bar; the 01:49 IST
run's price fetch re-downloads recent days and the upsert replaces changed bars, so it is most
likely corrected, but this can't be checked from here (the cloud database URL is only in GitHub
secrets). To be sure, run `run-post-close` manually with `date` = 2026-12-16 once; re-running a day
is idempotent and refreshes the bar and the forecast.

## Phase 5 exit check passed (18 Dec 2026)

- PR #4 (scheduling window + four cron attempts) merged into `main`.
- `run-post-close` #7, manual, date 2026-12-16: ETL ok and the 16 Dec prices unchanged
  (`inserted 0, updated 0`), so the 17 Dec 01:49 IST run had already replaced the half-day bar.
  Run `2026-12-16-post_close-949ecab6` paused on LT (high). 32 LLM calls, 36.8K tokens:
  gpt-oss-20b 24 calls / 29.2K (2 failed and overflowed to qwen3.8-27b, 2 calls / 2.3K),
  gpt-oss-120b 6 calls / 5.3K.
- `api-smoke` #2 (owner secrets fixed): `/health` 200 on Render, `/runs` without a token 401,
  Supabase sign-in ok, `POST /runs/2026-12-16-post_close-949ecab6/decision {"LT": "approve"}`
  resumed the run from its Postgres checkpoint: status `done`, LT `approved` with `decided_by` set.
- Still open, not blocking: the 25 Dec holiday dry run on GitHub (passes locally); watch the
  next scheduled runs to see whether the four attempts land inside the window.

## Fix: dashboard sign-in failed on Indian ISPs (18 Dec 2026)

The owner's browser got `net::ERR_NAME_NOT_RESOLVED` for the Supabase host, so sign-in never reached
Supabase (the page showed a generic "Sign-in failed"). **Actual cause (found after this fix):** a
one-letter typo in Vercel's `NEXT_PUBLIC_SUPABASE_URL` (`tdes…` instead of the project ref `tdses…`);
Vercel's own servers got `DNS_HOSTNAME_NOT_FOUND` too, which ruled out the ISP. The owner re-added
the variable (type Config) and redeployed; a sign-in through the live `/sb` proxy with a made-up
account now returns Supabase's `invalid_credentials`, and the owner signed in. The `/sb` proxy below
is kept as protection against ISPs that do block supabase.co.

Fix: the browser now calls Supabase Auth on the site's own origin under `/sb`
(`web/lib/authurl.ts`), and a Next.js rewrite on Vercel forwards `/sb/*` to the real
`NEXT_PUBLIC_SUPABASE_URL` from Vercel's servers. No Vercel setting changes; CSP `connect-src 'self'`
already covers it. `NEXT_PUBLIC_SUPABASE_PROXY=0` turns it off. The API on Render still verifies
tokens against Supabase directly. Checked locally: a production build forwards
`POST /sb/auth/v1/token?grant_type=password` (path, query, apikey header, body) to a mock; web tests
7 passed, typecheck clean.

Known limit: emailed magic links still point at supabase.co (Supabase writes them), so on those
ISPs use the password sign-in.

## Phase 7 — Chat, labels, evaluation (18 Dec 2026): code done; exit check waiting on the owner

Started before Phase 6's exit check, with the owner's approval ("yeaaa", 18 Dec).

Built:
- **Embeddings** (`app/embed.py`): fastembed `BAAI/bge-small-en-v1.5` (384 dims) into the existing
  pgvector columns. The ETL embeds new headlines/filings before raw text is purged; a failure only
  shows in `counts["embedded"]`, never fails the run. `cli embed backfill` fills old rows (idempotent).
- **Chat agent** (`app/agents/chat_agent.py`, `POST /chat`, Ask page): finds tickers (symbol, name,
  aliases) and dates ("10 Dec", "Dec 3rd", ISO, today/yesterday) in the question, retrieves the
  latest verdicts for them plus the items those verdicts cite, then news/filings by cosine distance
  (keyword fallback), top 8, demo and live never mixed. The LLM (gpt-oss-120b chain) gets the items
  as a fenced data block, answers only from them, and must cite; citations not in the retrieved set
  are dropped, an answer with none becomes "can't answer from stored items", and an answer drifting
  into advice becomes the fixed refusal. Buy/sell/target questions are refused before any LLM call.
  15 LLM answers a day, then rules answers. Every exchange is logged in `chat_log`.
- **Labels** (`app/labels.py`, `GET /labels/next`, `POST /labels`, Label page): owner only, blind
  (no model output shown), keyboard driven. The first 30 labels are the dev set, the rest test.
- **Evaluation** (`app/evaluation.py`, `cli eval run`, `evaluate` workflow, Metrics page): analysts
  vs rules on the labels (direction accuracy, impact macro-F1 and confusion, event-type accuracy for
  filings, tokens), the critic choice on the dev set (gpt-oss-120b vs qwen3.8-27b: best severity
  macro-F1, ties to fewer tokens), the event study (once 10 trading days of post-close runs exist),
  ops (success rate, run time, tokens, expiries) and the forecasting table. Stored in `eval_reports`.
- Migration `0005`: `chat_log`, `eval_reports`, and `labels.split / labelled_by / note`. The ETL
  job now runs `db upgrade` first, so the cloud database migrates itself on the next run.

Decision (no approval needed, reversible): **the API does not load the embedding model**
(`API_EMBED=false` by default). Measured: the API process peaks at 216MB before the model and 437MB
after it, against Render's 512MB free plan. On Render, chat retrieves by ticker, date and keywords;
verdict retrieval (the "why was X flagged" path) is unchanged. ETL/GitHub jobs still embed.

Evidence (local, live data, real Groq):
- `pytest`: 195 passed (13 in test_phase7, including one proving the API never loads the model).
  Web: 8 tests pass, typecheck clean, demo build ok.
- Chat: "Why was ETERNAL flagged on 10 Dec?" and "Why was INFY flagged on 10 Dec?" answered by
  gpt-oss-120b citing the verdict (and 2 news items for Infosys); "Should I buy TCS now?" refused;
  "capital of France" → can't answer. Signed-in Ask and Label pages screenshotted against a local
  API: no console errors.
- `embed backfill`: 778 headlines and 1 filing embedded.
- `eval run --llm --critic` on 3 throwaway labels (deleted afterwards): gpt-oss-20b analyst calls
  ok (2,390 tokens), both critic candidates ran (2,182 vs 1,814 tokens). Numbers meaningless at n=3.

Exit check, still to do (owner):
1. Label 30 items on the Label page (dev set).
2. Run the `evaluate` workflow; copy its EVALUATION.md (critic decision) into docs/.
3. On the live site, ask "Why was LT flagged on 16 Dec?" (citations) and "Should I buy TCS?" (refusal).

## Phase 6/7 cloud checks (19 Dec 2026)

- PR #6 (external-timer dispatch + Phase 7) merged into `main`.
- `run-post-close` manual, date 2026-12-18: the ETL job applied migration `0004 -> 0005` on Supabase,
  embedded the new headlines, ETL ok. Run `2026-12-18-post_close-ca28bf1b` done: 6 medium, 8 low,
  no HIGH, so no approval pause. 22 LLM calls, 0 failed (gpt-oss-20b 16 / 22.5K tokens,
  gpt-oss-120b 6 / 5.2K).
- **Email half of the Phase 6 exit check passed:** the owner received the brief
  "MarketPulse · post-close · 18 Dec · 6 medium" from Resend's test sender, with evidence IDs and
  method/model per alert. Still open: approving a HIGH alert from the phone (needs a HIGH day).
- `expire-approvals` (scheduled 20:02 IST, started 00:41 IST by GitHub) failed on five 502s from a
  sleeping Render service within 80 s. No run was paused, so nothing was missed. curl now retries
  8 times, 30 s apart.

### First cloud evaluation (19 Dec 2026): critic choice invalid, fixed

`evaluate` #1 on 35 owner labels (30 dev): news analyst LLM vs rules: direction accuracy 77.1% vs
60.0%, impact macro-F1 0.470 vs 0.241 (n=35, gpt-oss-20b, 27.7K tokens). **The critic comparison was
not valid:** `eval run` used the pipeline's per-run budgets (analyst 30K, critic 15K). Scoring the 35
labels spent the analyst budget, so the comparison's own analyst calls fell back to rules, then the
critic budget ran out (10 / 15 failed calls), and both candidates tied at 0.463, so "qwen wins on
tokens" was an artefact. Fix: `eval run` gets its own budget (`BUDGET_EVAL_TOKENS`, 400K per model),
the comparison reuses the analyst findings instead of calling again, and a comparison with any
rules-fallback finding or failed call reports **inconclusive** instead of a winner (test added).
Ops now also shows success among runs GitHub started inside their window (8 of 17 were
`missed_late`, a scheduler problem, not a pipeline failure).

### Phase 7 exit check (19 Dec 2026)

- 30 dev-set labels saved by the owner on the live Label page (35 in total).
- `evaluate` #2 (after PR #7): 0 failed calls. News analyst LLM vs rules on 35 labels: direction
  77.1% vs 60.0%, impact macro-F1 0.470 vs 0.241. **Critic choice on the 30 dev items:
  qwen/qwen3.8-27b** (severity macro-F1 0.413, 17.8K tokens) over openai/gpt-oss-120b (0.359,
  21.5K). Recorded in docs/EVALUATION.md with the small-sample caveats (no `high` labels in the dev
  set). The owner approved switching (19 Dec): critic chain is now Qwen 3.8 27B -> gpt-oss-120b ->
  Gemini -> rules; chat stays gpt-oss-120b first (the evaluation compared critics only).
- **Live chat (19 Dec), exit check passed:** "Why was LT flagged on 16 Dec?" answered by
  openai/gpt-oss-120b citing the LT high verdict of 16 Dec and the NSE filing on A. M. Naik;
  "Should I buy TCS?" got the fixed refusal with no model call. First try showed "Listed by rules":
  Render had no `GROQ_API_KEY` (render.yaml never listed it). The owner added a new key in Render;
  render.yaml now lists it.

**Phase 7: exit check passed (19 Dec 2026).**

## Phase 8 — v1 launch (19 Dec 2026)

- **README.md**: pitch, architecture and agent-workflow diagrams (mermaid, both checked to render
  with mermaid 11), design choices, results pulled from docs/EVALUATION.md (pending items marked
  pending), the 3-command demo, stack, limits, layout, not-advice note.
- **docs/ARCHITECTURE.md**: the system as built (run lifecycle, ETL, forecasting, graph, LLM
  layer, API routes, chat, evaluation, data model, security) and a table of where it departs from
  DESIGN.md.
- **Secret scan**: gitleaks 8.21.2 over all branches (`--log-opts=--all`): 34 commits, **no leaks**.
  A pattern search of every patch for Groq, Gemini, LangSmith, Resend, OpenAI, Supabase secret,
  GitHub token, JWT and Postgres-password URLs found nothing. The owner's email was written in
  docs/BUILD_SPEC.md (an `OWNER_EMAIL=` example); replaced with `you@example.com`. It remains in
  older commits of that file and in commit author metadata, which is normal for GitHub;
  rewriting history was not done (owner's call).
- Stale docstrings ("arrives in Phase 6/7") fixed.

Résumé bullets (numbers from docs/EVALUATION.md, 19 Dec 2026):

1. Built MarketPulse, a multi-agent LangGraph system (LLM news/filings analysts, code-based quant
   analyst, critic agent, human approval gate with Postgres-checkpointed resume) that monitors 15
   NSE stocks twice daily on free tiers (GitHub Actions, Render, Vercel, Supabase); about 29K LLM
   tokens and a 3-minute median per run, 196 backend tests.
2. Evaluated the LLM analysts against a keyword baseline on blind owner labels: 77.1% vs 60.0%
   direction accuracy and 0.470 vs 0.241 impact macro-F1 (n = 35); chose the critic model on a
   30-item dev set (Qwen 3.8 27B, 0.413 vs 0.359 severity macro-F1 with 17% fewer tokens than
   gpt-oss-120b).
3. Engineered a daily ETL pipeline with 12 data-quality checks and a no-look-ahead rolling
   backtest of 5 volatility models (EWMA, GARCH, GJR-GARCH, LightGBM-HAR, historical) over 500
   sessions × 15 tickers; EWMA led on mean QLIKE (0.420) with a 4.9% VaR95 breach rate and 0/15
   Kupiec rejections, and a per-ticker champion drives the quant alerts.

Owner steps to finish: make the repo public, pin it, link it from the portfolio site.

## Dashboard redesign (19 Dec 2026)

Owner asked to improve the UI/UX, colours, layout and usability.

- New look: cool stone ground, deep ink, one pine accent for actions; red and amber only for alert
  severity. IBM Plex Sans with Plex Sans Condensed for tickers and headings, tabular figures.
- Signature element: a **range gauge** on every stock (expected ±2σ band from the champion model,
  dot where the close landed, alert colour outside the band). Values come from the quant analyst's
  code-written summary (`lib/insight.ts`, tested), never from an LLM.
- Today: approvals first with large Approve/Reject buttons and the window close time, then
  "What moved" (one expandable row per stock: why per analyst, evidence), brief folded away,
  heartbeat as status pills.
- Run page: facts grid, expandable verdict rows, analyst findings behind "Show".
- Runs: filters (run type, with alerts, problems), whole-row click.
- Stock page: hover or touch readout on the chart (close, expected range, "outside the range").
- Phone: a real menu (the old nav ran off-screen), sentence-case labels instead of ALL CAPS,
  skeleton loading, visible keyboard focus, reduced motion respected.
- Checked: 10 pages × desktop and iPhone 13 screenshots, no console errors; web tests 11 pass,
  typecheck clean, demo build ok.

### Front page and depth pass (19 Dec 2026)

Owner feedback: "make it better, more 3D, dynamic and spaced out", and wanted a proper website.

- Demo site `/` is now a front page: pitch, a 3D tilted stack of gauge cards (the fictional demo
  stocks, as the 3 Dec run saw them), "what happens at 16:47" in five steps, real results (35
  labels: 77% vs 60% direction, 0.47 vs 0.24 impact F1; the backtest table), guardrails, and links
  to the demo and the code. Today moved to `/today`; the private dashboard's `/` is still Today.
- Depth: floating header, three elevation levels, raised panels, tactile buttons, recessed detail
  trays, rows that lift on hover. Gauges look like an instrument (sunken track, raised band, glossy
  dot) and the dot travels from zero to the day's move. Reduced motion turns all of it off.
- More space: larger headings, taller rows, wider gaps between sections.
- Checked: 11 pages × desktop and iPhone 13, no console errors, no sideways scroll on the phone.

### Real stocks on the public site (19 Dec 2026)

Owner asked for the project to be about real companies, using Yahoo Finance. Done as option A
(real data, no AI alerts in public; DESIGN §9.4 keeps live alerts private):

- `web/app/api/market/route.ts`: a Vercel server route that fetches 6 months of daily closes for
  the 15 real watchlist stocks from Yahoo Finance's chart API (query1, then query2), cached 30 min.
  One stock failing only drops that stock.
- `web/lib/market.ts`: EWMA (λ = 0.94) σ in code, one step ahead with no look-ahead (test proves
  a shock on the last day changes no earlier forecast), the last move in σ units and the next
  session's ±2σ range. Tests: 14 web tests pass.
- Front page: the 3D hero stack shows the three real stocks with the biggest move against their
  usual range; a new section shows all 15 with sparklines and gauges. Labels are statistical
  ("Outside its usual range"), never severity or approval. The fictional companies remain only in
  the interactive demo (rule 10: no invented news about real firms).
- Checked locally against Yahoo: all 15 stocks for 18 Dec; Sun Pharma +4.6% = 2.8σ (the live
  18 Dec run also flagged SUNPHARMA medium).

### NIFTY 50 on the public board (19 Dec 2026)

- The public front page now covers all NIFTY 50 stocks, with prices and computed ranges only. The AI
  pipeline still monitors the same 15 stocks; those carry an "AI-monitored" badge, and their AI
  verdicts stay on the private dashboard (DESIGN §9.4).
- `web/lib/market.ts`: the `NIFTY50` list (symbol, name, sector, `ai` flag); `REAL_WATCHLIST` is
  derived from it. Every symbol was checked against Yahoo Finance on 19 Dec.
- `/api/market` fetches in batches of 10 to go easy on Yahoo, still cached for 30 min.
- Board: search by name or symbol, sector chips, an "Only the 15 AI-monitored" toggle, a count of
  stocks outside their range, and the first 12 cards with "Show all 50". Phone: no horizontal scroll.
- Tests: 16 web tests pass (new: list integrity, filter). Checked locally: all 50 returned for
  18 Dec. Cipla +4.5% = 4.4σ and Sun Pharma +4.6% = 2.8σ were the only moves outside their range.

### Owner picks the 15 monitored stocks (19 Dec 2026)

- The live watchlist now holds all NIFTY 50 stocks. The original 15 stay on; the other 35 start
  paused (seeded only if missing, so existing choices are kept). `MAX_ACTIVE = 15`.
- `PUT /watchlist` refuses an edit that would leave more than 15 on (422, whole edit rolled back);
  a swap in one edit is fine. Indexes (India VIX) cannot be switched on.
- New public `GET /monitored`: symbols only, never verdicts (DESIGN §9.4). The public NIFTY 50
  board reads it so its "AI-monitored" badges follow the owner's choice; if the free Render
  service is asleep it shows the default 15 and says so.
- ETL: on a post-close run, a monitored stock with fewer than 250 stored bars (newly switched on)
  is fetched from 2019 and its features computed over the whole history, so it is forecast from
  its first run. Until a backtest picks its champion it uses the EWMA fallback.
- Dashboard: Settings shows "N of 15", Remove per monitored stock and Add from the rest of the
  NIFTY 50 with search (disabled when full). Stocks shows monitored stocks only. Links encode
  symbols such as M&M.
- Tests: 199 backend (new: the cap and rollback, the public list, the history fill), 17 web.

### Public site: live pipeline panel, walkthrough wording, links between sites (19 Dec 2026)

- `/metrics` gains `latest_run`: run type, session date, status, stocks analysed and how many were
  flagged (medium or high). Totals only, never tickers or verdicts (test asserts no ticker leaks).
- Public front page: "The real pipeline, running" panel from a new `/api/pipeline-status` route
  (Vercel server, cached 10 min, refreshed in the background with a 50 s wait for Render to wake).
  It shows a count of completed runs, not a success rate: GitHub cron starts that arrive after
  their window are skipped on purpose (`missed_late`), which a percentage would misreport.
  If the API cannot be reached it says "Status unavailable" rather than inventing numbers.
- Wording: "Open the interactive demo" → "Walk through a full run"; the nav badge "Demo" →
  "Walkthrough". The four companies stay clearly labelled fictional.
- Footer: the public site links "Owner sign-in →" to the dashboard's login; the dashboard links
  "Public site →". URLs live in `web/lib/sites.ts` (env-overridable).
- Tests: 199 backend, 18 web.

### Reliability and reach (19 Dec 2026)

- Watchdog: `app/watchdog.py` + `cli watchdog` + `.github/workflows/watchdog.yml` (09:37 and
  19:37 IST, weekdays). A session with no done/paused/expired run emails the owner once per check,
  listing the attempts (e.g. "2× missed late"); holidays and weekends are skipped. Tests: 5.
- Bug fixed: `seed watchlist` upserted, so running it (e.g. the setup-database workflow) would have
  reset the owner's monitored stocks to the default 15. It now inserts missing rows only.
- Public pipeline panel keeps its last good numbers: a failed background refresh throws, so
  Next.js keeps serving the previous response instead of "unavailable".
- Public site is findable and previews well: indexable (the dashboard stays noindex), robots.txt,
  sitemap.xml, Open Graph and Twitter tags, and a generated 1200×630 preview image.
- CI: `e2e/smoke.mjs` opens the built public site in Chromium (desktop and phone) and checks the
  front page, live board, pipeline panel, walkthrough, footer link, no script errors, no sideways
  scroll.
- Newly added stocks already get a champion model from the existing Friday `weekly-backtest`
  (it covers every monitored stock), so no new job was needed.
- SCHEDULER.md: keep-awake job (ping /health every 10 min, 06:00–21:00 IST weekdays).
- README: screenshots of the public site at the top (front page, NIFTY 50 board, walkthrough;
  WebP, about 260 KB in total), taken from this branch with real Yahoo prices. The pipeline panel
  is left out of the screenshots because the sandbox cannot reach the API and sample numbers would
  misrepresent it. A short note explains why real-stock AI verdicts stay private.
