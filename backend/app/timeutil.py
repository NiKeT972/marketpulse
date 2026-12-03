"""Timezone helpers (fault F13). Storage is UTC-aware; display is IST; naive values are rejected."""

from __future__ import annotations

import calendar as _cal
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

UTC = timezone.utc
IST = ZoneInfo("Asia/Kolkata")


def utcnow() -> datetime:
    """The current time as an aware UTC datetime."""
    return datetime.now(UTC)


def ensure_aware(dt: datetime) -> datetime:
    """Return `dt` in UTC, raising on a naive datetime."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"naive datetime {dt!r}; all timestamps must be timezone-aware")
    return dt.astimezone(UTC)


def localize(dt: datetime, source_tz: str) -> datetime:
    """Attach `source_tz` to a naive datetime from a known source (e.g. NSE in IST), return UTC."""
    if dt.tzinfo is not None:
        return ensure_aware(dt)
    return dt.replace(tzinfo=ZoneInfo(source_tz)).astimezone(UTC)


def parse_rss_date(value: str | time.struct_time) -> datetime:
    """Parse an RSS date (RFC 822 string, or feedparser's UTC struct_time) to aware UTC."""
    if isinstance(value, time.struct_time):
        return datetime.fromtimestamp(_cal.timegm(value), UTC)
    dt = parsedate_to_datetime(value)
    if dt.tzinfo is None:  # RFC 822 "-0000" means UTC with unknown origin
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_ist(dt: datetime) -> datetime:
    """Convert an aware datetime to IST for display."""
    return ensure_aware(dt).astimezone(IST)


def fmt_ist(dt: datetime) -> str:
    """Format an aware datetime for display, e.g. '11 Nov 16:47 IST'."""
    return to_ist(dt).strftime("%d %b %H:%M IST")
