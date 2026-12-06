"""Deterministic quant analyst. No LLM: numbers are computed in code (CLAUDE.md rule 3).

Returns use the adjusted close, so splits, bonuses and dividends do not look like crashes, and a
session flagged as an ex-date is never alerted on (fault F16).

The shock is |r_t| / sigma_t where sigma_t is the champion model's one-day forecast for the session,
made from data through the previous session (DESIGN §4B, rule 9). Without a stored forecast (demo
companies, tickers with under 500 clean sessions) an EWMA (lambda 0.94) over the prior returns is
computed here instead. A regime note flags a 5-day forecast above its 1-year 90th percentile.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from statistics import median
from typing import TYPE_CHECKING

from app.agents.schemas import Finding, QuantMetrics

if TYPE_CHECKING:
    from app.forecast.service import ChampionView

MIN_HISTORY = 20
EWMA_LAMBDA = 0.94
SHOCK_MEDIUM = 2.5
SHOCK_HIGH = 3.5
FALLBACK_MODEL = "EWMA"


def ewma_sigma(rets: Sequence[float], lam: float = EWMA_LAMBDA) -> float | None:
    """RiskMetrics sigma after the given returns, seeded with the first squared return."""
    if len(rets) < MIN_HISTORY:
        return None
    s2 = rets[0] ** 2
    for r in rets[1:]:
        s2 = lam * s2 + (1 - lam) * r * r
    return math.sqrt(s2)


@dataclass(frozen=True)
class Bar:
    day: date
    close: float
    adj_close: float
    volume: int


def compute_metrics(
    ticker: str, bars: Sequence[Bar], session_date: date, ex_dates: set[date],
    forecast: ChampionView | None = None,
) -> QuantMetrics | None:
    """Metrics for `session_date` from bars up to and including it. None if that bar is missing.

    `forecast` is the champion's stored forecast for the session; without it sigma is an EWMA of
    the returns before the session (ex-date returns excluded).
    """
    hist = sorted((b for b in bars if b.day <= session_date), key=lambda b: b.day)
    if not hist or hist[-1].day != session_date or len(hist) < 2:
        return None
    rets = [math.log(b.adj_close / a.adj_close) for a, b in zip(hist, hist[1:], strict=False)]
    today_ret = rets[-1]
    if forecast is not None:
        sigma, model = forecast.sigma_pct / 100, forecast.display
    else:
        prior = [r for b, r in zip(hist[1:-1], rets[:-1], strict=False) if b.day not in ex_dates]
        sigma, model = ewma_sigma(prior), FALLBACK_MODEL
    shock = abs(today_ret) / sigma if sigma else None
    vols = [b.volume for b in hist[:-1][-20:] if b.volume > 0]
    vol_ratio = hist[-1].volume / median(vols) if vols else None
    return QuantMetrics(
        session_date=session_date.isoformat(),
        close=hist[-1].close,
        adj_close=hist[-1].adj_close,
        log_return=today_ret,
        sigma=sigma,
        shock=shock,
        volume_ratio=vol_ratio,
        is_ex_date=session_date in ex_dates,
        evidence_id=f"bar:{ticker}:{session_date.isoformat()}",
        sigma_model=model if sigma else None,
        regime_high=forecast.regime_high if forecast else None,
        sigma5_pct=forecast.sigma5_pct if forecast else None,
        sigma5_p90_pct=forecast.sigma5_p90_pct if forecast else None,
    )


def run_quant(ticker: str, m: QuantMetrics, attempt: int = 1) -> Finding:
    """Shock signal: |r| / sigma >= 2.5 -> medium, >= 3.5 -> high. Ex-dates are skipped."""
    pct = (math.exp(m.log_return) - 1) * 100
    moved = "rose" if pct >= 0 else "fell"
    if m.is_ex_date:
        return Finding(ticker=ticker, agent="quant", signal="neutral", impact="none",
                       confidence=0.9, event_type="price_move", evidence_ids=[m.evidence_id],
                       summary=f"{ticker} is on an ex-date; the {abs(pct):.1f}% move is not "
                               "assessed as a price shock.",
                       attempt=attempt, method="code")
    if m.shock is None or m.sigma is None:
        return Finding(ticker=ticker, agent="quant", signal="neutral", impact="none",
                       confidence=0.3, event_type="price_move", evidence_ids=[m.evidence_id],
                       summary=f"{ticker} {moved} {abs(pct):.1f}%; too little history to judge.",
                       attempt=attempt, method="code")
    impact = "high" if m.shock >= SHOCK_HIGH else "medium" if m.shock >= SHOCK_MEDIUM else "none"
    signal = "neutral" if impact == "none" else ("positive" if pct > 0 else "negative")
    sigma_pct = m.sigma * 100
    summary = (f"{ticker} {moved} {abs(pct):.1f}%, {m.shock:.1f}× its {m.sigma_model} forecast "
               f"of {sigma_pct:.1f}%.")
    conf = min(0.95, 0.5 + 0.1 * m.shock) if impact != "none" else 0.6
    if m.regime_high:  # a low-severity note on its own, extra context on a shock
        summary += (f" Volatility regime: the {m.sigma_model} 5-day forecast of "
                    f"{m.sigma5_pct:.1f}% is above its 1-year 90th percentile "
                    f"({m.sigma5_p90_pct:.1f}%).")
        if impact == "none":
            impact, conf = "low", 0.6
    return Finding(ticker=ticker, agent="quant", signal=signal, impact=impact, confidence=conf,
                   summary=summary, event_type="price_move", evidence_ids=[m.evidence_id],
                   attempt=attempt, method="code", model=m.sigma_model)
