"""Google News RSS, one query per ticker built from its aliases (DESIGN §4).

Titles arrive as "Headline - Outlet"; the outlet suffix is removed and the outlet's own URL sets
the source tier. Only headlines containing a must-match word are kept (F14). The feed's terms
allow personal, non-commercial reading, which is how MarketPulse uses it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

import feedparser

from app.etl.relevance import is_relevant, source_tier
from app.timeutil import parse_rss_date

BASE = "https://news.google.com/rss/search"
LOOKBACK = "2d"


def feed_url(aliases: list[str], lookback: str = LOOKBACK) -> str:
    q = " OR ".join(f'"{a}"' for a in aliases) + f" when:{lookback}"
    return f"{BASE}?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"


def parse_feed(xml: bytes | str, ticker: str, must_match: list[str]) -> tuple[list[dict[str, Any]], int]:
    """Relevant news rows for one ticker, plus the count of items dropped by the filter."""
    feed = feedparser.parse(xml)
    rows: list[dict[str, Any]] = []
    dropped = 0
    for e in feed.entries:
        src = e.get("source") or {}
        outlet = src.get("title") or ""
        title = e.get("title", "").strip()
        if outlet and title.endswith(f" - {outlet}"):
            title = title[: -len(outlet) - 3].strip()
        if not title or not is_relevant(title, must_match):
            dropped += 1
            continue
        when = e.get("published_parsed") or e.get("published")
        published: datetime | None = parse_rss_date(when) if when else None
        rows.append({
            "ticker": ticker, "url": e.get("link", ""), "title": title, "summary": None,
            "source": outlet or "unknown", "tier": source_tier(src.get("href") or ""),
            "published_at": published,
        })
    return rows, dropped
