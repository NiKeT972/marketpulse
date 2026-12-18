"""Start, resume and expire runs.

`start_run` checks the NSE calendar first (F2), works out the session the run analyses (F1),
runs the ETL pipeline (Phase 2) so the graph reads only from the database, records a `runs` row
whose start time is after the ETL (novelty, F8) and invokes the graph with the Postgres checkpointer (F4). A run that hits the approval gate is left
`paused`; `resume_run` continues it from the checkpoint, refusing runs from another graph
version (F20).
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Iterator

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from app.agents.graph import GRAPH_VERSION, Deps, build_graph
from app.calendar import (IST, RunType, approval_close, holiday_name, ist_date, schedule_check,
                          session_date_for)
from app.config import get_settings
from app.db import repo
from app.db.models import EtlRun, Run, VerdictRow
from app.db.session import session_scope
from app.emailer import default_emailer
from app.demo.fixtures import DemoExtractor
from app.etl.extract.live import Extractor, LiveExtractor
from app.etl.pipeline import EtlOutcome, run_etl
from app.timeutil import utcnow
from app.tracing import configure_tracing, flush_tracing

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


def _config(run_id: str, run_type: str, mode: str | None = None) -> dict[str, Any]:
    """Graph config. The root LangSmith trace is named after the run so it can be found again."""
    return {
        "configurable": {"thread_id": run_id},
        "max_concurrency": get_settings().max_concurrency,
        "run_name": run_id,
        "tags": [t for t in (run_type, mode) if t],
        "metadata": {"graph_version": GRAPH_VERSION, "run_type": run_type, "run_id": run_id,
                     "mode": mode},
    }


def default_deps() -> Deps:
    """Deps with the real model chains (Groq, Gemini) when keys are set; rules otherwise."""
    from app.llm_clients import build_chains

    settings = get_settings()
    base = report_deps()
    if not settings.use_llm:
        return base
    chains = build_chains(settings)
    if not chains.analyst:
        log.warning("no LLM keys set (GROQ_API_KEY / GEMINI_API_KEY): analysts and critic use rules")
    base.llm_chain, base.critic_chain = chains.analyst, chains.critic
    return base


def report_deps() -> Deps:
    """Deps for the reporter only (resume and expiry need no model): emailer and owner address."""
    settings = get_settings()
    return Deps(critic_llm_max_tickers=settings.critic_llm_max_tickers,
                emailer=default_emailer(settings), owner_email=settings.owner_email)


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


def _has_price_etl(session_date: date, mode: str) -> bool:
    from sqlalchemy import select
    with session_scope() as s:
        return s.scalar(select(EtlRun.etl_run_id).where(
            EtlRun.session_date == session_date, EtlRun.mode == mode,
            EtlRun.run_type.in_(("post_close", "backfill")),
            EtlRun.status.in_(("ok", "partial"))).limit(1)) is not None


def ensure_etl(
    run_type: RunType, session_date: date, mode: str, *, run_id: str | None = None,
    extractor: Extractor | None = None, now: datetime | None = None,
) -> list[EtlOutcome]:
    """Load what a run for `session_date` needs. A post-close run always refreshes the session;
    a pre-market run first makes sure the session's prices were loaded, then fetches overnight
    news and filings."""
    x = extractor or (DemoExtractor(session_date) if mode == "demo" else LiveExtractor())
    out: list[EtlOutcome] = []
    if run_type == "post_close" or not _has_price_etl(session_date, mode):
        out.append(run_etl("post_close", session_date, mode=mode, extractor=x, now=now,
                           run_id=run_id))
    if run_type == "pre_market":
        out.append(run_etl("pre_market", session_date, mode=mode, extractor=x, now=now,
                           run_id=run_id))
    return out


def scheduled_gate(run_type: RunType, now: datetime, mode: str, *, scheduled: bool,
                   today: date | None = None) -> tuple[str, str]:
    """Whether a run (or its ETL) started at `now` should go ahead.

    Adds to `schedule_check`: a scheduled run whose session is already covered by another run
    returns ('already_done', ...), so several cron attempts per window are safe (rule 7).
    """
    action, why = schedule_check(run_type, now, scheduled=scheduled, today_ist=today)
    if action != "run" or not scheduled:
        return action, why
    session_date = session_date_for(run_type, today or ist_date(now))
    with session_scope() as s:
        existing = repo.scheduled_run_exists(s, run_type, session_date, mode, now)
    if existing:
        return "already_done", f"{run_type} for session {session_date} already covered by {existing}"
    return action, why


def start_run(
    run_type: RunType,
    *,
    mode: str | None = None,
    today: date | None = None,
    now: datetime | None = None,
    trigger: str = "cli",
    deps: Deps | None = None,
    extractor: Extractor | None = None,
    skip_etl: bool = False,
    scheduled: bool = False,
) -> RunOutcome:
    """Run the pipeline for `run_type`. `today` overrides the IST calendar date (tests, backfills).

    `skip_etl` analyses whatever is already in the database (e.g. after `etl run`).
    `scheduled` (GitHub Actions cron) enforces the start window: an early start returns
    `too_early` and a start for a session another run already covers returns `already_done`
    (neither touches anything); a late run records `missed_late` and analyses nothing
    (DESIGN §6 rule 2). Manual runs and `today` overrides skip the window.
    """
    settings = get_settings()
    mode = mode or settings.mode
    started = now or utcnow()
    run_id = f"{(today or ist_date(started)).isoformat()}-{run_type}-{uuid.uuid4().hex[:8]}"
    action, why = scheduled_gate(run_type, started, mode, scheduled=scheduled, today=today)
    today = today or ist_date(started)
    session_date = session_date_for(run_type, today)
    if scheduled:
        trigger = "schedule"

    if action in ("too_early", "already_done"):  # nothing recorded: another attempt will run
        log.warning("%s: %s", action, why)
        return RunOutcome(run_id, action, session_date, [], detail=why)

    if action == "missed_late":
        with session_scope() as s:
            repo.create_run(s, run_id=run_id, run_type=run_type, session_date=session_date,
                            trigger=trigger, mode=mode, status="missed_late", started_at=utcnow(),
                            finished_at=utcnow(), graph_version=GRAPH_VERSION, error=why)
        log.warning("missed_late: %s", why)
        return RunOutcome(run_id, "missed_late", session_date, [], detail=why)

    if session_date is None:  # holiday check before anything is fetched (F2)
        reason = holiday_name(today)
        with session_scope() as s:
            repo.create_run(s, run_id=run_id, run_type=run_type, session_date=None,
                            trigger=trigger, mode=mode, status="skipped_holiday",
                            started_at=utcnow(), finished_at=utcnow(), graph_version=GRAPH_VERSION,
                            error=f"{today.isoformat()} is not an NSE trading day ({reason})")
        log.info("skipped: %s is not a trading day (%s)", today, reason)
        return RunOutcome(run_id, "skipped_holiday", None, [], detail=reason)

    etl_error = None
    if not skip_etl:
        # Demo history may be dated after the real clock; checks must not see it as "future".
        etl_now = now or utcnow()
        if mode == "demo":
            etl_now = max(etl_now, datetime.combine(today, time(23, 59), tzinfo=IST))
        try:
            outcomes = ensure_etl(run_type, session_date, mode, run_id=run_id,
                                  extractor=extractor, now=etl_now)
            log.info("etl: %s", [(o.etl_run_id, o.status) for o in outcomes])
        except Exception as exc:  # noqa: BLE001 - analyse what the database already holds
            log.exception("etl failed before run %s", run_id)
            etl_error = f"ETL failed: {type(exc).__name__}: {exc}"

    # The run starts after its ETL, so items first seen by that ETL count as new (F8).
    with session_scope() as s:
        repo.create_run(s, run_id=run_id, run_type=run_type, session_date=session_date,
                        trigger=trigger, mode=mode, status="running", started_at=utcnow(),
                        graph_version=GRAPH_VERSION, error=etl_error)

    try:
        with session_scope() as s:
            tickers = [w.symbol for w in repo.active_tickers(s, demo=(mode == "demo"))]
        state = {"run_id": run_id, "run_type": run_type, "session_date": session_date.isoformat(),
                 "mode": mode, "tickers": tickers}
        configure_tracing(settings)
        with checkpointer() as cp:
            result = build_graph(cp).invoke(state, _config(run_id, run_type, mode),
                                            context=deps or default_deps())
        return _finish(result, run_id, session_date)
    except Exception as exc:
        log.exception("run %s failed", run_id)
        with session_scope() as s:
            repo.update_run(s, run_id, status="failed", finished_at=utcnow(),
                            error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        flush_tracing()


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
        run_type, session_date, mode = run.run_type, run.session_date, run.mode
    if old_version != GRAPH_VERSION:  # raised after the session committed the expiry
        raise VersionMismatch(f"run {run_id} was paused by graph {old_version}; "
                              f"current is {GRAPH_VERSION}. Marked expired.")
    configure_tracing()
    try:
        with checkpointer() as cp:
            result = build_graph(cp).invoke(
                Command(resume={"decisions": decisions, "decided_by": decided_by}),
                _config(run_id, run_type, mode), context=deps or report_deps())
    finally:
        flush_tracing()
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


def expire_overdue(now: datetime | None = None) -> list[RunOutcome]:
    """Expire every paused run whose approval window has closed (DESIGN §6 rule 5).

    The window closes at 09:10 IST (pre-market) or 20:00 IST (post-close) on the IST date the run
    started. One failing run never stops the others."""
    from sqlalchemy import select

    now = now or utcnow()
    with session_scope() as s:
        paused = [(r.run_id, r.run_type, r.started_at)
                  for r in s.scalars(select(Run).where(Run.status == "paused"))]
    out: list[RunOutcome] = []
    for run_id, run_type, started_at in paused:
        if now < approval_close(run_type, ist_date(started_at)):
            continue
        try:
            out.append(expire_run(run_id))
        except Exception as exc:  # noqa: BLE001
            log.exception("could not expire %s", run_id)
            out.append(RunOutcome(run_id, "error", None, [], detail=f"{type(exc).__name__}: {exc}"))
    return out
