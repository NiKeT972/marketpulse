"""FastAPI service (DESIGN §7).

Phase 1 exposes health, run history and the approval decision. Supabase JWT auth on every route
except /health (fault F12) arrives in Phase 5: do not deploy this API publicly before then.
"""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app import runner
from app.agents.graph import GRAPH_VERSION
from app.config import NOT_ADVICE_FOOTER, get_settings
from app.db.models import FindingRow, Run, VerdictRow
from app.db.session import session_scope

app = FastAPI(title="MarketPulse API", version=GRAPH_VERSION)


class DecisionIn(BaseModel):
    decisions: dict[str, Literal["approve", "reject"]]
    decided_by: str | None = None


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
def list_runs(limit: int = 50) -> list[dict]:
    with session_scope() as s:
        runs = s.scalars(select(Run).order_by(Run.started_at.desc()).limit(min(limit, 200)))
        return [_run_dict(r) for r in runs]


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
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
def decide(run_id: str, body: DecisionIn) -> dict:
    try:
        out = runner.resume_run(run_id, dict(body.decisions), decided_by=body.decided_by)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except runner.VersionMismatch as exc:
        raise HTTPException(409, str(exc)) from None
    except runner.NotPaused as exc:
        raise HTTPException(409, str(exc)) from None
    return {"run_id": out.run_id, "status": out.status}
