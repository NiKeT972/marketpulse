"""Forecast storage, the daily step and the quant analyst's use of the champion (DESIGN §4B)."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select

from app.agents.quant import Bar, compute_metrics, run_quant
from app.db import repo
from app.db.models import BacktestResult, FeatureDaily, VolForecast
from app.db.session import session_scope
from app.forecast import service
from app.forecast.models import next_trading_day
from tests.test_forecast import synthetic

pytestmark = pytest.mark.db
T = "INFY"


def load(df):
    from app.watchlist import live_watchlist_rows
    with session_scope() as s:
        repo.insert_watchlist_missing(s, live_watchlist_rows())
        for d, r in df.iterrows():
            s.add(FeatureDaily(ticker=T, day=d, log_ret=None if r.r != r.r else r.r,
                               sq_ret=None, parkinson_var=r.pk, india_vix=r.vix, is_ex_date=False))


def test_backtest_daily_step_and_champion_view(db):
    df = synthetic(620)
    last = df.index[-1]
    load(df.iloc[:-1])
    with session_scope() as s:
        champ, scores = service.run_backtest(s, T, oos=60)
    assert set(scores) == {"hist22", "ewma", "garch11", "gjr", "lgbm_har"}
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(VolForecast)) == 60 * 5 * 2
        assert s.scalar(select(BacktestResult.model).where(BacktestResult.is_champion)) == champ

    # the next session arrives: its forecast is missing (no run yesterday), so the step makes it
    # from data before the session, then forecasts the following day from data through it
    load(df.iloc[-1:])
    with session_scope() as s:
        out = service.daily_step(s, T, last)
    assert out["written"] == 2 * 5 * 2
    with session_scope() as s:
        today = s.scalars(select(VolForecast).where(VolForecast.day == last)).all()
        assert today and all(f.fitted_through == df.index[-2] for f in today)
        nxt = s.scalars(select(VolForecast).where(VolForecast.fitted_through == last)).all()
        assert {f.day for f in nxt} == {next_trading_day(last)}
        view = service.champion_view(s, T, last)
    assert view.model == champ and view.sigma_pct > 0
    assert view.regime_high is None  # under 120 five-day forecasts of history so far

    import math
    up = 100.0 * math.exp(4 * view.sigma_pct / 100)  # a move of exactly 4 forecast sigmas
    bars = [Bar(d, 100.0, 100.0, 1000) for d in df.index[-3:-1]] + [Bar(last, up, up, 1000)]
    m = compute_metrics(T, bars, last, set(), view)
    f = run_quant(T, m)
    assert m.shock == pytest.approx(4.0, rel=1e-6) and f.impact == "high"
    assert f.model == view.display and f"its {view.display} forecast of" in f.summary


def test_champion_is_picked_from_scores_before_the_session(db):
    load(synthetic(30))
    d = date(2023, 2, 10)
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        for end, model in ((date(2023, 2, 3), "gjr"), (d, "lgbm_har")):
            s.add(BacktestResult(ticker=T, model=model, window_end=end, n=60, is_champion=True,
                                 created_at=now))
    with session_scope() as s:
        assert service.champion_for(s, T, d) == "gjr"  # the pick dated d itself is not used
        assert service.champion_for(s, T, date(2023, 2, 13)) == "lgbm_har"
        assert service.champion_for(s, T, date(2023, 1, 1)) == "ewma"


def test_database_refuses_a_forecast_that_saw_its_own_day(db):
    load(synthetic(30))
    with pytest.raises(Exception, match="no_lookahead"):
        with session_scope() as s:
            s.add(VolForecast(ticker=T, day=date(2023, 2, 1), model="ewma", horizon=1,
                              sigma2_hat=1.0, fitted_through=date(2023, 2, 1),
                              created_at=datetime.now(timezone.utc)))
