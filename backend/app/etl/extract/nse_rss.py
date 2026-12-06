"""NSE corporate announcements from the official RSS feed (all companies), matched to the
watchlist by company name and configured aliases (DESIGN §4, §9.3).

The feed is empty outside market days, so the parser is tolerant: the company name may be in
the title or the description, and dates may be RFC 822 or NSE's "05-Dec-2026 18:30:00" (IST).
Unmatched items that look close to a watchlist company are reported for DQ-11.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import feedparser

from app.etl.events import classify_event, parse_ex_date
from app.etl.relevance import is_relevant
from app.timeutil import localize, parse_rss_date

FEED_URL = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
_SUFFIX = re.compile(r"\b(the|limited|ltd|ltd\.|pvt|private|india)\b", re.I)
_PUNCT = re.compile(r"[^a-z0-9& ]+")


def norm_name(name: str) -> str:
    """Normalise a company name for matching: lower case, no punctuation or Ltd/Limited."""
    n = _PUNCT.sub(" ", (name or "").lower())
    return " ".join(_SUFFIX.sub(" ", n).split())


@dataclass
class WatchItem:
    symbol: str
    name: str
    aliases: list[str]
    must_match: list[str]
    yf_symbol: str | None = None
    kind: str = "equity"


@dataclass
class FilingsParse:
    rows: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0
    unmatched_near: list[str] = field(default_factory=list)  # for DQ-11 alias fixes


def parse_nse_date(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return parse_rss_date(value)
    except (TypeError, ValueError):
        pass
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return localize(datetime.strptime(value, fmt), "Asia/Kolkata")
        except ValueError:
            continue
    return None


def match_ticker(text: str, watch: list[WatchItem]) -> str | None:
    """The watchlist symbol an announcement belongs to, by normalised name, symbol or alias."""
    n = norm_name(text)
    for w in watch:
        names = {norm_name(w.name), *(norm_name(a) for a in w.aliases)}
        if n in names or any(nm and re.search(rf"\b{re.escape(nm)}\b", n) for nm in names):
            return w.symbol
        if re.search(rf"\b{re.escape(w.symbol)}\b", text or ""):
            return w.symbol
    return None


def parse_feed(xml: bytes | str, watch: list[WatchItem]) -> FilingsParse:
    feed = feedparser.parse(xml)
    out = FilingsParse(total=len(feed.entries))
    first_words = {norm_name(w.name).split()[0] for w in watch if norm_name(w.name)}
    for e in feed.entries:
        title, desc = e.get("title", "").strip(), e.get("summary", "").strip()
        sym = match_ticker(title, watch) or match_ticker(desc.split(" - ")[0], watch)
        if sym is None:
            if norm_name(title).split()[:1] and norm_name(title).split()[0] in first_words:
                out.unmatched_near.append(title)
            continue
        text = f"{title} {desc}"
        hint = classify_event(desc) or classify_event(title)
        out.rows.append({
            "ticker": sym, "url": e.get("link", ""),
            "published_at": parse_nse_date(e.get("published", "")),
            "subject": desc[:500] or title, "details": desc or None, "event_hint": hint,
            "ex_date": parse_ex_date(text), "source": "nse_rss",
        })
    return out


def must_match_hit(title: str, watch: list[WatchItem]) -> str | None:
    """Fallback used by tests and DQ-11 diagnostics: a must-match word in the title."""
    for w in watch:
        if is_relevant(title, w.must_match):
            return w.symbol
    return None
