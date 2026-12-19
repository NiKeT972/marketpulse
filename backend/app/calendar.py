"""NSE trading calendar and the session each run analyses (faults F1, F2).

A pre-market run analyses the previous trading day's close; a post-close run analyses today's
session. On weekends and NSE holidays neither run analyses anything: it exits `skipped_holiday`.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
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


def latest_trading_day(d: date) -> date:
    """`d` if NSE trades on it, else the last trading day before it."""
    return d if is_trading_day(d) else previous_trading_day(d)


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


# --- schedule (DESIGN §6) --------------------------------------------------------------------

# A scheduled run may only start inside its window (IST). Before it: `too_early` (nothing
# recorded; GitHub sometimes starts crons hours off, and a post-close run before the close
# would load a half-day bar). After it: `missed_late` (recorded, nothing sent).
RUN_EARLIEST: dict[str, time] = {"pre_market": time(6, 30), "post_close": time(16, 0)}
RUN_DEADLINE: dict[str, time] = {"pre_market": time(8, 45), "post_close": time(18, 30)}
# Pending approvals expire at these IST times on the run's own date.
APPROVAL_CLOSE: dict[str, time] = {"pre_market": time(9, 10), "post_close": time(20, 0)}


def run_deadline(run_type: RunType, today_ist: date) -> datetime:
    """The latest IST time a scheduled `run_type` run may start on `today_ist`."""
    return datetime.combine(today_ist, RUN_DEADLINE[run_type], tzinfo=IST)


def approval_close(run_type: str, run_day_ist: date) -> datetime:
    """When the pending approvals of a run started on `run_day_ist` expire."""
    return datetime.combine(run_day_ist, APPROVAL_CLOSE[run_type], tzinfo=IST)


def run_earliest(run_type: RunType, today_ist: date) -> datetime:
    """The earliest IST time a scheduled `run_type` run may start on `today_ist`."""
    return datetime.combine(today_ist, RUN_EARLIEST[run_type], tzinfo=IST)


def schedule_check(run_type: RunType, now_utc: datetime, *, scheduled: bool,
                   today_ist: date | None = None) -> tuple[str, str]:
    """What a run started now should do:
    ('run' | 'skipped_holiday' | 'too_early' | 'missed_late', reason).

    Manual runs skip the validity window (DESIGN §6 rule 6); `today_ist` overrides the date.
    """
    today = today_ist or ist_date(now_utc)
    if session_date_for(run_type, today) is None:
        return "skipped_holiday", f"{today.isoformat()} is not an NSE trading day ({holiday_name(today)})"
    if scheduled and today_ist is None and now_utc < run_earliest(run_type, today):
        at = now_utc.astimezone(IST).strftime("%H:%M")
        return "too_early", (f"started {at} IST, before the {RUN_EARLIEST[run_type]:%H:%M} IST "
                             f"start of the {run_type} window; nothing loaded or analysed")
    if scheduled and today_ist is None and now_utc > run_deadline(run_type, today):
        late = now_utc.astimezone(IST).strftime("%H:%M")
        return "missed_late", (f"started {late} IST, after the {RUN_DEADLINE[run_type]:%H:%M} IST "
                               f"deadline for {run_type}")
    return "run", f"{run_type} for session {session_date_for(run_type, today)}"
