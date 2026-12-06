"""Default live watchlist (BUILD_SPEC seed data). Editable later from the dashboard.

`must_match` words must appear in a headline for it to count (F14). TMPV is the old Tata Motors
(renamed 24 Oct 2025); its history around the demerger is checked by DQ-7 in Phase 2.
"""

from __future__ import annotations

from typing import Any

DEFAULT_WATCHLIST: list[dict[str, Any]] = [
    {"symbol": "ADANIENT", "name": "Adani Enterprises Ltd",
     "aliases": ["Adani Enterprises", "Adani Ent"], "must_match": ["Adani Enterprises", "Adani Ent"]},
    {"symbol": "HDFCBANK", "name": "HDFC Bank Ltd",
     "aliases": ["HDFC Bank"], "must_match": ["HDFC Bank"]},
    {"symbol": "TMPV", "name": "Tata Motors Passenger Vehicles Ltd",
     "aliases": ["Tata Motors Passenger Vehicles", "Tata Motors", "TMPV", "JLR"],
     "must_match": ["Tata Motors", "TMPV", "JLR", "Jaguar Land Rover"]},
    {"symbol": "ETERNAL", "name": "Eternal Ltd",
     "aliases": ["Eternal Ltd", "Zomato", "Blinkit"], "must_match": ["Eternal", "Zomato"]},
    {"symbol": "RELIANCE", "name": "Reliance Industries Ltd",
     "aliases": ["Reliance Industries", "RIL"], "must_match": ["Reliance Industries", "RIL"]},
    {"symbol": "TCS", "name": "Tata Consultancy Services Ltd",
     "aliases": ["Tata Consultancy Services", "TCS"], "must_match": ["TCS", "Tata Consultancy"]},
    {"symbol": "INFY", "name": "Infosys Ltd", "aliases": ["Infosys"], "must_match": ["Infosys"]},
    {"symbol": "ICICIBANK", "name": "ICICI Bank Ltd",
     "aliases": ["ICICI Bank"], "must_match": ["ICICI Bank"]},
    {"symbol": "SBIN", "name": "State Bank of India",
     "aliases": ["State Bank of India", "SBI"], "must_match": ["State Bank of India", "SBI"]},
    {"symbol": "BHARTIARTL", "name": "Bharti Airtel Ltd",
     "aliases": ["Bharti Airtel", "Airtel"], "must_match": ["Bharti Airtel", "Airtel"]},
    {"symbol": "ITC", "name": "ITC Ltd", "aliases": ["ITC Ltd", "ITC"], "must_match": ["ITC"]},
    {"symbol": "LT", "name": "Larsen & Toubro Ltd",
     "aliases": ["Larsen & Toubro", "L&T"], "must_match": ["Larsen", "L&T"]},
    {"symbol": "SUNPHARMA", "name": "Sun Pharmaceutical Industries Ltd",
     "aliases": ["Sun Pharma", "Sun Pharmaceutical"], "must_match": ["Sun Pharma"]},
    {"symbol": "MARUTI", "name": "Maruti Suzuki India Ltd",
     "aliases": ["Maruti Suzuki", "Maruti"], "must_match": ["Maruti"]},
    {"symbol": "NTPC", "name": "NTPC Ltd", "aliases": ["NTPC"], "must_match": ["NTPC"]},
]


def live_watchlist_rows() -> list[dict[str, Any]]:
    """Watchlist rows ready for upsert, with yfinance `.NS` symbols."""
    return [{**r, "yf_symbol": f"{r['symbol']}.NS", "active": True, "is_demo": False,
             "kind": "equity"} for r in DEFAULT_WATCHLIST]


# Market series loaded alongside the watchlist but never analysed (kind="index").
INDEX_ROWS: list[dict[str, Any]] = [
    {"symbol": "INDIAVIX", "name": "India VIX", "yf_symbol": "^INDIAVIX", "aliases": [],
     "must_match": [], "active": True, "is_demo": False, "kind": "index"},
]
