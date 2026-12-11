"""FastAPI service (DESIGN §7).

Health (public), run history (reader), the approval decision (owner) and the expiry hook for
GitHub Actions (shared secret). Every route except /health verifies a Supabase access token
(fault F12, `app.api.auth`). On Render a missing required secret stops the service at startup.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator, Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app import runner, secrets_check
from app.agents.graph import GRAPH_VERSION
from app.api.auth import User, require_internal, require_owner, require_reader
from app.config import NOT_ADVICE_FOOTER, get_settings
from app.db.models import FindingRow, Run, VerdictRow
from app.db.session import session_scope



@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if os.environ.get("RENDER", "").lower() == "true":  # fail fast in the cloud only
        secrets_check.check("api", force=True)
    yield


app = FastAPI(title="MarketPulse API", version=GRAPH_VERSION, lifespan=lifespan)


class DecisionIn(BaseModel):
    decisions: dict[str, Literal["approve", "reject"]]


def _run_dict(r: Run) -> dict:
    return {
        "run_id": r.run_id, "run_type": r.run_type,
        "session_date": r.session_date.isoformat() if r.session_date else None,
        "trigger": r.trigger, "mode": r.mode, "status": r.status,
        "started_at": r.started_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "revisions": r.revisions, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out,
        "llm_calls": r.llm_calls, "error": r.error, "graph_version": r.graph_version,
    }


@app.get("/health")
def health() -> dict:
    with session_scope() as s:
        rows = s.execute(select(Run.run_type, func.max(Run.finished_at))
                         .where(Run.status == "done").group_by(Run.run_type)).all()
    return {"status": "ok", "version": GRAPH_VERSION, "mode": get_settings().mode,
            "last_success": {t: ts.isoformat() if ts else None for t, ts in rows},
            "notice": NOT_ADVICE_FOOTER}


@app.get("/runs")
def list_runs(limit: int = 50, _: User = Depends(require_reader)) -> list[dict]:
    with session_scope() as s:
        runs = s.scalars(select(Run).order_by(Run.started_at.desc()).limit(min(limit, 200)))
        return [_run_dict(r) for r in runs]


@app.get("/runs/{run_id}")
def get_run(run_id: str, _: User = Depends(require_reader)) -> dict:
    with session_scope() as s:
        r = s.get(Run, run_id)
        if r is None:
            raise HTTPException(404, "run not found")
        findings = s.scalars(select(FindingRow).where(FindingRow.run_id == run_id))
        verdicts = s.scalars(select(VerdictRow).where(VerdictRow.run_id == run_id))
        cols = lambda row: {c.name: getattr(row, c.key) for c in row.__table__.columns}  # noqa: E731
        return {**_run_dict(r), "brief_md": r.brief_md,
                "findings": [cols(f) for f in findings], "verdicts": [cols(v) for v in verdicts]}


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionIn, user: User = Depends(require_owner)) -> dict:
    """Approve or reject paused alerts. decided_by is the signed-in owner, never client input."""
    try:
        out = runner.resume_run(run_id, dict(body.decisions), decided_by=user.email)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except runner.VersionMismatch as exc:
        raise HTTPException(409, str(exc)) from None
    except runner.NotPaused as exc:
        raise HTTPException(409, str(exc)) from None
    return {"run_id": out.run_id, "status": out.status}


@app.post("/internal/expire-approvals", dependencies=[Depends(require_internal)])
def expire_approvals() -> dict:
    """Called by GitHub Actions at 09:12 and 20:02 IST: expire paused runs past their window."""
    outs = runner.expire_overdue()
    return {"expired": [o.run_id for o in outs if o.status != "error"],
            "errors": {o.run_id: o.detail for o in outs if o.status == "error"}}
