"""F1 (run_type + session_date) and F2 (NSE holiday calendar)."""

from datetime import date, datetime, timezone

import pytest

from app.calendar import (
    holiday_name,
    ist_date,
    is_trading_day,
    previous_trading_day,
    session_date_for,
)


def test_pre_market_analyses_previous_session_not_today():  # F1
    # Thursday 3 Dec 2026: pre-market looks at Wednesday's close; no bar exists yet for today.
    assert session_date_for("pre_market", date(2026, 12, 3)) == date(2026, 12, 2)
    assert session_date_for("post_close", date(2026, 12, 3)) == date(2026, 12, 3)


def test_monday_pre_market_skips_back_over_weekend():  # F1
    assert session_date_for("pre_market", date(2026, 12, 7)) == date(2026, 12, 4)


def test_pre_market_after_holiday_skips_the_holiday():  # F1 + F2
    # 25 Dec 2026 (Fri) is Christmas; Monday 28 Dec pre-market analyses Thursday 24 Dec.
    assert session_date_for("pre_market", date(2026, 12, 28)) == date(2026, 12, 24)


@pytest.mark.parametrize("d", [date(2026, 12, 25), date(2026, 11, 24), date(2026, 1, 26)])
def test_nse_holidays_are_not_trading_days(d):  # F2
    assert not is_trading_day(d)
    assert session_date_for("post_close", d) is None
    assert session_date_for("pre_market", d) is None
    assert holiday_name(d) not in (None, "weekend")


def test_weekends_are_skipped():  # F2
    assert session_date_for("post_close", date(2026, 12, 5)) is None
    assert holiday_name(date(2026, 12, 6)) == "weekend"


def test_previous_trading_day_and_ist_date():
    assert previous_trading_day(date(2026, 12, 26)) == date(2026, 12, 24)
    # 20:00 UTC on 2 Dec is 01:30 IST on 3 Dec.
    assert ist_date(datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)) == date(2026, 12, 3)
    with pytest.raises(ValueError):
        ist_date(datetime(2026, 12, 2, 20, 0))


def test_unknown_run_type_rejected():
    with pytest.raises(ValueError):
        session_date_for("midday", date(2026, 12, 3))  # type: ignore[arg-type]


# --- schedule (Phase 5) ---


def test_schedule_check_deadlines_holidays_and_manual_runs():
    from datetime import datetime, timezone

    from app.calendar import approval_close, schedule_check

    utc = timezone.utc
    # 11 Dec 2026 is a Friday. post_close deadline 18:30 IST = 13:00 UTC.
    assert schedule_check("post_close", datetime(2026, 12, 11, 11, 17, tzinfo=utc),
                          scheduled=True)[0] == "run"
    late = schedule_check("post_close", datetime(2026, 12, 11, 13, 1, tzinfo=utc), scheduled=True)
    assert late[0] == "missed_late" and "18:30" in late[1]
    # Manual runs and explicit dates skip the validity window.
    assert schedule_check("post_close", datetime(2026, 12, 11, 13, 1, tzinfo=utc),
                          scheduled=False)[0] == "run"
    # pre_market deadline 08:45 IST = 03:15 UTC.
    assert schedule_check("pre_market", datetime(2026, 12, 11, 3, 16, tzinfo=utc),
                          scheduled=True)[0] == "missed_late"
    # Holidays win over lateness.
    assert schedule_check("post_close", datetime(2026, 10, 2, 14, 0, tzinfo=utc),
                          scheduled=True)[0] == "skipped_holiday"
    assert approval_close("pre_market", date(2026, 12, 11)).astimezone(utc).hour == 3  # 09:10 IST


def test_scheduled_runs_outside_the_window_are_too_early():
    """The starts GitHub actually gave us on 15-17 Dec 2026 (IST in comments)."""
    from datetime import datetime, timezone

    from app.calendar import schedule_check

    utc = timezone.utc
    cases = [
        ("post_close", datetime(2026, 12, 15, 8, 43, tzinfo=utc)),   # 14:13, market still open
        ("post_close", datetime(2026, 12, 16, 5, 3, tzinfo=utc)),    # 10:33, half-day session
        ("post_close", datetime(2026, 12, 16, 20, 19, tzinfo=utc)),  # 01:49 on 17 Dec
        ("pre_market", datetime(2026, 12, 15, 21, 34, tzinfo=utc)),  # 03:04 on 16 Dec
    ]
    for run_type, at in cases:
        action, why = schedule_check(run_type, at, scheduled=True)
        assert action == "too_early", (run_type, at, action)
        assert "nothing loaded" in why
    # Inside the windows: post_close 16:00-18:30, pre_market 06:30-08:45 IST.
    assert schedule_check("post_close", datetime(2026, 12, 16, 10, 30, tzinfo=utc),
                          scheduled=True)[0] == "run"  # 16:00
    assert schedule_check("pre_market", datetime(2026, 12, 16, 1, 0, tzinfo=utc),
                          scheduled=True)[0] == "run"  # 06:30
    # Manual runs (workflow_dispatch, CLI) are never held back by the window.
    assert schedule_check("post_close", datetime(2026, 12, 16, 5, 3, tzinfo=utc),
                          scheduled=False)[0] == "run"


def test_latest_trading_day_steps_back_over_weekends_and_holidays():
    from app.calendar import latest_trading_day

    assert latest_trading_day(date(2026, 12, 18)) == date(2026, 12, 18)  # Friday
    assert latest_trading_day(date(2026, 12, 19)) == date(2026, 12, 18)  # Saturday
    assert latest_trading_day(date(2026, 12, 20)) == date(2026, 12, 18)  # Sunday
    assert latest_trading_day(date(2026, 12, 25)) == date(2026, 12, 24)  # Christmas, an NSE holiday
