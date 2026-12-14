"""Phase 3: volatility models, metrics, champion pick and no look-ahead (rule 9)."""

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.calendar import trading_days
from app.forecast import metrics
from app.forecast.backtest import score, walk_forward
from app.forecast.champion import pick_champion
from app.forecast.models import MODEL_NAMES, Ewma, Garch, Hist22, make


def synthetic(n: int = 620, seed: int = 3) -> pd.DataFrame:
    """A GARCH(1,1)-like return series in percent with Parkinson variance and a VIX column."""
    rng = np.random.default_rng(seed)
    days = trading_days(date(2023, 1, 2), date(2026, 12, 31))[:n]
    s2, rows = 2.0, []
    for d in days:
        r = math.sqrt(s2) * rng.standard_t(6) / math.sqrt(1.5)
        rows.append({"day": d, "r": r, "pk": s2 * rng.uniform(0.4, 1.2), "vix": 12 + s2})
        s2 = 0.1 + 0.08 * r * r + 0.87 * s2
    df = pd.DataFrame(rows).set_index("day")
    if n > 300:
        df.loc[df.index[300], "r"] = np.nan  # an ex-date
    return df


# --- metrics against hand-computed values ----------------------------------------------------


def test_qlike_and_rmse_by_hand():
    assert metrics.qlike(np.array([2.0]), np.array([1.0])) == pytest.approx(2 - math.log(2) - 1)
    assert metrics.qlike(np.array([3.0, 5.0]), np.array([3.0, 5.0])) == 0
    # zero or missing realised values are skipped, not scored
    assert metrics.qlike(np.array([0.0, np.nan, 2.0]), np.array([1.0, 1.0, 1.0])) == \
        pytest.approx(2 - math.log(2) - 1)
    assert metrics.rmse_vol(np.array([4.0, 9.0]), np.array([1.0, 4.0])) == pytest.approx(1.0)


def test_var_breaches_and_kupiec_by_hand():
    br = metrics.var_breaches(np.array([-2.0, -1.0, 3.0]), np.array([1.0, 1.0, 1.0]))
    assert br.tolist() == [True, False, False]  # -2 < -1.645; -1 is not
    assert metrics.kupiec_pof(5, 100) == pytest.approx(1.0)  # exactly 5%
    lr = -2 * ((85 * math.log(0.95) + 15 * math.log(0.05))
               - (85 * math.log(0.85) + 15 * math.log(0.15)))
    assert lr == pytest.approx(14.0500, abs=1e-4)
    assert metrics.kupiec_pof(15, 100) == pytest.approx(0.000178, abs=1e-6)  # chi2(1) tail
    assert metrics.kupiec_pof(0, 100) < 0.05  # no breaches at all is also wrong


def test_diebold_mariano_by_hand():
    a = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    b = a + np.array([1.0, 0.0] * 5)  # a is better on half the days
    stat, p = metrics.diebold_mariano(a, b)
    d = a - b
    assert stat == pytest.approx(d.mean() / (d.std(ddof=1) / math.sqrt(10)))  # -3.0
    assert stat == pytest.approx(-3.0) and p == pytest.approx(0.0026998, abs=1e-6)


# --- models ----------------------------------------------------------------------------------


def test_ewma_recursion_by_hand():
    df = pd.DataFrame({"r": [1.0, 2.0, np.nan, 3.0]})
    # seed 1; .94*1 + .06*4 = 1.18; NaN skipped; .94*1.18 + .06*9 = 1.6492
    assert Ewma().fit(df).forecast(1)[0] == pytest.approx(1.6492)


def test_hist22_is_sample_variance_of_last_22():
    df = synthetic(100)
    want = df["r"].dropna().iloc[-22:].var(ddof=1)
    assert Hist22().fit(df).forecast(2) == pytest.approx([want, want])


@pytest.mark.parametrize("o", [0, 1])
def test_garch_recursion_matches_arch(o):
    from arch import arch_model

    df = synthetic(600)
    g = Garch(o).fit(df.iloc[:-5])
    for _, row in df.iloc[-5:].iterrows():  # advance five days without refitting
        g.update(row)
    r = df["r"].dropna().to_numpy()
    res = arch_model(r, mean="Constant", vol="GARCH", p=1, o=o, q=1, dist="t",
                     rescale=False).fix([g.params[k] for k in
                                         ["mu", "omega", "alpha", *(["gamma"] if o else []),
                                          "beta", "nu"]])
    assert g.forecast(1)[0] == pytest.approx(res.forecast(horizon=1).variance.values[-1, 0],
                                             rel=1e-6)
    f = g.forecast(5)
    assert f[0] == pytest.approx(res.forecast(horizon=5).variance.values[-1, 0], rel=1e-6)
    assert f[4] == pytest.approx(res.forecast(horizon=5).variance.values[-1, 4], rel=1e-3)


def test_every_model_forecasts_positive_variance():
    df = synthetic(620)
    for name in MODEL_NAMES:
        f = make(name).fit(df).forecast(5)
        assert f.shape == (5,) and np.all(f > 0), name


# --- no look-ahead (rule 9) ------------------------------------------------------------------


def test_perturbing_day_t_never_changes_the_forecast_for_day_t():
    df = synthetic(620)
    t = df.index[590]
    bumped = df.copy()
    bumped.loc[t, ["r", "pk", "vix"]] = [-25.0, 400.0, 80.0]  # a wild day t
    a = walk_forward(df, oos=60).set_index(["day", "model", "horizon"])
    b = walk_forward(bumped, oos=60).set_index(["day", "model", "horizon"])
    upto = a.index.get_level_values("day") <= t
    pd.testing.assert_series_equal(a.loc[upto, "sigma2_hat"], b.loc[upto, "sigma2_hat"])
    assert set(a.reset_index()["model"]) == set(MODEL_NAMES)
    assert (a["fitted_through"] < a.index.get_level_values("day")).all()
    nxt = df.index[591]  # the next day does react to the shock, so the test has teeth
    for m in ("ewma", "garch11", "gjr", "hist22"):
        assert b.loc[(nxt, m, 1), "sigma2_hat"] > a.loc[(nxt, m, 1), "sigma2_hat"], m


# --- scoring and champion --------------------------------------------------------------------


def test_score_and_champion_pick():
    df = synthetic(620)
    fc = walk_forward(df, oos=80)
    sc = score(fc, df, df.index[-1], oos=80)
    assert set(sc) == set(MODEL_NAMES)
    assert all(v["n"] == 80 for v in sc.values())
    assert sc["ewma"]["dm_stat_vs_ewma"] is None
    assert pick_champion(sc) == min(sc, key=lambda m: (sc[m]["qlike_60"], MODEL_NAMES.index(m)))


def test_champion_ties_and_fallback():
    s = {"gjr": {"qlike_60": 0.4}, "ewma": {"qlike_60": 0.4}, "lgbm_har": {"qlike_60": 0.5}}
    assert pick_champion(s) == "ewma"  # tie -> the simpler model
    assert pick_champion({"gjr": {"qlike_60": 0.3}, "ewma": {"qlike_60": 0.4}}) == "gjr"
    assert pick_champion({}) == "ewma"
