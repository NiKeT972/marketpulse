"""NSE daily bhavcopy (end-of-day prices for every listed security).

Used post-close as a cross-check of the Yahoo close (DQ-8), and on any date with a >15% jump to
tell a real move from a bad bar (DQ-7). NSE switched to the UDiFF file format on 8 Jul 2024;
older dates use the legacy archive. Both are parsed into the same shape.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date
from typing import Any

from app.etl.extract.http import get_bytes

UDIFF_FROM = date(2024, 7, 8)
UDIFF_URL = ("https://nsearchives.nseindia.com/content/cm/"
             "BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip")
LEGACY_URL = ("https://nsearchives.nseindia.com/content/historical/EQUITIES/"
              "{d:%Y}/{mon}/cm{d:%d}{mon}{d:%Y}bhav.csv.zip")
SERIES = {"EQ", "BE", "BZ"}


def urls_for(day: date) -> list[str]:
    """Candidate URLs, most likely first."""
    legacy = LEGACY_URL.format(d=day, mon=day.strftime("%b").upper())
    udiff = UDIFF_URL.format(d=day)
    return [udiff, legacy] if day >= UDIFF_FROM else [legacy, udiff]


def parse_csv(text: str) -> dict[str, dict[str, Any]]:
    """symbol -> {open, high, low, close, volume, prev_close} for equity series, either format.

    Prices are as traded that day. Yahoo restates history for later splits and bonuses, so compare
    returns (close / prev_close), not price levels, when checking an old date.
    """
    out: dict[str, dict[str, Any]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if "TckrSymb" in r:  # UDiFF
            sym, series = r["TckrSymb"], r.get("SctySrs", "")
            vals = (r["OpnPric"], r["HghPric"], r["LwPric"], r["ClsPric"], r["TtlTradgVol"],
                    r.get("PrvsClsgPric", ""))
        else:  # legacy
            sym, series = r.get("SYMBOL", ""), r.get("SERIES", "")
            vals = (r["OPEN"], r["HIGH"], r["LOW"], r["CLOSE"], r["TOTTRDQTY"],
                    r.get("PREVCLOSE", ""))
        if series not in SERIES or not sym:
            continue
        o, h, lo, c, v, pc = vals
        out[sym] = {"open": float(o), "high": float(h), "low": float(lo), "close": float(c),
                    "volume": int(float(v or 0)), "prev_close": float(pc) if pc else None}
    return out


def unzip_csv(blob: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        return z.read(name).decode("utf-8", errors="replace")


def fetch(day: date) -> tuple[dict[str, dict[str, Any]], str] | None:
    """Bhavcopy for `day` and the URL it came from, or None if NSE has no file for that day."""
    for url in urls_for(day):
        blob = get_bytes(url, not_found_ok=True)
        if blob:
            return parse_csv(unzip_csv(blob)), url
    return None
