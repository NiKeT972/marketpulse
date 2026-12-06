"""Each of the 12 data-quality checks has a passing and a failing case (Phase 2 exit check)."""

from datetime import date, datetime, timedelta, timezone

from app.calendar import trading_days
from app.etl import checks
from app.etl.extract.bhavcopy import parse_csv
from tests.test_etl_parsers import fixture_text

D = date(2026, 12, 3)  # a Thursday
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def bar(day: date, close: float = 100.0, volume: int = 1000, **kw) -> dict:
    row = {"day": day, "open": close, "high": close + 1, "low": close - 1, "close": close,
           "adj_close": close, "volume": volume}
    return {**row, **kw}


def test_dq1_freshness():
    assert checks.dq1_freshness("X", [D], D).passed
    r = checks.dq1_freshness("X", [D - timedelta(days=1)], D)
    assert not r.passed and r.blocks


def test_dq2_uniqueness():
    assert checks.dq2_uniqueness("X", ["a", "b"]).passed
    r = checks.dq2_uniqueness("X", ["a", "b", "a"])
    assert not r.passed and r.bad_keys == ("a",)


def test_dq3_ohlc():
    assert checks.dq3_ohlc("X", [bar(D)]).passed
    r = checks.dq3_ohlc("X", [bar(D, high=50.0), bar(D, low=0.0)])
    assert not r.passed and r.blocks and r.bad_keys == (D.isoformat(), D.isoformat())


def test_dq4_volume_is_a_warning_and_skips_indices():
    assert checks.dq4_volume("X", [bar(D)]).passed
    r = checks.dq4_volume("X", [bar(D, volume=0)])
    assert not r.passed and r.level == "warn" and not r.blocks
    assert checks.dq4_volume("INDIAVIX", [bar(D, volume=0)], kind="index").passed


def test_dq5_calendar_allows_special_sessions():
    assert checks.dq5_calendar("X", [bar(D), bar(date(2024, 11, 1))]).passed  # muhurat trading
    r = checks.dq5_calendar("X", [bar(date(2026, 12, 25))])  # Christmas
    assert not r.passed and r.blocks


def test_dq6_gaps_warns_then_errors_after_refill():
    days = trading_days(D - timedelta(days=80), D)
    assert checks.missing_sessions(days, D) == []
    assert checks.dq6_gaps("X", [], refilled=False).passed
    missing = checks.missing_sessions([d for d in days if d != date(2026, 11, 20)], D)
    assert missing == [date(2026, 11, 20)]
    assert checks.dq6_gaps("X", missing, refilled=False).level == "warn"
    after = checks.dq6_gaps("X", missing, refilled=True)
    assert not after.passed and after.blocks
    # a stock listed recently is not "missing" sessions before its first bar
    assert checks.missing_sessions(days[-5:], D, first_day=days[-5]) == []


def test_dq7_jump_explained_by_action_or_exchange_else_quarantined():
    jumps = {date(2026, 11, 2): -0.69, date(2026, 11, 10): -0.25, date(2026, 11, 20): 0.2}
    actions = {date(2026, 11, 2): "bonus"}
    r = checks.dq7_jumps("X", jumps, actions, confirmed={date(2026, 11, 10)})
    assert r.detail["ex_dates"] == ["2026-11-02"]
    assert r.detail["confirmed_moves"] == ["2026-11-10"]
    assert not r.passed and r.bad_keys == ("2026-11-20",)
    ok = checks.dq7_jumps("X", {date(2026, 11, 2): -0.69}, actions, set())
    assert ok.passed


def test_dq7_bhavcopy_confirmation_uses_returns_not_levels():
    bhav = parse_csv(fixture_text("cm01FEB2023bhav.csv"))["ADANIENT"]  # 2973.90 -> 2135.35
    assert checks.confirmed_by_bhavcopy(-0.3312, bhav)
    assert not checks.confirmed_by_bhavcopy(-0.20, bhav)
    assert not checks.confirmed_by_bhavcopy(-0.33, None)


def test_dq8_cross_source():
    assert checks.dq8_cross_source("X", 100.0, 100.2).passed
    r = checks.dq8_cross_source("X", 100.0, 102.0)
    assert not r.passed and r.level == "warn" and not r.blocks
    assert checks.dq8_cross_source("X", 100.0, None).detail["skipped"]


def test_dq9_stale():
    days = trading_days(date(2026, 11, 2), date(2026, 11, 6))
    assert checks.dq9_stale("X", [bar(d, close=100 + i) for i, d in enumerate(days)]).passed
    r = checks.dq9_stale("X", [bar(d) for d in days])
    assert not r.passed and r.blocks and r.bad_keys[0] == days[2].isoformat()


def test_dq10_timestamps():
    start = NOW - timedelta(days=1)
    good = {"url": "u1", "published_at": NOW - timedelta(hours=1)}
    res, keep = checks.dq10_timestamps("X", [good], NOW, start)
    assert res.passed and keep == [good]
    items = [good, {"url": "naive", "published_at": datetime(2026, 12, 3, 10, 0)},
             {"url": "future", "published_at": NOW + timedelta(hours=3)},
             {"url": "old", "published_at": NOW - timedelta(days=5)}]
    res, keep = checks.dq10_timestamps("X", items, NOW, start)
    assert not res.passed and set(res.bad_keys) == {"naive", "future"}
    assert res.detail["older_than_window"] == 1 and keep == [good]
    assert not res.blocks  # bad items are quarantined; the ticker is still analysed


def test_dq11_filing_match():
    assert checks.dq11_filing_match(40, 3, []).passed
    r = checks.dq11_filing_match(40, 3, ["Tata Motors Passenger Vehicle Ltd"])
    assert not r.passed and r.level == "warn"


def test_dq12_news_volume():
    assert checks.dq12_news_volume("X", 6, [2] * 20).passed
    r = checks.dq12_news_volume("X", 30, [2] * 20)
    assert not r.passed and r.level == "warn"
    assert checks.dq12_news_volume("X", 30, [0] * 20).passed  # no history, no spike


def test_bhavcopy_lookup_uses_former_symbols():
    from app.etl.corporate_actions import bhav_row

    bhav = {"TATAMOTORS": {"close": 506.9, "prev_close": 420.85}}
    assert bhav_row(bhav, "TMPV") == bhav["TATAMOTORS"]  # old dates list the old symbol
    assert bhav_row(bhav, "INFY") is None and bhav_row(None, "TMPV") is None
    assert checks.confirmed_by_bhavcopy(0.186, bhav_row(bhav, "TMPV"))  # TMPV 2021-10-13
