"""Daily features for forecasting (DESIGN §4A stage 4, §4B).

Units: log returns in percent; squared returns, Parkinson variance and realised variances in
percent squared. rv_5 and rv_22 are average daily realised variance (mean squared return) over the
last 5 and 22 sessions, the HAR-style inputs Phase 3 uses.

On a price-adjusting ex-date (split, bonus, demerger) the return is mechanical, not market
risk, so it is left empty and excluded from rv windows.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from typing import Any

PARKINSON_K = 1.0 / (4.0 * math.log(2.0))
MIN_CLEAN_SESSIONS = 500  # tickers with fewer clean returns are not forecast (DESIGN §4A)


def compute(
    bars: Sequence[dict[str, Any]], vix: dict[date, float], ex_dates: set[date], ticker: str
) -> list[dict[str, Any]]:
    """Feature rows for every bar after the first. `bars` sorted by day, with adj_close/high/low."""
    out: list[dict[str, Any]] = []
    sq_hist: list[float | None] = []
    for prev, cur in zip(bars, bars[1:], strict=False):
        d = cur["day"]
        ex = d in ex_dates
        lr = None
        if not ex and prev["adj_close"] and cur["adj_close"] and prev["adj_close"] > 0:
            lr = 100.0 * math.log(cur["adj_close"] / prev["adj_close"])
        sq = lr * lr if lr is not None else None
        sq_hist.append(sq)
        pk = None
        if cur.get("high") and cur.get("low") and cur["low"] > 0 and cur["high"] >= cur["low"]:
            pk = PARKINSON_K * (100.0 * math.log(cur["high"] / cur["low"])) ** 2
        out.append({
            "ticker": ticker, "day": d, "log_ret": lr, "sq_ret": sq, "parkinson_var": pk,
            "rv_5": _mean_recent(sq_hist, 5), "rv_22": _mean_recent(sq_hist, 22),
            "india_vix": vix.get(d), "is_ex_date": ex,
        })
    return out


def _mean_recent(values: list[float | None], k: int) -> float | None:
    """Mean of the non-empty values among the last k, if at least 80% of them are present."""
    window = [v for v in values[-k:] if v is not None]
    if len(values) < k or len(window) < math.ceil(0.8 * k):
        return None
    return sum(window) / len(window)
