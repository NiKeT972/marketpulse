"""The 12 data-quality checks of DESIGN §4A, as small pure functions.

Each returns a `CheckResult`. `bad_keys` names the rows to quarantine. Price rows are dicts with
day, open, high, low, close, adj_close and volume. Error-level failures mark the ticker
"not analysed" for the run (see `BLOCKING`), except DQ-10, which only quarantines the bad items.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Literal

from app.calendar import is_session_day, trading_days

Level = Literal["error", "warn"]

JUMP_LIMIT = 0.15  # |log return| that needs explaining (DQ-7)
CONFIRM_TOL = 0.01  # bhavcopy return must agree within 1 percentage point (DQ-7)
CROSS_TOL = 0.005  # yfinance vs bhavcopy close (DQ-8)
STALE_RUN = 3  # identical close and volume this many sessions running (DQ-9)
GAP_WINDOW = 30  # sessions checked for gaps (DQ-6)
NEWS_SPIKE = 5.0  # x the 20-day median (DQ-12)
FUTURE_SLACK = timedelta(minutes=5)

# Error-level checks that stop a ticker being analysed. DQ-10 quarantines items instead.
BLOCKING = {"DQ-1", "DQ-2", "DQ-3", "DQ-5", "DQ-6", "DQ-7", "DQ-9"}


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    ticker: str
    level: Level
    passed: bool
    detail: dict[str, Any] = field(default_factory=dict)
    bad_keys: tuple[str, ...] = ()

    @property
    def blocks(self) -> bool:
        return not self.passed and self.level == "error" and self.check_id in BLOCKING


def _d(d: date) -> str:
    return d.isoformat()


def dq1_freshness(ticker: str, days: Iterable[date], expected: date) -> CheckResult:
    """Every active ticker has a bar for the expected session."""
    ok = expected in set(days)
    return CheckResult("DQ-1", ticker, "error", ok, {"expected": _d(expected)})


def dq2_uniqueness(ticker: str, keys: Sequence[str], what: str = "price_bars") -> CheckResult:
    """One row per natural key in the batch (ticker+day for bars, URL hash for news)."""
    dups = sorted(k for k, n in Counter(keys).items() if n > 1)
    return CheckResult("DQ-2", ticker, "error", not dups, {"table": what, "duplicates": dups[:20]},
                       tuple(dups))


def dq3_ohlc(ticker: str, rows: Sequence[dict[str, Any]]) -> CheckResult:
    """0 < low <= open, close <= high."""
    bad = []
    for r in rows:
        o, h, lo, c = r.get("open"), r.get("high"), r.get("low"), r.get("close")
        if None in (o, h, lo, c) or not (0 < lo <= min(o, c) and max(o, c) <= h):
            bad.append(_d(r["day"]))
    return CheckResult("DQ-3", ticker, "error", not bad, {"bad_days": bad[:20]}, tuple(bad))


def dq4_volume(ticker: str, rows: Sequence[dict[str, Any]], kind: str = "equity") -> CheckResult:
    """Volume >= 0, and no zero volume on a trading day (indices have no volume)."""
    neg = [_d(r["day"]) for r in rows if (r.get("volume") or 0) < 0]
    zero = [] if kind != "equity" else [_d(r["day"]) for r in rows if r.get("volume") == 0]
    return CheckResult("DQ-4", ticker, "warn", not (neg or zero),
                       {"negative": neg[:20], "zero": zero[:20]})


def dq5_calendar(ticker: str, rows: Sequence[dict[str, Any]]) -> CheckResult:
    """Bars only on NSE sessions (trading days plus known special sessions)."""
    bad = [_d(r["day"]) for r in rows if not is_session_day(r["day"])]
    return CheckResult("DQ-5", ticker, "error", not bad, {"bad_days": bad[:20]}, tuple(bad))


def missing_sessions(have: Iterable[date], end: date, window: int = GAP_WINDOW,
                     first_day: date | None = None) -> list[date]:
    """Trading days among the last `window` sessions up to `end` that have no bar."""
    start = end - timedelta(days=window * 2 + 20)
    expected = trading_days(start, end)[-window:]
    if first_day is not None:  # a newly listed stock has no bars before its first day
        expected = [d for d in expected if d >= first_day]
    got = set(have)
    return [d for d in expected if d not in got]


def dq6_gaps(ticker: str, missing: Sequence[date], refilled: bool) -> CheckResult:
    """No missing sessions in the last 30: warn and refill once; still missing -> error."""
    return CheckResult("DQ-6", ticker, "error" if refilled else "warn", not missing,
                       {"missing": [_d(d) for d in missing][:30], "refilled": refilled})


def log_return(prev: float, cur: float) -> float:
    return math.log(cur / prev)


def find_jumps(rows: Sequence[dict[str, Any]], prev_close: float | None = None) -> dict[date, float]:
    """Days whose |log return| on `close` exceeds the jump limit. Rows must be sorted by day."""
    out: dict[date, float] = {}
    prev = prev_close
    for r in rows:
        c = r.get("close")
        if prev and c and prev > 0 and c > 0:
            lr = log_return(prev, c)
            if abs(lr) > JUMP_LIMIT:
                out[r["day"]] = lr
        prev = c or prev
    return out


def confirmed_by_bhavcopy(yf_ret: float, bhav: dict[str, Any] | None) -> bool:
    """True if NSE's own bhavcopy shows the same move (returns agree within 1 point)."""
    if not bhav or not bhav.get("prev_close"):
        return False
    return abs(log_return(bhav["prev_close"], bhav["close"]) - yf_ret) <= CONFIRM_TOL


