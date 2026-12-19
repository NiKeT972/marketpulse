# MarketPulse evaluation (19 Dec 2026, 14:03 IST)

> **Reading these numbers (19 Dec 2026).** Source: `evaluate` workflow run #2 (cloud database, live
> data, real Groq models). The labels are the owner's 35 first labels (30 dev + 5 test), so every
> figure here is small-sample. The DESIGN §11 targets (150 headlines, 100 filings) are not met yet.
> The dev set has no `high` labels, so severity on big events is untested. Critic choice: on 30 dev
> items Qwen 3.8 27B scored 0.413 severity macro-F1 vs 0.359 for gpt-oss-120b, with 0 failed calls
> each. That is a difference of a few items, recorded as the dev-set decision, not a strong result.
> Run #1 (same day) is void: a shared run budget made both critics fall back and tie (fixed in PR #7).

Every number below is computed in code from stored data (DESIGN §11). Labels are the owner's, made blind to the model on the Label page.

Labels: 35 in total (35 headlines, 0 filings); dev set 30/30.

## News analyst (all split, 35 items)

| Metric | Rules | LLM |
| --- | ---: | ---: |
| Direction accuracy | 60.0% | 77.1% |
| Impact macro-F1 | 0.241 | 0.470 |
| Impact accuracy | 45.7% | 54.3% |
| Tokens | 0 | 27,698 |

LLM models used: {'openai/gpt-oss-20b': 35}; methods: {'llm': 35}.

Impact confusion (rows = label, columns = llm):

| label \ pred | none | low | medium | high |
| --- | ---: | ---: | ---: | ---: |
| none | 8 | 7 | 2 | 0 |
| low | 3 | 10 | 2 | 0 |
| medium | 0 | 2 | 1 | 0 |
| high | 0 | 0 | 0 | 0 |

## Filings analyst (all split, 0 items)

Pending: no labels in this split yet.

## Critic model choice (dev set, 30 items)

| Model | Severity macro-F1 | Severity accuracy | Tokens | Failed calls |
| --- | ---: | ---: | ---: | ---: |
| openai/gpt-oss-120b | 0.359 | 50.0% | 21,516 | 0 |
| qwen/qwen3.8-27b | 0.413 | 60.0% | 17,772 | 0 |

Decision: **qwen/qwen3.8-27b** (highest macro-F1, ties go to fewer tokens).

## Alerts: event study

Pending: 5 of 10 trading days of post-close runs so far.

| Alerts | n | Followed by an unusual move (\|z\| ≥ 2, 2 sessions) |
| --- | ---: | ---: |
| all | 20 | 15.0% |
| high | 2 | 0.0% |
| medium | 18 | 16.7% |
| with_text | 20 | 15.0% |

Big moves (\|z\| ≥ 3) on analysed sessions: 1; without an alert: 0 (miss rate 0.0%).

## Operations (last 30 days)

- Runs: 17 (6 done, 1 expired, 2 failed, 8 missed_late)
- Success rate: 41.2% of all runs; 77.8% of runs GitHub started inside their window (`missed_late` = the scheduler started it too late); median run time: 182 s
- Tokens per run: 29130; LLM calls per run: 24.5
- Approvals expired: 1

## Volatility forecasts (window ending 2026-12-18, 15 tickers)

| Model | Mean QLIKE | Mean VaR95 breach | Kupiec rejections | Best on | Champion on |
| --- | ---: | ---: | ---: | ---: | ---: |
| ewma | 0.420 | 4.9% | 0 | 8 | 2 |
| garch11 | 0.450 | 3.4% | 8 | 3 | 1 |
| gjr | 0.448 | 3.4% | 6 | 1 | 5 |
| hist22 | 0.460 | 5.5% | 0 | 0 | 1 |
| lgbm_har | 0.460 | 7.8% | 8 | 3 | 6 |

## Appendix: per-ticker volatility backtest (6 Dec 2026)

Rolling one-step-ahead backtest over the last 500 sessions per ticker (15 tickers, 85 s). Variances of daily log returns in % squared. Lower QLIKE is better; the best model per ticker is in **bold**; † marks the champion (lowest QLIKE over the trailing 60 sessions).

### QLIKE against Parkinson variance (headline)

| Ticker | 22-day historical vol | EWMA | GARCH(1,1) | GJR-GARCH | LightGBM-HAR |
| --- | ---: | ---: | ---: | ---: | ---: |
| ADANIENT | 0.675 | **0.568** † | 0.835 | 0.827 | 0.655 |
| BHARTIARTL | 0.490 | **0.415** | 0.417 | 0.418 | 0.417 † |
| ETERNAL | 0.476 | **0.417** | 0.469 | 0.439 † | 0.513 |
| HDFCBANK | 0.422 | 0.400 † | 0.392 | 0.393 | **0.389** |
| ICICIBANK | 0.345 | **0.330** | 0.371 | 0.380 † | 0.350 |
| INFY | 0.431 | 0.413 | **0.404** † | 0.406 | 0.536 |
| ITC | 0.691 | 0.627 | **0.517** | 0.519 † | 0.641 |
| LT | 0.428 | 0.406 † | 0.446 | 0.441 | **0.335** |
| MARUTI | 0.464 † | 0.433 | 0.435 | **0.428** | 0.505 |
| NTPC | 0.322 | **0.299** | 0.322 | 0.329 | 0.331 † |
| RELIANCE | 0.425 | **0.406** | 0.458 | 0.440 | 0.434 † |
| SBIN | 0.403 | 0.366 † | 0.432 | 0.433 | **0.361** |
| SUNPHARMA | 0.465 | 0.411 | **0.378** | 0.381 | 0.445 † |
| TCS | 0.438 | **0.398** | 0.405 | 0.413 † | 0.474 |
| TMPV | 0.471 | **0.449** | 0.490 | 0.511 | 0.533 † |

### Summary across tickers

| Model | Mean QLIKE (Parkinson) | Mean QLIKE (r²) | Mean RMSE vol | Mean VaR95 breach | Kupiec rejects (p<0.05) | Beats EWMA (DM p<0.05) | Best QLIKE | Champion |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22-day historical vol | 0.463 | 1.722 | 0.734 | 5.5% | 0/15 | 0/15 | 0 | 1 |
| EWMA | 0.423 | 1.657 | 0.700 | 4.9% | 0/15 | – | 8 | 4 |
| GARCH(1,1) | 0.451 | 1.626 | 0.773 | 3.4% | 9/15 | 1/15 | 3 | 1 |
| GJR-GARCH | 0.451 | 1.624 | 0.772 | 3.3% | 6/15 | 0/15 | 1 | 4 |
| LightGBM-HAR | 0.461 | 1.837 | 0.615 | 7.9% | 10/15 | 1/15 | 3 | 5 |

VaR95 breaches should be near 5%; Kupiec's test rejects a model whose breach rate is inconsistent with 5%. Diebold–Mariano compares daily QLIKE losses with EWMA on the same days.

---
Educational project. Not investment advice.
