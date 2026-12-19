"""The ETL pipeline end to end on recorded Yahoo/NSE data (no network)."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.db.models import DqResult, EtlRun, FeatureDaily, PriceBar, Quarantine
from app.db.session import session_scope
from app.etl.extract.bhavcopy import parse_csv
from app.etl.extract.nse_rss import FilingsParse
from app.etl.pipeline import run_etl
from tests.test_etl_parsers import fixture_text, yf_bars

pytestmark = pytest.mark.db

YF_SYMBOLS = {"TMPV.NS": "TMPV", "ADANIENT.NS": "ADANIENT", "HDFCBANK.NS": "HDFCBANK",
              "^INDIAVIX": "INDIAVIX"}


class Replay:
    """An extractor that serves recorded files instead of calling Yahoo and NSE."""

    name = "replay"

    def __init__(self, yf_file: str, bhav: dict[date, str] | None = None) -> None:
        self.bars = yf_bars(yf_file, YF_SYMBOLS)
        self.bhav = bhav or {}
        self.price_calls = 0

    def prices(self, symbols, start, end):
        self.price_calls += 1
        wanted = set(symbols.values())
        return [b for b in self.bars if b["ticker"] in wanted and start <= b["day"] <= end], []

    def news(self, item):
        return [], 0, []

    def filings(self, watch):
        return FilingsParse(), []

    def bhavcopy(self, day):
        return (parse_csv(fixture_text(self.bhav[day])) if day in self.bhav else None), []


def dq(etl_run_id: str, check: str, ticker: str) -> DqResult:
    with session_scope() as s:
        r = s.get(DqResult, (etl_run_id, check, ticker))
        s.expunge(r)
        return r


def count(model) -> int:
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_tmpv_demerger_is_an_ex_date_not_a_crash(db):  # DQ-7 with the known corporate action
    out = run_etl("backfill", date(2025, 10, 31), mode="live", extractor=Replay("yf_tmpv_demerger.csv"),
                  since=date(2025, 9, 1))
    r = dq(out.etl_run_id, "DQ-7", "TMPV")
    assert r.passed and r.detail["ex_dates"] == ["2025-10-14"]
    assert r.detail["returns"]["2025-10-14"] == pytest.approx(-0.5134, abs=1e-3)
    with session_scope() as s:
        f = s.get(FeatureDaily, ("TMPV", date(2025, 10, 14)))
        assert f.is_ex_date and f.log_ret is None  # the demerger is not a return
        assert s.get(FeatureDaily, ("TMPV", date(2025, 10, 15))).log_ret is not None
        assert s.get(FeatureDaily, ("ADANIENT", date(2025, 10, 14))).india_vix > 0
        assert s.get(PriceBar, ("TMPV", date(2025, 10, 14))) is not None  # kept, not quarantined
    assert "TMPV" not in out.blocked and "ADANIENT" not in out.blocked
    from app.db import repo
    with session_scope() as s:  # the seeded demerger record is reference data, not news
        assert repo.ex_dates(s, "TMPV", date(2025, 10, 31)) == {date(2025, 10, 14)}
        assert repo.new_filings(s, "TMPV", None) == []
    # tickers absent from the recording fail DQ-1 and are listed, but never fail the run
    assert "HDFCBANK" in out.blocked and out.status == "partial"
    assert out.counts["tickers"] == 15


def test_adanient_crash_confirmed_by_bhavcopy_others_quarantined(db):
    x = Replay("yf_adanient_2023.csv", {date(2023, 2, 1): "cm01FEB2023bhav.csv"})
    out = run_etl("backfill", date(2023, 2, 14), mode="live", extractor=x, since=date(2023, 1, 10))
    r = dq(out.etl_run_id, "DQ-7", "ADANIENT")
    assert r.detail["confirmed_moves"] == ["2023-02-01"]
    assert r.detail["unexplained"] == ["2023-01-27", "2023-02-02", "2023-02-08"]
    assert not r.passed and "ADANIENT" in out.blocked
    with session_scope() as s:
        assert s.get(PriceBar, ("ADANIENT", date(2023, 2, 1))) is not None
        assert s.get(PriceBar, ("ADANIENT", date(2023, 1, 27))) is None
        keys = set(s.scalars(select(Quarantine.natural_key).where(Quarantine.check_id == "DQ-7")))
    assert keys == {"ADANIENT:2023-01-27", "ADANIENT:2023-02-02", "ADANIENT:2023-02-08"}
    assert dq(out.etl_run_id, "DQ-7", "HDFCBANK").passed


def test_rerunning_a_day_changes_nothing(db):  # rule 7
    def go():
        return run_etl("backfill", date(2025, 10, 31), mode="live",
                       extractor=Replay("yf_tmpv_demerger.csv"), since=date(2025, 9, 1))

    first = go()
    tables = (PriceBar, FeatureDaily, Quarantine)
    before = [count(t) for t in tables]
    again = go()
    assert [count(t) for t in tables] == before
    assert again.counts["prices"]["inserted"] == again.counts["prices"]["updated"] == 0
    assert again.counts["features"]["inserted"] == again.counts["features"]["updated"] == 0
    assert first.counts["prices"]["inserted"] == before[0]


def test_holiday_etl_is_skipped(db):
    out = run_etl("post_close", date(2026, 12, 25), mode="live", extractor=Replay("yf_tmpv_demerger.csv"))
    assert out.status == "skipped_holiday" and count(PriceBar) == 0


def test_source_failure_is_recorded_not_raised(db):
    class Down(Replay):
        def prices(self, symbols, start, end):
            raise ConnectionError("yahoo down")

    out = run_etl("post_close", date(2026, 12, 3), mode="live", extractor=Down("yf_tmpv_demerger.csv"),
                  now=datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc))
    assert out.status == "failed" and len(out.blocked) == 15
    with session_scope() as s:
        run = s.get(EtlRun, out.etl_run_id)
        assert run.status == "failed" and "yahoo down" in run.error
        assert run.counts["dq"]["DQ-1"]["failed"] == 15


def test_agents_read_only_from_the_database():
    """load_data builds bundles from Postgres; no agent module imports a fetcher."""
    import ast
    from pathlib import Path

    for path in (Path(__file__).parents[1] / "app" / "agents").glob("*.py"):
        tree = ast.parse(path.read_text())
        mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        bad = {m for m in mods if m.startswith(("app.etl.extract", "yfinance", "httpx",
                                                "feedparser", "requests"))}
        assert not bad, f"{path.name} imports {bad}"


def test_float_jitter_is_not_an_update_but_a_restatement_is(db):
    from app.db import repo
    from app.etl import load
    from app.watchlist import live_watchlist_rows

    with session_scope() as s:
        repo.insert_watchlist_missing(s, live_watchlist_rows())
    row = {"ticker": "INFY", "day": date(2024, 1, 2), "open": 1.0, "high": 2.0, "low": 0.5,
           "close": 1.5, "adj_close": 529.5941772460938, "volume": 10, "source": "yfinance"}
    with session_scope() as s:
        assert load.upsert_bars(s, [row]) == (1, 0)
    with session_scope() as s:  # Yahoo's float32 noise from a second download
        assert load.upsert_bars(s, [{**row, "adj_close": 529.5941162109375}]) == (0, 0)
    with session_scope() as s:  # a dividend restates history
        assert load.upsert_bars(s, [{**row, "adj_close": 521.0}]) == (0, 1)


def test_newly_monitored_stock_gets_its_full_history(db):
    """A stock switched on in Settings has few stored bars, so post-close fetches it from 2019."""
    from app.etl.pipeline import HISTORY_START, MIN_HISTORY_BARS, short_history

    class Recording(Replay):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.calls: list[tuple[date, set[str]]] = []

        def prices(self, symbols, start, end):
            self.calls.append((start, set(symbols.values())))
            return super().prices(symbols, start, end)

    x = Recording("yf_tmpv_demerger.csv")
    out = run_etl("post_close", date(2025, 10, 31), mode="live", extractor=x)
    assert "TMPV" in out.counts["history_filled"]  # an empty database: every stock is new
    longer = [syms for start, syms in x.calls if start == HISTORY_START]
    assert longer and "TMPV" in longer[0] and "INDIAVIX" not in longer[0]  # indexes keep the short window
    with session_scope() as s:
        assert short_history(s, ["TMPV"]) == {"TMPV"}  # 43 bars in the fixture, below the bar
        s.add_all(PriceBar(ticker="HDFCBANK", day=date(2020, 1, 1) + timedelta(days=i), open=1, high=1,
                           low=1, close=1, volume=1, adj_close=1, source="test",
                           ingested_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
                  for i in range(MIN_HISTORY_BARS))
        s.flush()
        assert short_history(s, ["HDFCBANK", "TMPV"]) == {"TMPV"}  # enough history: not refetched
        assert short_history(s, []) == set()
