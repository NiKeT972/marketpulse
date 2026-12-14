"""The five volatility models of DESIGN §4B behind one interface.

Input is a per-ticker frame indexed by trading day with columns `r` (log return in percent, NaN on
ex-dates), `pk` (Parkinson variance, percent squared) and `vix` (India VIX close). Every model:

- `fit(history)` learns from every row of `history` (the caller passes only past rows),
- `update(row)` advances its state by one newly observed day without refitting,
- `forecast(h)` returns the next `h` daily variances in percent squared.

A NaN return (ex-date) carries no information and leaves the state unchanged.
"""

from __future__ import annotations

import math
from collections import deque
from datetime import date, timedelta
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app.calendar import is_trading_day

MODEL_NAMES = ("hist22", "ewma", "garch11", "gjr", "lgbm_har")
DISPLAY = {"hist22": "22-day historical vol", "ewma": "EWMA", "garch11": "GARCH(1,1)",
           "gjr": "GJR-GARCH", "lgbm_har": "LightGBM-HAR"}
EWMA_LAMBDA = 0.94
PK_FLOOR = 1e-4  # %^2; a zero high-low range would make log(pk) infinite


def _ok(x: Any) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


class VolModel:
    """Base class. `refit_every` is the backtest's refit cadence in sessions."""

    name: ClassVar[str] = ""
    refit_every: ClassVar[int] = 10**9  # streaming models are fitted once, then updated

    def fit(self, history: pd.DataFrame) -> VolModel:
        raise NotImplementedError

    def update(self, row: pd.Series) -> None:
        raise NotImplementedError

    def forecast(self, h: int = 1) -> np.ndarray:
        raise NotImplementedError


class Hist22(VolModel):
    """Sample variance of the last 22 returns, flat over the horizon."""

    name = "hist22"
    WINDOW = 22

    def fit(self, history: pd.DataFrame) -> Hist22:
        self._r: deque[float] = deque(maxlen=self.WINDOW)
        for x in history["r"]:
            self.update(pd.Series({"r": x}))
        return self

    def update(self, row: pd.Series) -> None:
        if _ok(row["r"]):
            self._r.append(float(row["r"]))

    def forecast(self, h: int = 1) -> np.ndarray:
        if len(self._r) < 2:
            raise ValueError("hist22 needs at least 2 returns")
        return np.full(h, float(np.var(self._r, ddof=1)))


class Ewma(VolModel):
    """RiskMetrics: s2[t+1] = lambda * s2[t] + (1 - lambda) * r[t]^2, seeded with the first r^2."""

    name = "ewma"

    def __init__(self, lam: float = EWMA_LAMBDA) -> None:
        self.lam = lam
        self.s2: float | None = None

    def fit(self, history: pd.DataFrame) -> Ewma:
        self.s2 = None
        for x in history["r"]:
            self.update(pd.Series({"r": x}))
        return self

    def update(self, row: pd.Series) -> None:
        r = row["r"]
        if not _ok(r):
            return
        self.s2 = r * r if self.s2 is None else self.lam * self.s2 + (1 - self.lam) * r * r

    def forecast(self, h: int = 1) -> np.ndarray:
        if self.s2 is None:
            raise ValueError("ewma has no returns yet")
        return np.full(h, self.s2)


class Garch(VolModel):
    """GARCH(1,1) or GJR-GARCH(1,1,1) with Student-t errors and a constant mean (`arch`).

    Fitted every 5 sessions; between fits the variance recursion is run forward with the fitted
    parameters, which is exactly what a refit-free one-step forecast does.
    """

    refit_every = 5

    def __init__(self, o: int = 0) -> None:
        self.o = o
        self.params: dict[str, float] | None = None
        self.s2_next: float | None = None

    @property
    def name(self) -> str:  # type: ignore[override]
        return "gjr" if self.o else "garch11"

    def fit(self, history: pd.DataFrame) -> Garch:
        from arch import arch_model

        r = history["r"].dropna().to_numpy(dtype=float)
        am = arch_model(r, mean="Constant", vol="GARCH", p=1, o=self.o, q=1, dist="t",
                        rescale=False)
        start = None
        if self.params is not None:  # warm start from the previous fit
            p = self.params
            start = np.array([p["mu"], p["omega"], p["alpha"], *([p["gamma"]] if self.o else []),
                              p["beta"], p["nu"]])
        res = am.fit(disp="off", show_warning=False, starting_values=start,
                     options={"maxiter": 200})
        pv = res.params
        self.params = {"mu": float(pv["mu"]), "omega": float(pv["omega"]),
                       "alpha": float(pv["alpha[1]"]),
                       "gamma": float(pv["gamma[1]"]) if self.o else 0.0,
                       "beta": float(pv["beta[1]"]), "nu": float(pv["nu"])}
        s2_last = float(res.conditional_volatility[-1]) ** 2
        self.s2_next = self._step(s2_last, r[-1])
        return self

    def _step(self, s2: float, r: float) -> float:
        p = self.params
        e = r - p["mu"]
        return p["omega"] + (p["alpha"] + (p["gamma"] if e < 0 else 0.0)) * e * e + p["beta"] * s2

    def update(self, row: pd.Series) -> None:
        if _ok(row["r"]) and self.s2_next is not None:
            self.s2_next = self._step(self.s2_next, float(row["r"]))

    def forecast(self, h: int = 1) -> np.ndarray:
        if self.s2_next is None:
            raise ValueError("garch is not fitted")
        p = self.params
        pers = p["alpha"] + p["beta"] + p["gamma"] / 2
        if pers >= 1:
            return np.full(h, self.s2_next)
        uncond = p["omega"] / (1 - pers)
        return np.array([uncond + pers**k * (self.s2_next - uncond) for k in range(h)])


