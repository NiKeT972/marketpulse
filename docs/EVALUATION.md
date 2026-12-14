# Volatility forecast evaluation (2026-12-06)

Rolling one-step-ahead backtest over the last 500 sessions per ticker (15 tickers, 85 s). Variances of daily log returns in % squared. Lower QLIKE is better; the best model per ticker is in **bold**; † marks the champion (lowest QLIKE over the trailing 60 sessions).

## QLIKE against Parkinson variance (headline)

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

## Summary across tickers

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
