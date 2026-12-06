"""Parsers on real recorded payloads (no network) and the feature maths."""

import math
from datetime import date
from pathlib import Path

import pytest

from app.etl import features
from app.etl.extract import bhavcopy, google_news, yfinance_src

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text()


def yf_bars(name: str, symbols: dict[str, str]) -> list[dict]:
    return yfinance_src.frame_to_bars(yfinance_src.read_recorded(fixture_text(name)), symbols)


def test_yfinance_frame_to_bars():
    bars = yf_bars("yf_tmpv_demerger.csv",
                   {"TMPV.NS": "TMPV", "ADANIENT.NS": "ADANIENT", "^INDIAVIX": "INDIAVIX"})
    by_t = {t: [b for b in bars if b["ticker"] == t] for t in ("TMPV", "ADANIENT", "INDIAVIX")}
    assert all(len(v) == 43 for v in by_t.values())
    b = by_t["TMPV"][0]
    assert set(b) >= {"ticker", "day", "open", "high", "low", "close", "adj_close", "volume", "source"}
    assert b["source"] == "yfinance" and isinstance(b["day"], date)
    assert all(x["volume"] == 0 for x in by_t["INDIAVIX"])  # indices carry no volume


def test_bhavcopy_parses_both_formats():
    new = bhavcopy.parse_csv(fixture_text("BhavCopy_NSE_CM_0_0_0_20261204_F_0000.csv"))
    assert set(new) == {"ADANIENT", "HDFCBANK", "TMPV"}  # the gold bond (series GB) is skipped
    assert new["ADANIENT"]["close"] == 2612.90 and new["ADANIENT"]["prev_close"] == 2601.00
    old = bhavcopy.parse_csv(fixture_text("cm01FEB2023bhav.csv"))
    assert old["ADANIENT"] == {"open": 2995.0, "high": 3010.75, "low": 1941.2, "close": 2135.35,
                               "volume": 13525314, "prev_close": 2973.9}


def test_bhavcopy_urls_switch_format_in_july_2024():
    assert "cm01FEB2023bhav.csv.zip" in bhavcopy.urls_for(date(2023, 2, 1))[0]
    assert "BhavCopy_NSE_CM_0_0_0_20261204_F_0000.csv.zip" in bhavcopy.urls_for(date(2026, 12, 4))[0]


def test_google_news_feed():
    rows, dropped = google_news.parse_feed(fixture_text("google_news_adanient.xml"), "ADANIENT",
                                           ["Adani Enterprises", "Adani Ent"])
    assert len(rows) + dropped == 3
    for r in rows:
        assert r["ticker"] == "ADANIENT" and r["published_at"].tzinfo is not None
        assert " - " not in r["title"][-25:] or not r["title"].endswith(r["source"])
        assert 1 <= r["tier"] <= 3
    url = google_news.feed_url(["Adani Enterprises", "Adani Ent"])
    assert "%22Adani+Enterprises%22" in url or "%22Adani%20Enterprises%22" in url


def test_features_math_and_ex_dates():
    bars = [{"day": date(2026, 11, d), "adj_close": c, "high": c * 1.02, "low": c * 0.99}
            for d, c in [(2, 100.0), (3, 101.0), (4, 50.0), (5, 51.0)]]
    rows = features.compute(bars, {date(2026, 11, 3): 13.5}, {date(2026, 11, 4)}, "X")
    assert [r["day"].day for r in rows] == [3, 4, 5]
    assert rows[0]["log_ret"] == pytest.approx(100 * math.log(1.01))
    assert rows[0]["sq_ret"] == pytest.approx(rows[0]["log_ret"] ** 2)
    k = 1 / (4 * math.log(2))
    assert rows[0]["parkinson_var"] == pytest.approx(k * (100 * math.log(1.02 / 0.99)) ** 2)
    assert rows[0]["india_vix"] == 13.5 and rows[1]["india_vix"] is None
    assert rows[1]["is_ex_date"] and rows[1]["log_ret"] is None  # no fake crash on an ex-date
    assert rows[0]["rv_5"] is None  # needs 5 returns


def test_rolling_variance_needs_80_percent_present():
    bars = [{"day": date(2026, 10, 1 + i), "adj_close": 100.0 + i, "high": 0, "low": 0}
            for i in range(7)]
    rows = features.compute(bars, {}, set(), "X")
    assert rows[4]["rv_5"] == pytest.approx(sum(r["sq_ret"] for r in rows[:5]) / 5)
    with_gap = features.compute(bars, {}, {bars[2]["day"], bars[3]["day"]}, "X")
    assert with_gap[4]["rv_5"] is None  # only 3 of 5 present
