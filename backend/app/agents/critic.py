"""Critic: one verdict per ticker, with per-ticker isolation (F17) and alert fingerprints (F8).

The rules critic reviews every ticker. The critic LLM (70B -> Scout -> Gemini) then re-reviews at
most `critic_llm_max_tickers` (6) a run: only tickers with a medium+ finding or conflicting
findings, highest rule severity first (DESIGN §9.1). The LLM may lower severity and rewrite the
headline, never raise severity above the rules draft; evidence, event type and fingerprint stay
computed in code. A failed LLM review keeps the rules verdict. A failure on one ticker yields an
`error` verdict for that ticker only; the run carries on.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from app.agents.prompts import critic_prompt
from app.agents.schemas import (IMPACT_RANK, Bundle, CriticReview, Finding, RevisionRequest,
                                Verdict)
from app.llm import LLMClient, call_structured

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


# A news-only medium needs a credible source and a confident analyst to stand (fault: 12 of 15
# tickers came out medium on 11 Dec, mostly from broker notes and market round-ups).
NEWS_MEDIUM_MIN_CONFIDENCE = 0.7
NEWS_MEDIUM_MAX_TIER = 2


def news_only_unconfirmed(bundle: Bundle, findings: list[Finding]) -> bool:
    """True when the only medium+ finding is news, with no filing or price shock behind it, and the
    news cites no tier-1/2 source or the analyst is not confident."""
    medium_plus = [f for f in findings if IMPACT_RANK[f.impact] >= IMPACT_RANK["medium"]]
    if not medium_plus or any(f.agent != "news" for f in medium_plus):
        return False
    tiers = {n.id: n.tier for n in bundle.news}
    for f in medium_plus:
        credible = any(tiers.get(e, 3) <= NEWS_MEDIUM_MAX_TIER for e in f.evidence_ids)
        if credible and f.confidence >= NEWS_MEDIUM_MIN_CONFIDENCE:
            return False
    return True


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
    if severity == "medium" and news_only_unconfirmed(bundle, usable):
        severity = "low"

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


# --- critic LLM ------------------------------------------------------------------------------


def needs_llm_review(findings: Iterable[Finding]) -> bool:
    """DESIGN §3: the critic LLM runs only when a finding is medium+ or findings conflict."""
    usable = [f for f in findings if f.method != "error"]
    if any(IMPACT_RANK[f.impact] >= IMPACT_RANK["medium"] for f in usable):
        return True
    signals = {f.signal for f in usable if f.impact != "none"}
    return {"positive", "negative"} <= signals


def select_for_llm(
    verdicts: dict[str, Verdict], findings_by_ticker: dict[str, list[Finding]], cap: int
) -> list[str]:
    """At most `cap` tickers for the critic LLM, highest rule severity (then confidence) first."""
    eligible = [t for t, v in verdicts.items()
                if v.severity not in ("error",) and needs_llm_review(findings_by_ticker.get(t, []))]
    eligible.sort(key=lambda t: (-IMPACT_RANK[verdicts[t].severity], -verdicts[t].confidence, t))
    return eligible[:max(cap, 0)]


def llm_review(
    bundle: Bundle,
    findings: list[Finding],
    base: Verdict,
    chain: Sequence[LLMClient],
    *,
    allow_revision: bool,
    usage: list[dict[str, Any]] | None = None,
) -> tuple[Verdict, list[RevisionRequest]]:
    """Ask the critic LLM to review the rules draft. Falls back to `base` if every model fails."""
    res = call_structured(chain, critic_prompt(bundle, findings, base), CriticReview,
                          lambda: _review_from(base), purpose="critic")
    if usage is not None:
        usage.extend(c.as_dict() for c in res.calls)
    if res.method != "llm":
        return base, revision_requests(bundle, findings) if allow_revision else []
    r: CriticReview = res.value
    # Never above the rules draft (which is already capped at the highest analyst impact).
    severity = r.severity if IMPACT_RANK[r.severity] <= IMPACT_RANK[base.severity] else base.severity
    direction = r.direction if severity != "none" else "none"
    v = base.model_copy(update={
        "severity": severity,
        "direction": direction,
        "confidence": round(min(r.confidence, 1.0), 2),
        "headline": r.headline.strip() or base.headline,
        "rationale": r.rationale.strip() + f" [rules draft: {base.severity}/{base.direction}]",
        "fingerprint": (fingerprint(base.ticker, base.event_type, direction, base.evidence_ids)
                        if severity != "none" else None),
        "method": "llm",
        "model": res.model,
    })
    requests: list[RevisionRequest] = []
    agents = {f.agent for f in findings if f.method != "error"}
    if allow_revision and r.revise_agent and r.revise_agent in agents:
        requests.append(RevisionRequest(
            ticker=bundle.ticker, agent=r.revise_agent,
            feedback=r.revise_feedback or "Re-check what your items actually support."))
    return v, requests


def _review_from(v: Verdict) -> CriticReview:
    """The rules draft in CriticReview form (the rules fallback for `call_structured`)."""
    sev = v.severity if v.severity in ("none", "low", "medium", "high") else "none"
    return CriticReview(severity=sev, direction=v.direction, confidence=v.confidence,  # type: ignore[arg-type]
                        headline=v.headline[:200], rationale=v.rationale[:1200])