def next_trading_day(d: date) -> date:
    cur = d + timedelta(days=1)
    while not is_trading_day(cur):
        cur += timedelta(days=1)
    return cur


class LgbmHar(VolModel):
    """LightGBM on HAR-style features predicting the next day's log Parkinson variance.

    Features at day t: log Parkinson variance over 1, 5 and 22 days, |r_t|, India VIX and the
    weekday of the day being forecast. Retrained every 20 sessions on a trailing 3-year window. The
    log forecast is mapped back with Duan's smearing factor so it is unbiased in variance terms.
    """

    name = "lgbm_har"
    refit_every = 20
    TRAIN_WINDOW = 756  # ~3 years of sessions
    FEATURES = ["lpk1", "lpk5", "lpk22", "absr", "vix", "wd"]

    def __init__(self) -> None:
        self.model: Any = None
        self.smear = 1.0
        self._rows: deque[dict[str, Any]] = deque(maxlen=22)

    @staticmethod
    def _frame(history: pd.DataFrame) -> pd.DataFrame:
        pk = history["pk"].clip(lower=PK_FLOOR)
        f = pd.DataFrame(index=history.index)
        f["lpk1"] = np.log(pk)
        f["lpk5"] = np.log(pk.rolling(5, min_periods=4).mean())
        f["lpk22"] = np.log(pk.rolling(22, min_periods=18).mean())
        f["absr"] = history["r"].abs()
        f["vix"] = history["vix"]
        return f

    def fit(self, history: pd.DataFrame) -> LgbmHar:
        import lightgbm as lgb

        hist = history.iloc[-(self.TRAIN_WINDOW + 23):]
        f = self._frame(hist)
        days = list(hist.index)
        f["wd"] = [d.weekday() for d in days[1:]] + [next_trading_day(days[-1]).weekday()]
        y = np.log(hist["pk"].clip(lower=PK_FLOOR)).shift(-1)  # next day's log Parkinson variance
        train = f.assign(y=y).iloc[:-1].dropna(subset=["lpk22", "y"]).iloc[-self.TRAIN_WINDOW:]
        if len(train) < 100:
            raise ValueError("lgbm_har needs at least 100 training rows")
        params = {"objective": "regression", "learning_rate": 0.05, "num_leaves": 15,
                  "min_data_in_leaf": 20, "deterministic": True, "num_threads": 1,
                  "seed": 7, "verbose": -1}
        self.model = lgb.train(params, lgb.Dataset(train[self.FEATURES], train["y"]),
                               num_boost_round=200)
        resid = train["y"] - self.model.predict(train[self.FEATURES])
        self.smear = float(np.mean(np.exp(resid)))
        self._rows = deque(({"day": d, **r} for d, r in hist[["r", "pk", "vix"]].tail(22)
                            .to_dict("index").items()), maxlen=22)
        return self

    def update(self, row: pd.Series) -> None:
        self._rows.append({"day": row.name, "r": row.get("r"), "pk": row.get("pk"),
                           "vix": row.get("vix")})

    def forecast(self, h: int = 1) -> np.ndarray:
        if self.model is None:
            raise ValueError("lgbm_har is not fitted")
        hist = pd.DataFrame(list(self._rows)).set_index("day")
        x = self._frame(hist).iloc[[-1]].copy()
        x["wd"] = next_trading_day(hist.index[-1]).weekday()
        v = float(np.exp(self.model.predict(x[self.FEATURES])[0]) * self.smear)
        return np.full(h, v)


def make(name: str) -> VolModel:
    return {"hist22": Hist22, "ewma": Ewma, "garch11": lambda: Garch(0), "gjr": lambda: Garch(1),
            "lgbm_har": LgbmHar}[name]()
