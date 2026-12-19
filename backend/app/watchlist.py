"""Live watchlist: all NIFTY 50 stocks, of which at most MAX_ACTIVE are monitored at once.

The owner picks which ones on the dashboard's Settings page. DEFAULT_WATCHLIST is the starting
selection; NIFTY50_EXTRA start paused. Rows are only inserted if missing, so choices persist.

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


MAX_ACTIVE = 15  # monitored stocks at once: keeps the per-run LLM token budget fixed

# The other 35 NIFTY 50 stocks (Dec 2026), available to monitor; they start paused.
NIFTY50_EXTRA: list[dict[str, Any]] = [
    {"symbol": "ADANIPORTS", "name": "Adani Ports and Special Economic Zone Ltd",
     "aliases": ["Adani Ports", "APSEZ"], "must_match": ["Adani Ports", "APSEZ"]},
    {"symbol": "APOLLOHOSP", "name": "Apollo Hospitals Enterprise Ltd",
     "aliases": ["Apollo Hospitals"], "must_match": ["Apollo Hospitals"]},
    {"symbol": "ASIANPAINT", "name": "Asian Paints Ltd", "aliases": ["Asian Paints"], "must_match": ["Asian Paints"]},
    {"symbol": "AXISBANK", "name": "Axis Bank Ltd", "aliases": ["Axis Bank"], "must_match": ["Axis Bank"]},
    {"symbol": "BAJAJ-AUTO", "name": "Bajaj Auto Ltd", "aliases": ["Bajaj Auto"], "must_match": ["Bajaj Auto"]},
    {"symbol": "BAJFINANCE", "name": "Bajaj Finance Ltd", "aliases": ["Bajaj Finance"], "must_match": ["Bajaj Finance"]},
    {"symbol": "BAJAJFINSV", "name": "Bajaj Finserv Ltd", "aliases": ["Bajaj Finserv"], "must_match": ["Bajaj Finserv"]},
    {"symbol": "BEL", "name": "Bharat Electronics Ltd",
     "aliases": ["Bharat Electronics"], "must_match": ["Bharat Electronics"]},
    {"symbol": "CIPLA", "name": "Cipla Ltd", "aliases": ["Cipla"], "must_match": ["Cipla"]},
    {"symbol": "COALINDIA", "name": "Coal India Ltd", "aliases": ["Coal India"], "must_match": ["Coal India"]},
    {"symbol": "DRREDDY", "name": "Dr. Reddy's Laboratories Ltd",
     "aliases": ["Dr Reddy's", "Dr Reddys"], "must_match": ["Reddy"]},
    {"symbol": "EICHERMOT", "name": "Eicher Motors Ltd",
     "aliases": ["Eicher Motors", "Royal Enfield"], "must_match": ["Eicher", "Royal Enfield"]},
    {"symbol": "GRASIM", "name": "Grasim Industries Ltd", "aliases": ["Grasim"], "must_match": ["Grasim"]},
    {"symbol": "HCLTECH", "name": "HCL Technologies Ltd",
     "aliases": ["HCL Technologies", "HCLTech"], "must_match": ["HCL"]},
    {"symbol": "HDFCLIFE", "name": "HDFC Life Insurance Company Ltd",
     "aliases": ["HDFC Life"], "must_match": ["HDFC Life"]},
    {"symbol": "HINDALCO", "name": "Hindalco Industries Ltd", "aliases": ["Hindalco"], "must_match": ["Hindalco"]},
    {"symbol": "HINDUNILVR", "name": "Hindustan Unilever Ltd",
     "aliases": ["Hindustan Unilever", "HUL"], "must_match": ["Hindustan Unilever", "HUL"]},
    {"symbol": "INDIGO", "name": "InterGlobe Aviation Ltd",
     "aliases": ["InterGlobe Aviation", "IndiGo"], "must_match": ["IndiGo", "InterGlobe"]},
    {"symbol": "JIOFIN", "name": "Jio Financial Services Ltd",
     "aliases": ["Jio Financial"], "must_match": ["Jio Financial"]},
    {"symbol": "JSWSTEEL", "name": "JSW Steel Ltd", "aliases": ["JSW Steel"], "must_match": ["JSW Steel"]},
    {"symbol": "KOTAKBANK", "name": "Kotak Mahindra Bank Ltd",
     "aliases": ["Kotak Mahindra Bank", "Kotak Bank"], "must_match": ["Kotak"]},
    {"symbol": "M&M", "name": "Mahindra & Mahindra Ltd",
     "aliases": ["Mahindra & Mahindra", "M&M"], "must_match": ["Mahindra", "M&M"]},
    {"symbol": "MAXHEALTH", "name": "Max Healthcare Institute Ltd",
     "aliases": ["Max Healthcare"], "must_match": ["Max Healthcare"]},
    {"symbol": "NESTLEIND", "name": "Nestle India Ltd", "aliases": ["Nestle India"], "must_match": ["Nestle"]},
    {"symbol": "ONGC", "name": "Oil and Natural Gas Corporation Ltd", "aliases": ["ONGC"], "must_match": ["ONGC"]},
    {"symbol": "POWERGRID", "name": "Power Grid Corporation of India Ltd",
     "aliases": ["Power Grid"], "must_match": ["Power Grid"]},
    {"symbol": "SBILIFE", "name": "SBI Life Insurance Company Ltd", "aliases": ["SBI Life"], "must_match": ["SBI Life"]},
    {"symbol": "SHRIRAMFIN", "name": "Shriram Finance Ltd",
     "aliases": ["Shriram Finance"], "must_match": ["Shriram Finance"]},
    {"symbol": "TATACONSUM", "name": "Tata Consumer Products Ltd",
     "aliases": ["Tata Consumer"], "must_match": ["Tata Consumer"]},
    {"symbol": "TATASTEEL", "name": "Tata Steel Ltd", "aliases": ["Tata Steel"], "must_match": ["Tata Steel"]},
    {"symbol": "TECHM", "name": "Tech Mahindra Ltd", "aliases": ["Tech Mahindra"], "must_match": ["Tech Mahindra"]},
    {"symbol": "TITAN", "name": "Titan Company Ltd", "aliases": ["Titan Company"], "must_match": ["Titan"]},
    {"symbol": "TRENT", "name": "Trent Ltd", "aliases": ["Trent Ltd", "Westside", "Zudio"],
     "must_match": ["Trent", "Zudio", "Westside"]},
    {"symbol": "ULTRACEMCO", "name": "UltraTech Cement Ltd", "aliases": ["UltraTech Cement"], "must_match": ["UltraTech"]},
    {"symbol": "WIPRO", "name": "Wipro Ltd", "aliases": ["Wipro"], "must_match": ["Wipro"]},
]


def live_watchlist_rows() -> list[dict[str, Any]]:
    """Watchlist rows ready for insert, with yfinance `.NS` symbols: the default 15 on, the rest paused."""
    base = {"is_demo": False, "kind": "equity"}
    return ([{**r, **base, "yf_symbol": f"{r['symbol']}.NS", "active": True} for r in DEFAULT_WATCHLIST]
            + [{**r, **base, "yf_symbol": f"{r['symbol']}.NS", "active": False} for r in NIFTY50_EXTRA])


# Market series loaded alongside the watchlist but never analysed (kind="index").
INDEX_ROWS: list[dict[str, Any]] = [
    {"symbol": "INDIAVIX", "name": "India VIX", "yf_symbol": "^INDIAVIX", "aliases": [],
     "must_match": [], "active": True, "is_demo": False, "kind": "index"},
]
