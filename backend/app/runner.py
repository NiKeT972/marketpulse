"""Start, resume and expire runs.

`start_run` checks the NSE calendar first (F2), works out the session the run analyses (F1),
records a `runs` row, ingests (demo only in Phase 1; the ETL pipeline arrives in Phase 2) and
invokes the graph with the Postgres checkpointer (F4). A run that hits the approval gate is left
`paused`; `resume_run` continues it from the checkpoint, refusing runs from another graph
version (F20).
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterator

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from app.agents.graph import GRAPH_VERSION, Deps, build_graph
from app.calendar import RunType, holiday_name, ist_date, session_date_for
from app.config import get_settings
from app.db import repo
from app.db.models import Run, VerdictRow
from app.db.session import session_scope
from app.demo import fixtures as demo
from app.timeutil import utcnow

log = logging.getLogger(__name__)


class RunError(Exception):
    """Base for run lifecycle errors."""


class NotPaused(RunError):
    """The run is not waiting for approval (the API maps this to 409)."""


class VersionMismatch(RunError):
    """The run was paused by an older graph version and has been expired instead (F20)."""


@dataclass
class RunOutcome:
    run_id: str
    status: str
    session_date: date | None
    pending: list[str]
    report: str | None = None
    detail: str | None = None


_checkpointer_ready: set[str] = set()


@contextmanager
def checkpointer() -> Iterator[PostgresSaver]:
    """A Postgres checkpointer on the configured database, with its tables created once."""
    url = get_settings().psycopg_url
    with PostgresSaver.from_conn_string(url) as saver:
        if url not in _checkpointer_ready:
            saver.setup()
            _checkpointer_ready.add(url)
        yield saver


def _config(run_id: str, run_type: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": run_id},
        "max_concurrency": get_settings().max_concurrency,
        "metadata": {"graph_version": GRAPH_VERSION, "run_type": run_type},
    }


def _finish(result: dict[str, Any], run_id: str, session_date: date | None) -> RunOutcome:
    interrupts = result.get("__interrupt__") or []
    if interrupts:
        pending = list(interrupts[0].value.get("pending", []))
        with session_scope() as s:
            repo.update_run(s, run_id, status="paused")
        return RunOutcome(run_id, "paused", session_date, pending)
    with session_scope() as s:
        status = s.get(Run, run_id).status
    return RunOutcome(run_id, status, session_date, [], result.get("report"))


def start_run(
    run_type: RunType,
    *,
    mode: str | None = None,
    today: date | None = None,
    now: datetime | None = None,
    trigger: str = "cli",
    deps: Deps | None = None,
) -> RunOutcome:
    """Run the pipeline for `run_type`. `today` overrides the IST calendar date (tests, backfills)."""
    settings = get_settings()
    mode = mode or settings.mode
    now = now or utcnow()
    today = today or ist_date(now)
    run_id = f"{today.isoformat()}-{run_type}-{uuid.uuid4().hex[:8]}"
    session_date = session_date_for(run_type, today)

    with session_scope() as s:
        repo.create_run(s, run_id=run_id, run_type=run_type, session_date=session_date,
                        trigger=trigger, mode=mode, status="running", started_at=now,
                        graph_version=GRAPH_VERSION)
        if session_date is None:
            reason = holiday_name(today)
            repo.update_run(s, run_id, status="skipped_holiday", finished_at=utcnow(),
                            error=f"{today.isoformat()} is not an NSE trading day ({reason})")
            log.info("skipped: %s is not a trading day (%s)", today, reason)
            return RunOutcome(run_id, "skipped_holiday", None, [], detail=reason)

    try:
        with session_scope() as s:
            if mode == "demo":
                counts = demo.ingest(s, run_id, session_date)
            else:
                raise RunError("live ingestion arrives with the ETL pipeline in Phase 2; "
                               "use --demo for now")
            tickers = [w.symbol for w in repo.active_tickers(s, demo=(mode == "demo"))]
        log.info("ingested %s", counts)
        state = {"run_id": run_id, "run_type": run_type, "session_date": session_date.isoformat(),
                 "mode": mode, "tickers": tickers}
        with checkpointer() as cp:
            result = build_graph(cp).invoke(state, _config(run_id, run_type),
                                            context=deps or Deps())
        return _finish(result, run_id, session_date)
    except Exception as exc:
        log.exception("run %s failed", run_id)
        with session_scope() as s:
            repo.update_run(s, run_id, status="failed", finished_at=utcnow(),
                            error=f"{type(exc).__name__}: {exc}")
        raise


def resume_run(
    run_id: str,
    decisions: dict[str, str],
    decided_by: str | None = None,
    deps: Deps | None = None,
) -> RunOutcome:
    """Resume a paused run with per-ticker decisions ('approve' | 'reject' | 'expire')."""
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise KeyError(run_id)
        if run.status != "paused":
            raise NotPaused(f"run {run_id} is {run.status}, not paused")
        old_version = run.graph_version
        if old_version != GRAPH_VERSION:
            _expire_without_resume(s, run, f"graph version changed ({old_version} -> {GRAPH_VERSION})")
        run_type, session_date = run.run_type, run.session_date
    if old_version != GRAPH_VERSION:  # raised after the session committed the expiry
        raise VersionMismatch(f"run {run_id} was paused by graph {old_version}; "
                              f"current is {GRAPH_VERSION}. Marked expired.")
    with checkpointer() as cp:
        result = build_graph(cp).invoke(
            Command(resume={"decisions": decisions, "decided_by": decided_by}),
            _config(run_id, run_type), context=deps or Deps())
    return _finish(result, run_id, session_date)


def expire_run(run_id: str, deps: Deps | None = None) -> RunOutcome:
    """Close a paused run at the approval deadline: pending alerts become `expired`, not emailed."""
    with session_scope() as s:
        pending = repo.pending_tickers(s, run_id)
    return resume_run(run_id, {t: "expire" for t in pending}, decided_by="expiry-job", deps=deps)


def _expire_without_resume(s: Any, run: Run, reason: str) -> None:
    now = utcnow()
    for v in s.query(VerdictRow).filter_by(run_id=run.run_id, approval="pending"):
        v.approval, v.decided_by, v.decided_at = "expired", "system", now
    run.status, run.finished_at, run.error = "expired", now, reason
