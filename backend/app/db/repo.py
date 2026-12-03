"""Database reads and idempotent writes used by ingestion, the graph and the API."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.quant import Bar
from app.agents.schemas import Finding, Verdict
from app.db.models import (
    AlertLog,
    Filing,
    FindingRow,
    NewsItem,
    PriceBar,
    Run,
    VerdictRow,
    Watchlist,
)
from app.timeutil import ensure_aware, utcnow

# Runs whose analysis counts for novelty: items they saw are not re-analysed (F8).
ANALYSED_STATUSES = ("done", "paused", "expired")
EX_DATE_EVENTS = ("split", "bonus", "dividend", "demerger")


def url_hash(url: str) -> str:
    return hashlib.sha256(url.strip().encode()).hexdigest()


# --- watchlist -------------------------------------------------------------------------------


def upsert_watchlist(s: Session, rows: Iterable[dict[str, Any]]) -> None:
    for r in rows:
        stmt = insert(Watchlist).values(**r)
        s.execute(stmt.on_conflict_do_update(
            index_elements=[Watchlist.symbol],
            set_={k: stmt.excluded[k] for k in r if k != "symbol"},
        ))


def active_tickers(s: Session, demo: bool) -> list[Watchlist]:
    q = select(Watchlist).where(Watchlist.active.is_(True), Watchlist.is_demo.is_(demo))
    return list(s.scalars(q.order_by(Watchlist.symbol)))


# --- ingestion (idempotent) ------------------------------------------------------------------


def insert_price_bars(s: Session, rows: Sequence[dict[str, Any]]) -> int:
    """Insert bars keyed by (ticker, day); existing bars are left unchanged."""
    if not rows:
        return 0
    now = utcnow()
    res = s.execute(
        insert(PriceBar).values([{**r, "ingested_at": now} for r in rows])
        .on_conflict_do_nothing(index_elements=[PriceBar.ticker, PriceBar.day])
        .returning(PriceBar.day)
    )
    return len(res.all())


def insert_news(s: Session, rows: Sequence[dict[str, Any]], run_id: str) -> int:
    """Insert headlines keyed by URL hash. A known URL keeps its original first_seen_run (F8)."""
    if not rows:
        return 0
    now = utcnow()
    values = [{**r, "url_hash": url_hash(r["url"]), "published_at": ensure_aware(r["published_at"]),
               "first_seen_run": run_id, "first_seen_at": now} for r in rows]
    res = s.execute(insert(NewsItem).values(values).on_conflict_do_nothing(
        index_elements=[NewsItem.url_hash]).returning(NewsItem.url_hash))
    return len(res.all())


def insert_filings(s: Session, rows: Sequence[dict[str, Any]], run_id: str) -> int:
    """Insert filings keyed by (ticker, url, published_at); known ones keep first_seen_run."""
    if not rows:
        return 0
    now = utcnow()
    values = [{**r, "published_at": ensure_aware(r["published_at"]), "first_seen_run": run_id,
               "first_seen_at": now} for r in rows]
    res = s.execute(insert(Filing).values(values).on_conflict_do_nothing(
        constraint="uq_filings_natural").returning(Filing.id))
    return len(res.all())


# --- runs ------------------------------------------------------------------------------------


def create_run(s: Session, **fields: Any) -> Run:
    run = Run(**fields)
    s.add(run)
    s.flush()
    return run


def update_run(s: Session, run_id: str, **fields: Any) -> None:
    run = s.get(Run, run_id)
    if run is None:
        raise KeyError(run_id)
    for k, v in fields.items():
        setattr(run, k, v)


def novelty_cutoff(s: Session, run: Run) -> datetime | None:
    """Start time of the previous analysed run in the same mode (None if there is none)."""
    q = (select(func.max(Run.started_at))
         .where(Run.mode == run.mode, Run.status.in_(ANALYSED_STATUSES),
                Run.run_id != run.run_id, Run.started_at < run.started_at))
    return s.scalar(q)


def _new_since(model: type[NewsItem] | type[Filing], ticker: str, cutoff: datetime | None) -> Any:
    q = select(model).join(Run, Run.run_id == model.first_seen_run).where(model.ticker == ticker)
    if cutoff is not None:
        q = q.where(Run.started_at > cutoff)
    return q.order_by(model.published_at)


def new_news(s: Session, ticker: str, cutoff: datetime | None) -> list[NewsItem]:
    return list(s.scalars(_new_since(NewsItem, ticker, cutoff)))


def new_filings(s: Session, ticker: str, cutoff: datetime | None) -> list[Filing]:
    return list(s.scalars(_new_since(Filing, ticker, cutoff)))


def recent_bars(s: Session, ticker: str, through: date, sessions: int = 130) -> list[Bar]:
    q = (select(PriceBar).where(PriceBar.ticker == ticker, PriceBar.day <= through)
         .order_by(PriceBar.day.desc()).limit(sessions))
    return [Bar(b.day, b.close, b.adj_close, b.volume) for b in reversed(list(s.scalars(q)))]


def ex_dates(s: Session, ticker: str, around: date, days: int = 400) -> set[date]:
    """Ex-dates from split/bonus/dividend/demerger filings (F16)."""
    q = select(Filing.ex_date).where(
        Filing.ticker == ticker, Filing.ex_date.is_not(None),
        Filing.event_hint.in_(EX_DATE_EVENTS),
        Filing.ex_date.between(around - timedelta(days=days), around + timedelta(days=7)))
    return set(s.scalars(q))


# --- findings and verdicts (persisted before the approval gate, F10) -------------------------


def save_findings(s: Session, run_id: str, findings: Iterable[Finding]) -> None:
    now = utcnow()
    for f in findings:
        row = {"run_id": run_id, "created_at": now, **f.model_dump()}
        stmt = insert(FindingRow).values(**row)
        s.execute(stmt.on_conflict_do_update(
            index_elements=[FindingRow.run_id, FindingRow.ticker, FindingRow.agent],
            set_={k: stmt.excluded[k] for k in row if k not in ("run_id", "ticker", "agent")}))


def save_verdicts(s: Session, run_id: str, verdicts: Iterable[Verdict]) -> None:
    now = utcnow()
    for v in verdicts:
        row = {"run_id": run_id, "created_at": now, **v.model_dump()}
        stmt = insert(VerdictRow).values(**row)
        s.execute(stmt.on_conflict_do_update(
            index_elements=[VerdictRow.run_id, VerdictRow.ticker],
            set_={k: stmt.excluded[k] for k in row if k not in ("run_id", "ticker")}))


def record_decisions(
    s: Session, run_id: str, decisions: dict[str, str], decided_by: str | None
) -> None:
    now = utcnow()
    for ticker, approval in decisions.items():
        row = s.get(VerdictRow, (run_id, ticker))
        if row is not None and row.approval == "pending":
            row.approval, row.decided_by, row.decided_at = approval, decided_by, now


def pending_tickers(s: Session, run_id: str) -> list[str]:
    q = select(VerdictRow.ticker).where(VerdictRow.run_id == run_id, VerdictRow.approval == "pending")
    return list(s.scalars(q))


def sent_fingerprints(s: Session, fingerprints: Iterable[str]) -> set[str]:
    fps = [f for f in fingerprints if f]
    if not fps:
        return set()
    return set(s.scalars(select(AlertLog.fingerprint).where(AlertLog.fingerprint.in_(fps))))


def alerted_evidence(s: Session, tickers: Iterable[str]) -> dict[tuple[str, str], set[str]]:
    """Evidence IDs already covered by sent alerts, per (ticker, direction).

    A later verdict whose evidence is a subset of these is the same story (F8), even if its
    fingerprint differs because some of the original items are no longer new.
    """
    q = (select(VerdictRow.ticker, VerdictRow.direction, VerdictRow.evidence_ids)
         .join(AlertLog, (AlertLog.ticker == VerdictRow.ticker)
               & (AlertLog.fingerprint == VerdictRow.fingerprint))
         .where(VerdictRow.ticker.in_(list(tickers))))
    out: dict[tuple[str, str], set[str]] = {}
    for ticker, direction, ev in s.execute(q):
        out.setdefault((ticker, direction), set()).update(ev or [])
    return out


def log_alerts(s: Session, run_id: str, verdicts: Iterable[Verdict], sent_to: str) -> None:
    now = utcnow()
    for v in verdicts:
        if v.fingerprint:
            s.execute(insert(AlertLog).values(
                ticker=v.ticker, fingerprint=v.fingerprint, run_id=run_id, severity=v.severity,
                sent_to=sent_to, sent_at=now).on_conflict_do_nothing())
