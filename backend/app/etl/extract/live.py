"""The extractor interface the pipeline uses, and its live implementation.

Every method returns its rows plus the raw payloads to keep in `raw_payloads`. The demo extractor
in app/demo/fixtures.py implements the same interface with fictional data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from app.etl.extract import bhavcopy, google_news, nse_rss, yfinance_src
from app.etl.extract.http import get_bytes
from app.etl.extract.nse_rss import FilingsParse, WatchItem


@dataclass
class Raw:
    source: str
    payload: str
    url: str | None = None


class Extractor(Protocol):
    name: str

    def prices(self, symbols: dict[str, str], start: date, end: date) -> tuple[list[dict[str, Any]], list[Raw]]: ...

    def news(self, item: WatchItem) -> tuple[list[dict[str, Any]], int, list[Raw]]: ...

    def filings(self, watch: list[WatchItem]) -> tuple[FilingsParse, list[Raw]]: ...

    def bhavcopy(self, day: date) -> tuple[dict[str, dict[str, Any]] | None, list[Raw]]: ...


class LiveExtractor:
    """Yahoo Finance (yfinance), Google News RSS, NSE announcements RSS and NSE bhavcopy."""

    name = "live"

    def prices(self, symbols: dict[str, str], start: date, end: date) -> tuple[list[dict[str, Any]], list[Raw]]:
        df = yfinance_src.download(list(symbols), start, end)
        return yfinance_src.frame_to_bars(df, symbols), [Raw("yfinance", df.to_csv())]

    def news(self, item: WatchItem) -> tuple[list[dict[str, Any]], int, list[Raw]]:
        url = google_news.feed_url(item.aliases or [item.name])
        xml = get_bytes(url) or b""
        rows, dropped = google_news.parse_feed(xml, item.symbol, item.must_match)
        return rows, dropped, [Raw(f"google_news:{item.symbol}", xml.decode("utf-8", "replace"), url)]

    def filings(self, watch: list[WatchItem]) -> tuple[FilingsParse, list[Raw]]:
        xml = get_bytes(nse_rss.FEED_URL) or b""
        return nse_rss.parse_feed(xml, watch), [Raw("nse_rss", xml.decode("utf-8", "replace"),
                                                    nse_rss.FEED_URL)]

    def bhavcopy(self, day: date) -> tuple[dict[str, dict[str, Any]] | None, list[Raw]]:
        got = bhavcopy.fetch(day)
        if got is None:
            return None, []
        data, url = got
        return data, [Raw(f"bhavcopy:{day.isoformat()}", json.dumps({"rows": len(data)}), url)]
