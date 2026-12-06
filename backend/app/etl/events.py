"""Event classification for NSE announcements, shared by ingestion (event_hint) and the
filings rules analyst. Pure regex; no network, no LLM."""

from __future__ import annotations

import re
from datetime import date, datetime

# (event_type, pattern, signal, impact), most specific first.
FILING_RULES: list[tuple[str, re.Pattern[str], str, str]] = [
    ("bonus", re.compile(r"\bbonus\b", re.I), "neutral", "low"),
    ("split", re.compile(r"\b(stock split|split of|sub-?division)\b", re.I), "neutral", "low"),
    ("demerger", re.compile(r"\bde-?merger\b", re.I), "neutral", "medium"),
    ("dividend", re.compile(r"\bdividend\b", re.I), "positive", "low"),
    ("results", re.compile(r"\b(financial results|quarterly results|audited results)\b", re.I),
     "neutral", "medium"),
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
EX_DATE_EVENTS = ("split", "bonus", "dividend", "demerger")
PRICE_ADJUSTING_EVENTS = ("split", "bonus", "demerger")  # DQ-7: explain a mechanical jump

_DATE = re.compile(
    r"(?:ex[- ]?date|record date)\D{0,25}"
    r"(\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ,]+\d{4})", re.I)


def classify_event(text: str) -> str | None:
    """The first matching event type for an announcement's text, or None."""
    for event, pat, _sig, _imp in FILING_RULES:
        if pat.search(text or ""):
            return event
    return None


def parse_ex_date(text: str) -> date | None:
    """An ex-date or record date written in the announcement text, if any."""
    m = _DATE.search(text or "")
    if not m:
        return None
    raw = re.sub(r"[/ ,]+", "-", m.group(1).strip())
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None
