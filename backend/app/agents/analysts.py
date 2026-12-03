"""News and filings analysts.

Each analyst tries the LLM chain (Phase 4) and falls back to keyword/regex rules, which are also the
evaluation baseline. Every LLM answer is schema-validated and its cited IDs are checked against the
bundle (F15). The finding records `method` and `model`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.agents.prompts import filings_prompt, news_prompt, validate_citations
from app.agents.schemas import Bundle, FilingAnalysis, Finding, NewsAnalysis
from app.llm import LLMClient, call_structured

# --- rules baselines -------------------------------------------------------------------------

NEG_WORDS = re.compile(
    r"\b(penalt\w*|fine[ds]?|probe|raid\w*|fraud|default\w*|downgrad\w*|slump\w*|plunge\w*|"
    r"slide\w*|falls?|fell|loss(es)?|resign\w*|ban(s|ned)?|show[- ]cause|lapses?|halt\w*|"
    r"litigation|lawsuit|insolvency|weak\w*)\b",
    re.IGNORECASE,
)
POS_WORDS = re.compile(
    r"\b(wins?|won|order|contract|upgrad\w*|surge\w*|jumps?|soar\w*|record|profit\s+rises?|"
    r"beats?|approval|approved|expan\w*|acquir\w*|growth|strong)\b",
    re.IGNORECASE,
)
STRONG_WORDS = re.compile(
    r"\b(penalt\w*|fraud|raid\w*|default\w*|insolvency|ban(ned)?|crore\s+order|downgrad\w*)\b",
    re.IGNORECASE,
)

FILING_RULES: list[tuple[str, re.Pattern[str], str, str]] = [
    # (event_type, pattern, signal, impact)
    ("bonus", re.compile(r"\bbonus\b", re.I), "neutral", "low"),
    ("split", re.compile(r"\b(split|sub-?division)\b", re.I), "neutral", "low"),
    ("demerger", re.compile(r"\bde-?merger\b", re.I), "neutral", "medium"),
    ("dividend", re.compile(r"\bdividend\b", re.I), "positive", "low"),
    ("results", re.compile(r"\b(financial results|quarterly results)\b", re.I), "neutral", "medium"),
    ("order_win", re.compile(r"\b(award of order|order win|bagging|receipt of order)\b", re.I),
     "positive", "medium"),
    ("acquisition", re.compile(r"\b(acquisition|amalgamation|merger)\b", re.I), "neutral", "medium"),
    ("fund_raise", re.compile(r"\b(qip|preferential issue|rights issue|fund rais)", re.I),
     "neutral", "low"),
    ("rating", re.compile(r"\bcredit rating\b", re.I), "neutral", "low"),
    ("management_change", re.compile(r"\b(resignation|appointment|cessation)\b", re.I),
     "neutral", "low"),
    ("regulatory", re.compile(r"\b(penalty|show cause|sebi order|rbi)\b", re.I), "negative", "high"),
    ("litigation", re.compile(r"\b(litigation|dispute|court|tribunal)\b", re.I), "negative", "medium"),
    ("board_meeting", re.compile(r"\bboard meeting\b", re.I), "neutral", "none"),
]
IMPACT_ORDER = ["none", "low", "medium", "high"]


def rules_news(bundle: Bundle) -> NewsAnalysis:
    """Keyword baseline for headlines."""
    pos = neg = strong = 0
    cited: list[str] = []
    best_tier = 3
    for n in bundle.news:
        text = f"{n.title} {n.summary or ''}"
        p, q = len(POS_WORDS.findall(text)), len(NEG_WORDS.findall(text))
        if p or q:
            cited.append(n.id)
            best_tier = min(best_tier, n.tier)
        pos, neg = pos + p, neg + q
        strong += 1 if STRONG_WORDS.search(text) and n.tier <= 2 else 0
    if pos == neg == 0:
        return NewsAnalysis(signal="neutral", impact="none", confidence=0.3,
                            summary="No headline carries a clear event.", cited_ids=[])
    signal = "positive" if pos > neg else "negative" if neg > pos else "mixed"
    impact = "high" if strong >= 2 else "medium" if (strong or best_tier <= 2) else "low"
    conf = 0.6 if best_tier <= 2 else 0.4
    summary = f"{len(cited)} relevant headline(s) lean {signal} (keyword rules)."
    return NewsAnalysis(signal=signal, impact=impact, confidence=conf, summary=summary,
                        cited_ids=cited[:20])


def rules_filings(bundle: Bundle) -> FilingAnalysis:
    """Regex baseline for NSE announcements: the most severe matching rule wins."""
    best: tuple[str, str, str, str] | None = None
    for f in bundle.filings:
        text = f"{f.event_hint or ''} {f.subject} {f.details or ''}"
        for event, pat, signal, impact in FILING_RULES:
            if pat.search(text):
                if best is None or IMPACT_ORDER.index(impact) > IMPACT_ORDER.index(best[3]):
                    best = (f.id, event, signal, impact)
                break
    if best is None:
        ids = [f.id for f in bundle.filings][:20]
        return FilingAnalysis(event_type="other", signal="neutral", impact="low", confidence=0.3,
                              summary="Announcement(s) did not match a known event type.",
                              cited_ids=ids)
    fid, event, signal, impact = best
    return FilingAnalysis(event_type=event, signal=signal, impact=impact, confidence=0.7,
                          summary=f"NSE filing classified as {event.replace('_', ' ')} (regex rules).",
                          cited_ids=[fid])


# --- analysts --------------------------------------------------------------------------------


def run_news_analyst(
    bundle: Bundle, chain: Sequence[LLMClient] = (), attempt: int = 1, feedback: str | None = None
) -> Finding:
    """Analyse new headlines for one ticker."""
    res = call_structured(chain, news_prompt(bundle, feedback), NewsAnalysis,
                          lambda: rules_news(bundle))
    out = res.value
    cited, conf = validate_citations(out.cited_ids, bundle.allowed_ids("news"), out.confidence)
    return Finding(ticker=bundle.ticker, agent="news", signal=out.signal, impact=out.impact,
                   confidence=conf, summary=out.summary, event_type="news", evidence_ids=cited,
                   attempt=attempt, method=res.method, model=res.model)


def run_filings_analyst(
    bundle: Bundle, chain: Sequence[LLMClient] = (), attempt: int = 1, feedback: str | None = None
) -> Finding:
    """Analyse new NSE announcements for one ticker."""
    res = call_structured(chain, filings_prompt(bundle, feedback), FilingAnalysis,
                          lambda: rules_filings(bundle))
    out = res.value
    cited, conf = validate_citations(out.cited_ids, bundle.allowed_ids("filings"), out.confidence)
    return Finding(ticker=bundle.ticker, agent="filings", signal=out.signal, impact=out.impact,
                   confidence=conf, summary=out.summary, event_type=out.event_type,
                   evidence_ids=cited, attempt=attempt, method=res.method, model=res.model)
