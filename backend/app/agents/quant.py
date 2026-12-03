"""Deterministic quant analyst. No LLM: numbers are computed in code (CLAUDE.md rule 3).

Returns use the adjusted close, so splits, bonuses and dividends do not look like crashes, and a
session flagged as an ex-date is never alerted on (fault F16).

Phase 1 uses a 60-session rolling sigma as the forecast. Phase 3 swaps in the champion volatility
model (DESIGN §4B) behind the same `QuantMetrics.sigma` field; the thresholds stay the same.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from statistics import median, pstdev

from app.agents.schemas import Finding, QuantMetrics

SIGMA_WINDOW = 60
MIN_HISTORY = 20
SHOCK_MEDIUM = 2.5
SHOCK_HIGH = 3.5
SIGMA_MODEL_NAME = "60-day historical volatility"


@dataclass(frozen=True)
class Bar:
    day: date
    close: float
    adj_close: float
    volume: int


def compute_metrics(
    ticker: str, bars: Sequence[Bar], session_date: date, ex_dates: set[date]
) -> QuantMetrics | None:
    """Metrics for `session_date` from bars up to and including it. None if that bar is missing."""
    hist = sorted((b for b in bars if b.day <= session_date), key=lambda b: b.day)
    if not hist or hist[-1].day != session_date or len(hist) < 2:
        return None
    rets = [math.log(b.adj_close / a.adj_close) for a, b in zip(hist, hist[1:], strict=False)]
    today_ret = rets[-1]
    prior = rets[:-1][-SIGMA_WINDOW:]
    sigma = pstdev(prior) if len(prior) >= MIN_HISTORY else None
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
    summary = (f"{ticker} {moved} {abs(pct):.1f}%, {m.shock:.1f}× its {SIGMA_MODEL_NAME} "
               f"of {sigma_pct:.1f}%.")
    conf = min(0.95, 0.5 + 0.1 * m.shock) if impact != "none" else 0.6
    return Finding(ticker=ticker, agent="quant", signal=signal, impact=impact, confidence=conf,
                   summary=summary, event_type="price_move", evidence_ids=[m.evidence_id],
                   attempt=attempt, method="code")
