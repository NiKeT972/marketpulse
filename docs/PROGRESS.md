# MarketPulse progress

## Phase 0: setup checklist (waiting on the owner)

- [ ] v0.1 code pushed to the repo (still not available; Phase 1 was rebuilt from DESIGN.md, see below)
- [ ] Supabase project (Mumbai, ap-south-1); pgvector enabled
- [ ] Groq API key; free-tier limits checked in the console
- [ ] Google AI Studio key (Gemini overflow)
- [ ] Resend account and API key
- [ ] Render account linked to GitHub (needed in Phase 5)
- [ ] Vercel project for `web/` (needed in Phase 6)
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
- Live mode refuses to run until the Phase 2 ETL exists (`--demo` works).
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
