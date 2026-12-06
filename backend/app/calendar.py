"""NSE trading calendar and the session each run analyses (faults F1, F2).

A pre-market run analyses the previous trading day's close; a post-close run analyses today's
session. On weekends and NSE holidays neither run analyses anything: it exits `skipped_holiday`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

import holidays

IST = ZoneInfo("Asia/Kolkata")
RunType = Literal["pre_market", "post_close"]
RUN_TYPES: tuple[RunType, ...] = ("pre_market", "post_close")


@lru_cache(maxsize=64)
def _nse_holidays(year: int) -> holidays.HolidayBase:
    return holidays.financial_holidays("XNSE", years=[year])


def is_trading_day(d: date) -> bool:
    """True if NSE trades on `d` (a weekday that is not an exchange holiday)."""
    return d.weekday() < 5 and d not in _nse_holidays(d.year)


# Special one-off sessions on otherwise closed days: Diwali muhurat trading and the
# Union Budget Saturday session. Bars on these days are real (checked against Yahoo history);
# they are allowed by DQ-5 but never required by DQ-6, and no run is scheduled on them.
SPECIAL_SESSIONS: frozenset[date] = frozenset({
    date(2019, 10, 27), date(2020, 11, 14), date(2021, 11, 4), date(2022, 10, 24),
    date(2023, 11, 12), date(2024, 11, 1), date(2025, 2, 1), date(2025, 10, 21),
})


def is_session_day(d: date) -> bool:
    """True if a price bar may legitimately exist for `d` (trading day or special session)."""
    return is_trading_day(d) or d in SPECIAL_SESSIONS


def holiday_name(d: date) -> str | None:
    """The NSE holiday name for `d`, 'weekend', or None on a trading day."""
    if d.weekday() >= 5:
        return "weekend"
    return _nse_holidays(d.year).get(d)


def previous_trading_day(d: date) -> date:
    """The last trading day strictly before `d`."""
    cur = d - timedelta(days=1)
    while not is_trading_day(cur):
        cur -= timedelta(days=1)
    return cur


def trading_days(start: date, end: date) -> list[date]:
    """All trading days in [start, end]."""
    out, cur = [], start
    while cur <= end:
        if is_trading_day(cur):
            out.append(cur)
        cur += timedelta(days=1)
    return out


def ist_date(now_utc: datetime) -> date:
    """The IST calendar date of an aware datetime."""
    if now_utc.tzinfo is None:
        raise ValueError("naive datetime; pass a timezone-aware value")
    return now_utc.astimezone(IST).date()


def session_date_for(run_type: RunType, today_ist: date) -> date | None:
    """The session a run analyses, or None when `today_ist` is not a trading day.

    pre_market -> previous trading day's close (no bar exists yet for today, F1).
    post_close -> today's session.
    """
    if run_type not in RUN_TYPES:
        raise ValueError(f"unknown run_type {run_type!r}")
    if not is_trading_day(today_ist):
        return None
    if run_type == "pre_market":
        return previous_trading_day(today_ist)
    return today_ist
