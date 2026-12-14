"""Known price-adjusting corporate actions that predate the NSE RSS window.

The NSE announcements feed only carries recent items, so a backfill from 2019 cannot learn about
older demergers from it. Yahoo does not adjust its history for these, which shows up as a
mechanical drop; DQ-7 needs the record to flag the day as an ex-date instead of quarantining it.
Only add entries checked against an exchange source.
"""

from __future__ import annotations

from datetime import date
from typing import Any

KNOWN_ACTIONS: list[dict[str, Any]] = [
    {
        "ticker": "TMPV",
        "event_hint": "demerger",
        "ex_date": date(2025, 10, 14),
        "subject": "Demerger of the commercial vehicles business (TMCV); TATAMOTORS renamed TMPV",
        "url": "https://www.nseindia.com/companies-listing/corporate-filings-actions?symbol=TMPV",
    },
]


# Earlier NSE symbols of watchlist tickers. The exchange's bhavcopy for old dates uses these, so
# DQ-7 confirmation and DQ-8 look them up too (Tata Motors -> TMPV, Oct 2025; Zomato -> Eternal,
# Mar 2025).
FORMER_SYMBOLS: dict[str, tuple[str, ...]] = {
    "TMPV": ("TATAMOTORS",),
    "ETERNAL": ("ZOMATO",),
}


def bhav_row(bhav: dict[str, dict[str, Any]] | None, symbol: str) -> dict[str, Any] | None:
    """The bhavcopy row for `symbol`, trying its former symbols if the current one is absent."""
    if not bhav:
        return None
    for sym in (symbol, *FORMER_SYMBOLS.get(symbol, ())):
        if sym in bhav:
            return bhav[sym]
    return None
