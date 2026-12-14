"""Champion pick (DESIGN §4B): per ticker, the model with the lowest QLIKE over the trailing 60
sessions, re-picked weekly."""

from __future__ import annotations

from app.forecast.models import MODEL_NAMES

FALLBACK = "ewma"


def pick_champion(scores: dict[str, dict]) -> str:
    """Lowest `qlike_60`; ties go to the simpler model (MODEL_NAMES order); EWMA if none scored."""
    ranked = [(s["qlike_60"], MODEL_NAMES.index(m), m) for m, s in scores.items()
              if s.get("qlike_60") is not None and m in MODEL_NAMES]
    return min(ranked)[2] if ranked else FALLBACK
