"""Reporter: writes the brief and sends it. No LLM.

High alerts are included as alerts only once approved (the approval gate is a publishing gate).
Alerts whose fingerprint is already in `alert_log` are listed as already sent, never re-sent (F8).
Every brief ends with the not-advice footer. Delivery uses Resend when `RESEND_API_KEY` is set,
else the console emailer (`app.emailer`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from app.agents.schemas import IMPACT_RANK, Verdict
from app.config import NOT_ADVICE_FOOTER

log = logging.getLogger(__name__)

RUN_LABEL = {"pre_market": "pre-market", "post_close": "post-close"}


class Emailer(Protocol):
    name: str

    def send(self, to: str, subject: str, body_md: str) -> None: ...


@dataclass
class ConsoleEmailer:
    """Logs the brief instead of sending it. Keeps an outbox for tests."""

    name: str = "console"
    outbox: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, body_md: str) -> None:
        self.outbox.append((to, subject, body_md))
        log.info("brief for %s: %s", to, subject)


@dataclass
class Brief:
    subject: str
    body_md: str
    alerted: list[Verdict]  # verdicts that count as newly sent alerts


def _publishable(v: Verdict) -> bool:
    """Alerts below the approval threshold publish directly; gated ones only once approved."""
    if v.already_alerted or v.severity not in ("medium", "high"):
        return False
    return v.approval in ("n/a", "approved")


def build_brief(run_type: str, session_date: date, verdicts: list[Verdict]) -> Brief:
    """Render the markdown brief for one run."""
    vs = sorted(verdicts, key=lambda v: (-IMPACT_RANK[v.severity], v.ticker))
    alerts = [v for v in vs if _publishable(v)]
    held = [v for v in vs if v.severity in ("medium", "high") and not v.already_alerted
            and v.approval not in ("n/a", "approved")]
    repeats = [v for v in vs if v.already_alerted]
    lows = [v for v in vs if v.severity == "low" and not v.already_alerted]
    errors = [v for v in vs if v.severity == "error"]
    not_analysed = [v for v in vs if v.severity == "none" and v.headline.startswith("Not analysed")]
    quiet = [v for v in vs if v.severity == "none" and v not in not_analysed]

    n_high = sum(v.severity == "high" for v in alerts)
    n_med = sum(v.severity == "medium" for v in alerts)
    counts = ", ".join(p for p in [f"{n_high} high" if n_high else "", f"{n_med} medium" if n_med else ""] if p) or "quiet"
    label = RUN_LABEL.get(run_type, run_type)
    subject = f"MarketPulse · {label} · {session_date.strftime('%d %b').lstrip('0')} · {counts}"

    def line(v: Verdict) -> str:
        ev = ", ".join(v.evidence_ids) or "no items"
        via = v.method + (f" ({v.model})" if v.model else "")
        return (f"- **{v.ticker}** · {v.severity} · {v.direction}: {v.headline} "
                f"_Evidence: {ev}. Verdict by {via}._")

    out = [f"# {subject}", "", f"Session analysed: {session_date.isoformat()} ({label} run).", ""]
    if alerts:
        out += ["## Alerts", *map(line, alerts), ""]
    if held:
        out += ["## Not published (awaiting or refused approval)",
                *[f"- **{v.ticker}**: {v.approval if v.approval != 'expired' else 'unreviewed (expired)'}"
                  for v in held], ""]
    if lows:
        out += ["## Notes", *map(line, lows), ""]
    if repeats:
        out += ["## Already alerted earlier", *[f"- **{v.ticker}**: {v.headline}" for v in repeats], ""]
    if errors or not_analysed:
        out += ["## Not analysed", *[f"- **{v.ticker}**: {v.headline}" for v in errors + not_analysed], ""]
    if quiet:
        out += ["## Quiet", ", ".join(v.ticker for v in quiet), ""]
    out += ["---", NOT_ADVICE_FOOTER]
    return Brief(subject=subject, body_md="\n".join(out), alerted=alerts)
