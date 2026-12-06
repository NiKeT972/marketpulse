"""Database side of forecasting: load features, write forecasts and scores, read the champion.

- `run_backtest` (CLI `forecast backtest`): full rolling backtest per ticker, scores, champion.
- `daily_step` (post-close ETL stage 5): tomorrow's forecasts from data through today, a forecast
  for today if a run missed it, and the weekly (Friday) re-score and champion re-pick.
- `champion_view` (quant analyst): today's champion sigma, made from data before today.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import BacktestResult, FeatureDaily, VolForecast
from app.forecast import backtest
from app.forecast.champion import FALLBACK, pick_champion
from app.forecast.models import DISPLAY, MODEL_NAMES, make, next_trading_day
from app.timeutil import utcnow

log = logging.getLogger(__name__)

REGIME_WINDOW = 250  # sessions of 5-day forecasts behind the 90th percentile
REGIME_PCT = 90
RESCORE_WEEKDAY = 4  # Friday


def load_frame(s: Session, ticker: str, through: date | None = None) -> pd.DataFrame:
    """Features as the model frame: index day; r (%), pk (%^2), vix."""
    q = select(FeatureDaily.day, FeatureDaily.log_ret, FeatureDaily.parkinson_var,
               FeatureDaily.india_vix).where(FeatureDaily.ticker == ticker)
    if through:
        q = q.where(FeatureDaily.day <= through)
    rows = s.execute(q.order_by(FeatureDaily.day)).all()
    df = pd.DataFrame(rows, columns=["day", "r", "pk", "vix"]).set_index("day")
    return df.astype(float)


def save_forecasts(s: Session, ticker: str, fc: pd.DataFrame) -> int:
    if fc.empty:
        return 0
    now = utcnow()
    rows = [{"ticker": ticker, **r, "created_at": now} for r in fc.to_dict("records")]
    for i in range(0, len(rows), 2000):
        stmt = insert(VolForecast).values(rows[i:i + 2000])
        s.execute(stmt.on_conflict_do_update(
            index_elements=[VolForecast.ticker, VolForecast.day, VolForecast.model,
                            VolForecast.horizon],
            set_={"sigma2_hat": stmt.excluded.sigma2_hat,
                  "fitted_through": stmt.excluded.fitted_through,
                  "created_at": stmt.excluded.created_at}))
    return len(rows)


def stored_forecasts(s: Session, ticker: str, through: date) -> pd.DataFrame:
    q = select(VolForecast.day, VolForecast.model, VolForecast.horizon, VolForecast.sigma2_hat,
               VolForecast.fitted_through).where(VolForecast.ticker == ticker,
                                                 VolForecast.day <= through)
    return pd.DataFrame(s.execute(q).all(),
                        columns=["day", "model", "horizon", "sigma2_hat", "fitted_through"])


def save_scores(s: Session, ticker: str, window_end: date, scores: dict[str, dict]) -> str:
    """Write one row per model for `window_end` and mark the champion. Returns the champion."""
    champ = pick_champion(scores)
    now = utcnow()
    s.execute(delete(BacktestResult).where(BacktestResult.ticker == ticker,
                                           BacktestResult.window_end == window_end))
    for m, sc in scores.items():
        clean = {k: (None if isinstance(v, float) and not np.isfinite(v) else v)
                 for k, v in sc.items()}
        s.add(BacktestResult(ticker=ticker, model=m, window_end=window_end, created_at=now,
                             is_champion=(m == champ), **clean))
    return champ


def run_backtest(s: Session, ticker: str, through: date | None = None,
                 oos: int = backtest.OOS_SESSIONS) -> tuple[str, dict[str, dict]]:
    """Full rolling backtest for one ticker: forecasts, scores and champion as of the last day."""
    df = load_frame(s, ticker, through)
    fc = backtest.walk_forward(df, oos=oos)
    save_forecasts(s, ticker, fc)
    end = df.index[-1]
    scores = backtest.score(fc, df, end, oos=oos)
    return save_scores(s, ticker, end, scores), scores


def _forecast_from(df: pd.DataFrame, target: date) -> list[dict]:
    """Fit every model on all of `df` and forecast `target` (horizons 1 and 5)."""
    out = []
    for name in MODEL_NAMES:
        try:
            f = make(name).fit(df).forecast(5)
        except Exception as exc:  # noqa: BLE001 - one model failing never stops the others
            log.warning("forecast %s for %s failed: %s", name, target, exc)
            continue
        out += [{"day": target, "model": name, "horizon": 1, "sigma2_hat": float(f[0]),
                 "fitted_through": df.index[-1]},
                {"day": target, "model": name, "horizon": 5, "sigma2_hat": float(np.mean(f)),
                 "fitted_through": df.index[-1]}]
    return out


def daily_step(s: Session, ticker: str, session_date: date) -> dict[str, object]:
    """Post-close forecast step for one ticker (DESIGN §4A stage 5)."""
    df = load_frame(s, ticker, session_date)
    if df.empty or df.index[-1] != session_date:
        return {"skipped": "no features for the session"}
    written = 0
    have_today = s.scalar(select(VolForecast.model).where(
        VolForecast.ticker == ticker, VolForecast.day == session_date,
        VolForecast.horizon == 1).limit(1))
    if have_today is None:  # a missed day: forecast today from data before today
        written += save_forecasts(s, ticker, pd.DataFrame(_forecast_from(df.iloc[:-1],
                                                                         session_date)))
    written += save_forecasts(s, ticker, pd.DataFrame(_forecast_from(
        df, next_trading_day(session_date))))
    out: dict[str, object] = {"written": written}
    has_scores = s.scalar(select(BacktestResult.model).where(BacktestResult.ticker == ticker)
                          .limit(1)) is not None
    if session_date.weekday() == RESCORE_WEEKDAY or not has_scores:
        scores = backtest.score(stored_forecasts(s, ticker, session_date), df, session_date)
        if scores:
            out["champion"] = save_scores(s, ticker, session_date, scores)
    return out


@dataclass(frozen=True)
class ChampionView:
    model: str
    display: str
    sigma_pct: float  # forecast daily volatility for the session, in percent
    regime_high: bool | None  # 5-day sigma above its 1-year 90th percentile
    sigma5_pct: float | None
    sigma5_p90_pct: float | None


def champion_for(s: Session, ticker: str, before: date) -> str:
    """The champion picked from scores strictly before `before` (no look-ahead in selection)."""
    m = s.scalar(select(BacktestResult.model).where(
        BacktestResult.ticker == ticker, BacktestResult.is_champion.is_(True),
        BacktestResult.window_end < before).order_by(BacktestResult.window_end.desc()).limit(1))
    return m or FALLBACK


def champion_view(s: Session, ticker: str, session_date: date) -> ChampionView | None:
    """Champion forecast for `session_date` (made from data through the previous session) and the
    regime flag from its latest 5-day forecast. None if no forecast exists for the session."""
    model = champion_for(s, ticker, session_date)

    def f(day: date, h: int, m: str) -> float | None:
        return s.scalar(select(VolForecast.sigma2_hat).where(
            VolForecast.ticker == ticker, VolForecast.day == day, VolForecast.model == m,
            VolForecast.horizon == h))

    s2 = f(session_date, 1, model)
    if s2 is None and model != FALLBACK:
        model, s2 = FALLBACK, f(session_date, 1, FALLBACK)
    if s2 is None:
        return None
    nxt = s.scalar(select(VolForecast.sigma2_hat).where(
        VolForecast.ticker == ticker, VolForecast.model == model, VolForecast.horizon == 5,
        VolForecast.fitted_through == session_date))
    past = list(s.scalars(select(VolForecast.sigma2_hat).where(
        VolForecast.ticker == ticker, VolForecast.model == model, VolForecast.horizon == 5,
        VolForecast.day <= session_date, VolForecast.day > session_date - timedelta(days=400))
        .order_by(VolForecast.day.desc()).limit(REGIME_WINDOW)))
    regime = p90 = None
    if nxt is not None and len(past) >= 120:
        p90 = float(np.percentile(past, REGIME_PCT))
        regime = nxt > p90
    return ChampionView(model=model, display=DISPLAY[model], sigma_pct=float(np.sqrt(s2)),
                        regime_high=regime,
                        sigma5_pct=float(np.sqrt(nxt)) if nxt is not None else None,
                        sigma5_p90_pct=float(np.sqrt(p90)) if p90 is not None else None)
