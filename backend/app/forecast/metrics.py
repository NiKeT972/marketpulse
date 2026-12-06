"""Forecast scores (DESIGN §4B): QLIKE, RMSE on volatility, 95% VaR breaches with Kupiec's test, and
Diebold–Mariano. Inputs are arrays of forecasts `x` and realised values `y`, both variances."""

from __future__ import annotations

import math

import numpy as np
from scipy import stats

Z95 = 1.6448536269514722  # one-sided 95% normal quantile


def _valid(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    return np.isfinite(y) & np.isfinite(x) & (y > 0) & (x > 0)


def qlike_losses(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    """L = y/x - log(y/x) - 1 per day (NaN where undefined). Zero for a perfect forecast."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    out = np.full(y.shape, np.nan)
    m = _valid(y, x)
    q = y[m] / x[m]
    out[m] = q - np.log(q) - 1
    return out


def qlike(y: np.ndarray, x: np.ndarray) -> float | None:
    v = qlike_losses(y, x)
    v = v[np.isfinite(v)]
    return float(v.mean()) if len(v) else None


def rmse_vol(y: np.ndarray, x: np.ndarray) -> float | None:
    """RMSE between forecast and realised volatility (square roots of the variances)."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    m = np.isfinite(y) & np.isfinite(x) & (y >= 0) & (x >= 0)
    if not m.any():
        return None
    return float(np.sqrt(np.mean((np.sqrt(x[m]) - np.sqrt(y[m])) ** 2)))


def var_breaches(r: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Boolean per day: the return fell below the 95% VaR, -1.645 * forecast sigma (mean zero)."""
    r, x = np.asarray(r, float), np.asarray(x, float)
    m = np.isfinite(r) & np.isfinite(x) & (x > 0)
    return r[m] < -Z95 * np.sqrt(x[m])


def kupiec_pof(breaches: int, n: int, p: float = 0.05) -> float | None:
    """p-value of Kupiec's proportion-of-failures test (chi-square, 1 dof)."""
    if n == 0:
        return None
    x, phat = breaches, breaches / n

    def ll(prob: float) -> float:
        a = (n - x) * math.log(1 - prob) if x < n else 0.0
        b = x * math.log(prob) if x > 0 else 0.0
        return a + b

    lr = -2 * (ll(p) - ll(phat))
    return float(stats.chi2.sf(max(lr, 0.0), 1))


def diebold_mariano(loss_a: np.ndarray, loss_b: np.ndarray) -> tuple[float | None, float | None]:
    """DM statistic and two-sided p-value for one-step forecasts; negative means `a` is better."""
    a, b = np.asarray(loss_a, float), np.asarray(loss_b, float)
    m = np.isfinite(a) & np.isfinite(b)
    d = a[m] - b[m]
    n = len(d)
    if n < 10:
        return None, None
    sd = d.std(ddof=1)
    if sd == 0:
        return 0.0, 1.0
    stat = d.mean() / (sd / math.sqrt(n))
    return float(stat), float(2 * stats.norm.sf(abs(stat)))
