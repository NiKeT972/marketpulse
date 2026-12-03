"""Headline relevance filter and source tiers (fault F14, DESIGN §4 rules 3-4).

A headline is kept for a ticker only if it contains one of that ticker's must-match words as whole
words, so a generic alias such as "Eternal" or "Vayu" cannot pull in unrelated stories.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

TIER1_DOMAINS = {"nseindia.com", "bseindia.com", "sebi.gov.in", "rbi.org.in"}
TIER2_DOMAINS = {
    "economictimes.indiatimes.com",
    "livemint.com",
    "business-standard.com",
    "moneycontrol.com",
    "reuters.com",
    "bloomberg.com",
    "thehindubusinessline.com",
    "financialexpress.com",
    "cnbctv18.com",
    "ndtvprofit.com",
    # fictional outlet used only by demo mode
    "demo-business-wire.example",
}


def _pattern(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w]){re.escape(word.strip())}(?![\w])", re.IGNORECASE)


def is_relevant(text: str, must_match: list[str]) -> bool:
    """True if `text` contains any must-match word or phrase as a whole word (case-insensitive)."""
    if not must_match:
        return False
    return any(_pattern(w).search(text or "") for w in must_match if w.strip())


def source_tier(url_or_domain: str) -> int:
    """1 = exchange or regulator, 2 = allow-listed business outlet, 3 = anything else."""
    host = urlparse(url_or_domain).netloc or url_or_domain
    host = host.lower().removeprefix("www.")
    if any(host == d or host.endswith("." + d) for d in TIER1_DOMAINS):
        return 1
    if any(host == d or host.endswith("." + d) for d in TIER2_DOMAINS):
        return 2
    return 3
