"""Idempotent writes for the pipeline: upserts that only touch rows whose values changed, the
quarantine, raw payloads, DQ results and features. Running the same day twice changes nothing."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import DqResult, FeatureDaily, PriceBar, Quarantine, RawPayload
from app.etl.checks import CheckResult
from app.timeutil import utcnow

RAW_RETENTION = timedelta(days=30)
BAR_FIELDS = ("open", "high", "low", "close", "adj_close", "volume", "source")
FEATURE_FIELDS = ("log_ret", "sq_ret", "parkinson_var", "rv_5", "rv_22", "india_vix", "is_ex_date")


FLOAT_FIELDS = {"open", "high", "low", "close", "adj_close", "log_ret", "sq_ret", "parkinson_var",
                "rv_5", "rv_22", "india_vix"}
REL_TOL = 1e-6  # Yahoo's float32 adj_close jitters ~1e-7 between downloads; that is not a change


def _changed(table: Any, excluded: Any, fields: Sequence[str]) -> Any:
    """SQL condition: some field really changed (null-safe; floats beyond a relative tolerance)."""
    conds = []
    for f in fields:
        old, new = getattr(table, f), getattr(excluded, f)
        if f in FLOAT_FIELDS:
            conds.append(or_(
                and_(old.is_(None), new.is_not(None)), and_(old.is_not(None), new.is_(None)),
                func.abs(old - new) > REL_TOL * func.greatest(func.abs(old), func.abs(new), 1e-9)))
        else:
            conds.append(old.is_distinct_from(new))
    return or_(*conds)


def upsert_bars(s: Session, rows: Sequence[dict[str, Any]], chunk: int = 2000) -> tuple[int, int]:
    """Insert new bars; update a bar only if a value changed (e.g. Yahoo restated adj_close after a
    dividend). Returns (inserted, updated)."""
    ins = upd = 0
    now = utcnow()
    for i in range(0, len(rows), chunk):
        part = [{**{k: r[k] for k in ("ticker", "day", *BAR_FIELDS)}, "ingested_at": now}
                for r in rows[i:i + chunk]]
        stmt = insert(PriceBar).values(part)
        stmt = stmt.on_conflict_do_update(
            index_elements=[PriceBar.ticker, PriceBar.day],
            set_={**{f: stmt.excluded[f] for f in BAR_FIELDS}, "ingested_at": stmt.excluded.ingested_at},
            where=_changed(PriceBar, stmt.excluded, BAR_FIELDS),
        ).returning(literal_column("(xmax = 0)"))
        for (inserted,) in s.execute(stmt):
            ins, upd = (ins + 1, upd) if inserted else (ins, upd + 1)
    return ins, upd


def upsert_features(s: Session, rows: Sequence[dict[str, Any]], chunk: int = 2000) -> tuple[int, int]:
    ins = upd = 0
    for i in range(0, len(rows), chunk):
        stmt = insert(FeatureDaily).values(list(rows[i:i + chunk]))
        stmt = stmt.on_conflict_do_update(
            index_elements=[FeatureDaily.ticker, FeatureDaily.day],
            set_={f: stmt.excluded[f] for f in FEATURE_FIELDS},
            where=_changed(FeatureDaily, stmt.excluded, FEATURE_FIELDS),
        ).returning(literal_column("(xmax = 0)"))
        for (inserted,) in s.execute(stmt):
            ins, upd = (ins + 1, upd) if inserted else (ins, upd + 1)
    return ins, upd


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(row, default=str))


def quarantine(
    s: Session, etl_run_id: str, source: str, natural_key: str, check_id: str, reason: str,
    row: dict[str, Any],
) -> None:
    s.execute(insert(Quarantine).values(
        etl_run_id=etl_run_id, source=source, natural_key=natural_key, check_id=check_id,
        reason=reason, row=_jsonable(row), created_at=utcnow(),
    ).on_conflict_do_nothing(constraint="uq_quarantine"))


def save_raw(s: Session, etl_run_id: str, source: str, payload: str, url: str | None = None,
             fetched_at: datetime | None = None) -> None:
    ts = fetched_at or utcnow()
    while s.get(RawPayload, (source, ts)) is not None:  # same source twice in one microsecond
        ts += timedelta(microseconds=1)
    s.add(RawPayload(source=source, fetched_at=ts, etl_run_id=etl_run_id, url=url, payload=payload))
    s.flush()


def purge_raw(s: Session, now: datetime | None = None) -> int:
    cutoff = (now or utcnow()) - RAW_RETENTION
    res = s.execute(delete(RawPayload).where(RawPayload.fetched_at < cutoff))
    return res.rowcount or 0


def save_dq(s: Session, etl_run_id: str, results: Iterable[CheckResult]) -> int:
    n = 0
    for r in results:
        stmt = insert(DqResult).values(etl_run_id=etl_run_id, check_id=r.check_id, ticker=r.ticker,
                                       level=r.level, passed=r.passed, detail=_jsonable(r.detail))
        s.execute(stmt.on_conflict_do_update(
            index_elements=[DqResult.etl_run_id, DqResult.check_id, DqResult.ticker],
            set_={"level": stmt.excluded.level, "passed": stmt.excluded.passed,
                  "detail": stmt.excluded.detail}))
        n += 1
    return n


def bars_for(s: Session, ticker: str, start: date | None = None, end: date | None = None) -> list[dict[str, Any]]:
    q = select(PriceBar).where(PriceBar.ticker == ticker)
    if start:
        q = q.where(PriceBar.day >= start)
    if end:
        q = q.where(PriceBar.day <= end)
    return [{"day": b.day, "open": b.open, "high": b.high, "low": b.low, "close": b.close,
             "adj_close": b.adj_close, "volume": b.volume}
            for b in s.scalars(q.order_by(PriceBar.day))]
