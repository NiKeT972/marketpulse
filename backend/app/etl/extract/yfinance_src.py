"""Daily OHLCV from Yahoo Finance through `yfinance`: one batched download per run (DESIGN §4A).

`yfinance` is an unofficial client, so the download is retried with backoff and an empty result
counts as a failure. `Close` is split-adjusted; `Adj Close` is also dividend-adjusted. Neither is
adjusted for demergers, which DQ-7 handles.
"""

from __future__ import annotations

import io
import logging
import math
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pandas as pd

log = logging.getLogger(__name__)

Downloader = Callable[..., pd.DataFrame]


def _default_downloader(**kw: Any) -> pd.DataFrame:
    import yfinance as yf  # imported lazily so tests never touch it

    return yf.download(**kw)


def download(
    yf_symbols: list[str],
    start: date,
    end: date,
    *,
    retries: int = 3,
    backoff_s: float = 5.0,
    downloader: Downloader = _default_downloader,
    sleep: Callable[[float], None] = time.sleep,
) -> pd.DataFrame:
    """Batched download for [start, end] (inclusive). Raises RuntimeError if every try is empty."""
    last = "empty result"
    for i in range(retries):
        try:
            df = downloader(tickers=yf_symbols, start=start.isoformat(),
                            end=(end + timedelta(days=1)).isoformat(), auto_adjust=False,
                            actions=False, group_by="ticker", progress=False, threads=True)
            if df is not None and not df.dropna(how="all").empty:
                return df
        except Exception as exc:  # noqa: BLE001 - yfinance raises many types
            last = f"{type(exc).__name__}: {exc}"
        log.warning("yfinance download failed (%s), attempt %d/%d", last, i + 1, retries)
        if i < retries - 1:
            sleep(backoff_s * (2**i))
    raise RuntimeError(f"yfinance returned no data for {len(yf_symbols)} symbols: {last}")


def read_recorded(path_or_text: str) -> pd.DataFrame:
    """Load a frame saved with `DataFrame.to_csv()` (two header rows), as used in test fixtures."""
    src = io.StringIO(path_or_text) if "\n" in path_or_text else path_or_text
    df = pd.read_csv(src, header=[0, 1], index_col=0, skiprows=[2])
    df.index = pd.to_datetime(df.index)
    return df


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def frame_to_bars(df: pd.DataFrame, symbol_map: dict[str, str]) -> list[dict[str, Any]]:
    """Rows for price_bars from a batched frame. `symbol_map` maps yfinance symbol -> our symbol.

    Rows with no close at all are skipped (that symbol simply has no bar that day, caught by DQ-1).
    """
    rows: list[dict[str, Any]] = []
    multi = isinstance(df.columns, pd.MultiIndex)
    for yf_sym, sym in symbol_map.items():
        if multi:
            if yf_sym not in df.columns.get_level_values(0):
                continue
            sub = df[yf_sym]
        else:
            sub = df
        for ts, r in sub.iterrows():
            close = _num(r.get("Close"))
            if close is None:
                continue
            vol = _num(r.get("Volume"))
            adj = _num(r.get("Adj Close"))
            rows.append({
                "ticker": sym, "day": pd.Timestamp(ts).date(),
                "open": _num(r.get("Open")), "high": _num(r.get("High")),
                "low": _num(r.get("Low")), "close": close,
                "adj_close": adj if adj is not None else close,
                "volume": int(vol) if vol is not None else 0, "source": "yfinance",
            })
    return rows
