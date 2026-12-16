"""Stock-view band: the computed EWMA band never uses the day's own return (rule 9)."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.api.views import _champion_on, _ewma_var_before


def bars(closes):
    d0 = date(2026, 1, 1)
    return [SimpleNamespace(day=d0 + timedelta(days=i), close=c) for i, c in enumerate(closes)]


def test_ewma_band_for_a_day_ignores_that_days_price():
    closes = [100 + (i % 5) for i in range(40)]
    base, _ = _ewma_var_before(bars(closes))
    shocked, _ = _ewma_var_before(bars(closes[:-1] + [closes[-1] * 1.5]))
    last = bars(closes)[-1].day
    assert base[last] == shocked[last]  # the shock on the last day does not move its own band


def test_ewma_next_session_does_use_the_last_return():
    closes = [100 + (i % 5) for i in range(40)]
    _, nxt = _ewma_var_before(bars(closes))
    _, nxt_shock = _ewma_var_before(bars(closes[:-1] + [closes[-1] * 1.5]))
    assert nxt_shock > nxt


def test_too_little_history_gives_no_band():
    assert _ewma_var_before(bars([100, 101, 102])) == ({}, None)


def test_champion_uses_picks_strictly_before_the_day():
    hist = [(date(2026, 1, 5), "gjr"), (date(2026, 1, 10), "garch11")]
    assert _champion_on(hist, date(2026, 1, 5)) == "ewma"
    assert _champion_on(hist, date(2026, 1, 6)) == "gjr"
    assert _champion_on(hist, date(2026, 1, 10)) == "gjr"
    assert _champion_on(hist, date(2026, 1, 11)) == "garch11"


@pytest.mark.db
def test_export_demo_writes_only_fictional_companies(db, tmp_path):
    import json

    from app.demo.export import export
    ids = export(tmp_path)
    assert len(ids) == 3
    idx = json.loads((tmp_path / "index.json").read_text())
    assert idx["tickers"] == ["ACMEINFRA", "BHARATFIN", "VAYUMOTORS", "ZENFOODS"]
    assert sorted(p.stem for p in (tmp_path / "stocks").iterdir()) == idx["tickers"]
    runs = json.loads((tmp_path / "runs.json").read_text())
    assert {r["status"] for r in runs} >= {"paused", "done"}
    for rid in ids:
        detail = json.loads((tmp_path / "runs" / f"{rid}.json").read_text())
        assert detail["mode"] == "demo"
    st = json.loads((tmp_path / "stocks" / "BHARATFIN.json").read_text())
    assert st["band"] and st["next_band"]
