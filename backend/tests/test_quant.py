"""F16: adjusted close + ex-date flag; deterministic quant signal."""

import math
from datetime import date

from app.agents.quant import Bar, compute_metrics, run_quant
from app.calendar import trading_days

DAYS = trading_days(date(2026, 8, 1), date(2026, 12, 3))
SESSION = DAYS[-1]


def series(last_raw_factor=1.0, last_adj_ret=0.0):
    """Alternating +-1% history, then a final day; raw close may differ from adjusted."""
    bars, adj = [], 100.0
    for i, d in enumerate(DAYS):
        r = last_adj_ret if d == SESSION else (0.01 if i % 2 else -0.01)
        adj *= math.exp(r)
        raw = adj * (2.0 if d != SESSION and last_raw_factor != 1.0 else 1.0)
        bars.append(Bar(d, raw, adj, 1000))
    return bars


def test_bonus_drop_in_raw_close_is_not_a_crash():
    # 1:1 bonus: raw close halves on the ex-date, adjusted close is flat.
    bars = series(last_raw_factor=0.5, last_adj_ret=0.0)
    m = compute_metrics("ZEN", bars, SESSION, ex_dates=set())
    assert abs(m.log_return) < 1e-9 and m.shock == 0
    assert run_quant("ZEN", m).impact == "none"


def test_ex_date_moves_are_never_alerted():
    bars = series(last_adj_ret=-0.10)
    m = compute_metrics("ZEN", bars, SESSION, ex_dates={SESSION})
    assert m.is_ex_date and m.shock > 3.5
    f = run_quant("ZEN", m)
    assert f.impact == "none" and "ex-date" in f.summary


def test_shock_thresholds_and_template():
    # history sigma is 1% -> 3% move = 3 sigma (medium), 5% = 5 sigma (high)
    m = compute_metrics("ACME", series(last_adj_ret=0.03), SESSION, set())
    f = run_quant("ACME", m)
    assert f.impact == "medium" and f.signal == "positive" and f.method == "code"
    assert f.summary.startswith("ACME rose 3.0%, 3.0×")
    m = compute_metrics("ACME", series(last_adj_ret=-0.05), SESSION, set())
    assert run_quant("ACME", m).impact == "high"
    assert f.evidence_ids == [f"bar:ACME:{SESSION.isoformat()}"]


def test_missing_session_bar_returns_none():
    assert compute_metrics("ACME", series()[:-1], SESSION, set()) is None


def test_no_future_bars_used():
    bars = series(last_adj_ret=0.0)
    m1 = compute_metrics("ACME", bars, DAYS[-2], set())
    future = bars + [Bar(date(2026, 12, 4), 1e6, 1e6, 1)]
    assert compute_metrics("ACME", future, DAYS[-2], set()) == m1
