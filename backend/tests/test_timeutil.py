"""F13: UTC-aware storage, IST display, no naive datetimes."""

import time
from datetime import datetime, timezone

import pytest

from app.db.models import Base, UTCDateTime
from app.timeutil import ensure_aware, fmt_ist, localize, parse_rss_date, to_ist


def test_naive_datetimes_are_rejected():
    with pytest.raises(ValueError):
        ensure_aware(datetime(2026, 12, 3, 10, 0))


def test_rss_gmt_and_nse_ist_land_on_the_same_instant():
    rss = parse_rss_date("Thu, 03 Dec 2026 05:30:00 GMT")
    nse = localize(datetime(2026, 12, 3, 11, 0), "Asia/Kolkata")
    assert rss == nse
    assert rss.tzinfo is not None and rss.utcoffset().total_seconds() == 0


def test_rss_struct_time_is_utc():
    st = time.strptime("2026-12-03 05:30:00", "%Y-%m-%d %H:%M:%S")
    assert parse_rss_date(st) == datetime(2026, 12, 3, 5, 30, tzinfo=timezone.utc)


def test_display_is_ist():
    dt = datetime(2026, 12, 3, 11, 17, tzinfo=timezone.utc)
    assert to_ist(dt).hour == 16 and to_ist(dt).minute == 47
    assert fmt_ist(dt) == "03 Dec 16:47 IST"


def test_column_type_refuses_naive_values():
    col = UTCDateTime()
    with pytest.raises(ValueError):
        col.process_bind_param(datetime(2026, 12, 3, 10, 0), None)
    aware = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
    assert col.process_bind_param(aware, None) == aware


def test_every_timestamp_column_is_timezone_aware():
    for table in Base.metadata.tables.values():
        for c in table.columns:
            if "DateTime" in type(c.type).__name__ or isinstance(c.type, UTCDateTime):
                assert isinstance(c.type, UTCDateTime), f"{table.name}.{c.name} is not UTCDateTime"
