"""Critic: one verdict per ticker, with per-ticker isolation (F17) and alert fingerprints (F8).

Phase 1 ships the rules critic, which is also the fallback when the critic LLM (Phase 4) is
unavailable or over its per-run cap. A failure on one ticker yields an `error` verdict for that
ticker only; the run carries on.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterable

from app.agents.schemas import IMPACT_RANK, Bundle, Finding, RevisionRequest, Verdict

log = logging.getLogger(__name__)

SIGNAL_DIR = {"positive": "up", "negative": "down", "mixed": "mixed", "neutral": "none"}


def fingerprint(ticker: str, event_type: str | None, direction: str, evidence_ids: Iterable[str]) -> str:
    """ticker + event_type + direction + sorted evidence IDs -> a stable 32-char hash (DESIGN §5)."""
    key = "|".join([ticker, event_type or "", direction, ",".join(sorted(set(evidence_ids)))])
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def latest_findings(findings: Iterable[Finding]) -> dict[tuple[str, str], Finding]:
    """The latest attempt per (ticker, agent); findings are an append-only list."""
    out: dict[tuple[str, str], Finding] = {}
    for f in findings:
        key = (f.ticker, f.agent)
        if key not in out or f.attempt >= out[key].attempt:
            out[key] = f
    return out


def rules_verdict(bundle: Bundle, findings: list[Finding]) -> Verdict:
    """Combine one ticker's findings into a verdict using fixed rules."""
    t = bundle.ticker
    if bundle.error:
        return error_verdict(t, f"data load failed: {bundle.error}")
    usable = [f for f in findings if f.method != "error"]
    failed = [f for f in findings if f.method == "error"]
    if not usable:
        if failed:
            return error_verdict(t, "; ".join(f.summary for f in failed))
        note = "no price bar for the session" if bundle.stale else "no new input"
        return Verdict(ticker=t, severity="none", direction="none", confidence=0.0,
                       headline=f"Not analysed: {note}.", rationale=note, method="rules")

    rated = [f for f in usable if f.impact != "none"]
    top = max(usable, key=lambda f: (IMPACT_RANK[f.impact], f.confidence))
    severity = top.impact
    # A lone tier-3-style news claim without price or filing support is capped at medium.
    if severity == "high" and len(rated) == 1 and top.agent == "news":
        severity = "medium"

    dirs = {SIGNAL_DIR[f.signal] for f in rated if f.signal != "neutral"}
    direction = dirs.pop() if len(dirs) == 1 else ("mixed" if dirs else "none")
    contributing = rated or [top]
    confidence = round(sum(f.confidence for f in contributing) / len(contributing), 2)
    evidence = sorted({e for f in contributing for e in f.evidence_ids})
    event_type = next((f.event_type for f in contributing if f.agent == "filings"), None) or (
        top.event_type
    )
    headline = top.summary
    rationale = " ".join(f"[{f.agent}/{f.method}] {f.summary}" for f in usable)
    if failed:
        rationale += " Failed agents: " + ", ".join(f.agent for f in failed) + "."
    if bundle.stale:
        rationale += " Price bar missing for the session (stale)."
    return Verdict(
        ticker=t, severity=severity, direction=direction, confidence=confidence,
        headline=headline, rationale=rationale, event_type=event_type, evidence_ids=evidence,
        fingerprint=fingerprint(t, event_type, direction, evidence) if severity != "none" else None,
        method="rules",
    )


def error_verdict(ticker: str, reason: str) -> Verdict:
    return Verdict(ticker=ticker, severity="error", direction="none", confidence=0.0,
                   headline=f"Not analysed: error ({reason[:120]})", rationale=reason,
                   method="error")


def revision_requests(bundle: Bundle, findings: list[Finding]) -> list[RevisionRequest]:
    """Ask for one redo when news and filings point opposite ways and one is weakly supported.

    The weaker of the two (lower confidence) is sent back only if quant does not side with it.
    """
    by_agent = {f.agent: f for f in findings if f.method != "error"}
    news, fil = by_agent.get("news"), by_agent.get("filings")
    if not news or not fil:
        return []
    pair = {news.signal, fil.signal}
    if pair != {"positive", "negative"}:
        return []
    weaker, stronger = sorted([news, fil], key=lambda f: f.confidence)
    if weaker.confidence >= 0.5:
        return []
    quant = by_agent.get("quant")
    if quant and quant.signal == weaker.signal:
        return []
    return [RevisionRequest(
        ticker=bundle.ticker, agent=weaker.agent,  # type: ignore[arg-type]
        feedback=f"Your {weaker.signal} reading conflicts with the {stronger.agent} analyst's "
                 f"{stronger.signal} reading ({stronger.summary}). Re-check what the items "
                 "actually support.",
    )]


def review_all(
    bundles: dict[str, Bundle],
    findings: list[Finding],
    allow_revision: bool,
    review_fn: Callable[[Bundle, list[Finding]], Verdict] = rules_verdict,
) -> tuple[dict[str, Verdict], list[RevisionRequest]]:
    """Review every ticker independently; one ticker's exception never affects another (F17)."""
    latest = latest_findings(findings)
    verdicts: dict[str, Verdict] = {}
    requests: list[RevisionRequest] = []
    for ticker, bundle in bundles.items():
        mine = [f for (t, _), f in latest.items() if t == ticker]
        try:
            verdicts[ticker] = review_fn(bundle, mine)
            if allow_revision:
                requests.extend(revision_requests(bundle, mine))
        except Exception as exc:  # noqa: BLE001 - isolate the failure to this ticker
            log.exception("critic failed for %s", ticker)
            verdicts[ticker] = error_verdict(ticker, f"critic failed: {type(exc).__name__}: {exc}")
    return verdicts, requests
