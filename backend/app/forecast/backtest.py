"""Rolling one-step-ahead backtest (DESIGN §4B), strictly without look-ahead.

For each out-of-sample day t the model has seen rows strictly before t: it is either refitted on
`df[:t]` (on its refit schedule: GARCH every 5 sessions on an expanding window, LightGBM every 20
on a trailing 3 years) or advanced by `update(df[t-1])`. The forecast is made, then day t is
revealed. Scoring and the champion pick are pure functions of the stored forecasts and actuals.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date

import numpy as np
import pandas as pd

from app.forecast import metrics
from app.forecast.models import MODEL_NAMES, make

log = logging.getLogger(__name__)

OOS_SESSIONS = 500
MIN_TRAIN = 500
CHAMPION_WINDOW = 60
BENCHMARK = "ewma"


def walk_forward(
    df: pd.DataFrame, models: Iterable[str] = MODEL_NAMES, oos: int = OOS_SESSIONS,
    min_train: int = MIN_TRAIN,
) -> pd.DataFrame:
    """Forecasts for the last `oos` rows of `df` (or fewer if history is short).

    Returns rows (day, model, horizon, sigma2_hat, fitted_through) for horizons 1 and 5; the
    horizon-5 value is the mean daily variance over the next five sessions.
    """
    n = len(df)
    start = max(n - oos, min_train)
    rows: list[dict] = []
    days = list(df.index)
    for name in models:
        m, last_fit = None, -1
        for i in range(start, n):
            if m is None or i - last_fit >= m.refit_every:
                try:
                    # GARCH re-uses its object to warm-start from the previous parameters
                    cand = m if m is not None and name in ("garch11", "gjr") else make(name)
                    m = cand.fit(df.iloc[:i])
                except Exception as exc:  # noqa: BLE001 - keep the old fit, retry next cycle
                    log.warning("%s fit at %s failed: %s", name, days[i], exc)
                    if m is None:
                        continue
                    m.update(df.iloc[i - 1])
                last_fit = i
            else:
                m.update(df.iloc[i - 1])
            try:
                f = m.forecast(5)
            except ValueError:
                continue
            rows.append({"day": days[i], "model": name, "horizon": 1, "sigma2_hat": float(f[0]),
                         "fitted_through": days[i - 1]})
            rows.append({"day": days[i], "model": name, "horizon": 5,
                         "sigma2_hat": float(np.mean(f)), "fitted_through": days[i - 1]})
    return pd.DataFrame(rows, columns=["day", "model", "horizon", "sigma2_hat", "fitted_through"])


def score(
    fc: pd.DataFrame, actual: pd.DataFrame, window_end: date, oos: int = OOS_SESSIONS,
    trailing: int = CHAMPION_WINDOW,
) -> dict[str, dict]:
    """Per-model scores over the last `oos` forecast days up to `window_end` (horizon 1 only).

    `actual` is indexed by day with `r` and `pk`. QLIKE is reported against Parkinson variance
    (headline) and squared returns; `qlike_60` covers the trailing `trailing` days and drives the
    champion pick. DM compares each model's QLIKE losses with EWMA's on the same days.
    """
    h1 = fc[(fc["horizon"] == 1) & (fc["day"] <= window_end)]
    wide = h1.pivot_table(index="day", columns="model", values="sigma2_hat").sort_index()
    wide = wide.iloc[-oos:]
    act = actual.reindex(wide.index)
    y_pk, r = act["pk"].to_numpy(float), act["r"].to_numpy(float)
    y_sq = r * r
    losses = {m: metrics.qlike_losses(y_pk, wide[m].to_numpy(float)) for m in wide.columns}
    out: dict[str, dict] = {}
    for m in wide.columns:
        x = wide[m].to_numpy(float)
        has = np.isfinite(x)
        br = metrics.var_breaches(r[has], x[has])
        tail = losses[m][-trailing:]
        tail = tail[np.isfinite(tail)]
        dm = (metrics.diebold_mariano(losses[m], losses[BENCHMARK])
              if BENCHMARK in losses and m != BENCHMARK else (None, None))
        out[m] = {
            "n": int(has.sum()),
            "qlike": metrics.qlike(y_pk[has], x[has]),
            "qlike_sq": metrics.qlike(y_sq[has], x[has]),
            "qlike_60": float(tail.mean()) if len(tail) else None,
            "rmse_vol": metrics.rmse_vol(y_pk[has], x[has]),
            "var95_breach_rate": float(br.mean()) if len(br) else None,
            "kupiec_p": metrics.kupiec_pof(int(br.sum()), len(br)),
            "dm_stat_vs_ewma": dm[0], "dm_p": dm[1],
        }
    return out