def dq7_jumps(
    ticker: str,
    jumps: dict[date, float],
    actions: dict[date, str],
    confirmed: set[date],
) -> CheckResult:
    """|log return| > 15%: with a split/bonus/demerger -> ex-date flag; confirmed by the
    exchange's bhavcopy -> a real move, kept; otherwise quarantined (DESIGN §4A, see PROGRESS)."""
    ex_dates, real, bad = [], [], []
    for d, lr in sorted(jumps.items()):
        if any(abs((d - a).days) <= 3 for a in actions):
            ex_dates.append(d)
        elif d in confirmed:
            real.append(d)
        else:
            bad.append(d)
    detail = {"ex_dates": [_d(d) for d in ex_dates], "confirmed_moves": [_d(d) for d in real],
              "unexplained": [_d(d) for d in bad],
              "returns": {_d(d): round(lr, 4) for d, lr in jumps.items()}}
    return CheckResult("DQ-7", ticker, "error", not bad, detail, tuple(_d(d) for d in bad))


def dq8_cross_source(ticker: str, yf_close: float | None, bhav_close: float | None) -> CheckResult:
    """yfinance close vs bhavcopy close differ by more than 0.5%."""
    if yf_close is None or bhav_close is None:
        return CheckResult("DQ-8", ticker, "warn", True, {"skipped": "no bhavcopy or no bar"})
    diff = abs(yf_close / bhav_close - 1)
    return CheckResult("DQ-8", ticker, "warn", diff <= CROSS_TOL,
                       {"yfinance": yf_close, "bhavcopy": bhav_close, "diff_pct": round(diff * 100, 3)})


def dq9_stale(ticker: str, rows: Sequence[dict[str, Any]]) -> CheckResult:
    """The same close and volume three sessions running. Rows sorted by day."""
    bad, run = [], 1
    for a, b in zip(rows, rows[1:], strict=False):
        same = a.get("close") == b.get("close") and a.get("volume") == b.get("volume") \
            and (b.get("volume") or 0) > 0
        run = run + 1 if same else 1
        if run >= STALE_RUN:
            bad.append(_d(b["day"]))
    return CheckResult("DQ-9", ticker, "error", not bad, {"stale_days": bad[:20]}, tuple(bad))


def dq10_timestamps(
    ticker: str, items: Sequence[dict[str, Any]], now: datetime, window_start: datetime,
    key: str = "url",
) -> tuple[CheckResult, list[dict[str, Any]]]:
    """Timezone-aware, not in the future, inside the run window.

    Naive or future timestamps are quarantined. Items older than the window are not errors (feeds
    repeat old items); they are dropped and counted. Returns the result and the items to keep.
    """
    keep, bad, old = [], [], 0
    for it in items:
        ts = it.get("published_at")
        if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() is None:
            bad.append(str(it.get(key)))
        elif ts > now + FUTURE_SLACK:
            bad.append(str(it.get(key)))
        elif ts < window_start:
            old += 1
        else:
            keep.append(it)
    res = CheckResult("DQ-10", ticker, "error", not bad,
                      {"bad": len(bad), "older_than_window": old, "kept": len(keep)}, tuple(bad))
    return res, keep


def dq11_filing_match(total: int, matched: int, near_misses: Sequence[str]) -> CheckResult:
    """Share of NSE filings matched to a watchlist ticker; near misses logged for alias fixes."""
    rate = matched / total if total else None
    return CheckResult("DQ-11", "*", "warn", not near_misses,
                       {"total": total, "matched": matched,
                        "match_rate": round(rate, 4) if rate is not None else None,
                        "unmatched_near": list(near_misses)[:20]})


def dq12_news_volume(ticker: str, today: int, history: Sequence[int]) -> CheckResult:
    """Today's headline count > 5x the ticker's 20-day median (a big event or a bad feed)."""
    hist = list(history)[-20:]
    med = median(hist) if hist else 0
    spike = med > 0 and today > NEWS_SPIKE * med
    return CheckResult("DQ-12", ticker, "warn", not spike,
                       {"today": today, "median_20d": med})
