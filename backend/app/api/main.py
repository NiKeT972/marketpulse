"""FastAPI service (DESIGN §7).

Health, metrics and the list of monitored symbols are public; everything else verifies a Supabase access token (fault F12,
`app.api.auth`): readers see runs, alerts, stocks and the pipeline; only the owner decides on
alerts or edits the watchlist. GitHub Actions calls the expiry hook with a shared secret. The
dashboard (Next.js on Vercel) calls these routes from the browser, so its origins are allowed by
CORS. On Render a missing required secret stops the service at startup.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import date
from typing import AsyncIterator, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app import runner, secrets_check
from app.agents.graph import GRAPH_VERSION
from app.api import views
from app.api.auth import User, require_internal, require_owner, require_reader
from app.config import get_settings
from app.db.models import Watchlist
from app.db.session import session_scope
from app.watchlist import MAX_ACTIVE


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if os.environ.get("RENDER", "").lower() == "true":  # fail fast in the cloud only
        secrets_check.check("api", force=True)
    yield


app = FastAPI(title="MarketPulse API", version=GRAPH_VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in get_settings().allowed_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)


def _mode() -> str:
    return get_settings().mode


class DecisionIn(BaseModel):
    decisions: dict[str, Literal["approve", "reject"]]


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class WatchlistEdit(BaseModel):
    symbol: str
    active: bool | None = None
    aliases: list[str] | None = Field(default=None, max_length=20)


@app.get("/health")
def health() -> dict:
    with session_scope() as s:
        return views.health(s, _mode())


@app.get("/metrics")
def metrics(days: int = 30) -> dict:
    """Public by design (DESIGN §7): aggregate numbers only, no headlines or verdicts."""
    with session_scope() as s:
        return views.metrics(s, _mode(), days=max(1, min(days, 365)))


@app.get("/monitored")
def monitored() -> dict:
    """Public: which equities the pipeline monitors (symbols only, never verdicts; DESIGN §9.4).

    The public front page uses it to mark the AI-monitored stocks on its NIFTY 50 board.
    """
    with session_scope() as s:
        return {"symbols": views.monitored(s, _mode()), "max": MAX_ACTIVE}


@app.post("/chat")
def chat(body: ChatIn, user: User = Depends(require_reader)) -> dict:
    """Answer a question from stored items only, with citations (DESIGN §3 chat agent)."""
    from app.agents import chat_agent
    from app.embed import get_embedder
    from app.llm_clients import build_chains

    settings = get_settings()
    chain = build_chains(settings).chat if settings.use_llm else []
    embedder = get_embedder() if settings.api_embed else None
    with session_scope() as s:
        return chat_agent.answer(s, body.question, chain=chain, embedder=embedder,
                                 user_email=user.email, mode=_mode()).as_dict()


@app.get("/labels/next")
def next_label(item_type: Literal["news", "filing"] = "news", skip: str = "",
               _: User = Depends(require_owner)) -> dict:
    """The next unlabelled stored item, without any model output (blind labelling). `skip` is a
    comma-separated list of item ids the owner passed over in this sitting."""
    from app import labels

    skipped = [x for x in skip.split(",") if x][:200]
    with session_scope() as s:
        return {"item": labels.next_item(s, item_type, _mode(), skipped), "stats": labels.stats(s)}


@app.post("/labels")
def save_label(body: dict, user: User = Depends(require_owner)) -> dict:
    """Save one evaluation label; the first 30 form the dev set."""
    from pydantic import ValidationError

    from app import labels

    try:
        data = labels.LabelIn.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False)) from None
    with session_scope() as s:
        try:
            saved = labels.save(s, data, user.email)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from None
        return {"saved": saved, "stats": labels.stats(s)}


@app.get("/me")
def me(user: User = Depends(require_reader)) -> dict:
    return {"email": user.email, "role": user.role}


@app.get("/runs")
def list_runs(limit: int = 50, _: User = Depends(require_reader)) -> list[dict]:
    with session_scope() as s:
        return views.runs(s, _mode(), limit)


@app.get("/runs/{run_id}")
def get_run(run_id: str, _: User = Depends(require_reader)) -> dict:
    with session_scope() as s:
        out = views.run_detail(s, run_id)
    if out is None:
        raise HTTPException(404, "run not found")
    return out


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


@app.get("/alerts")
def list_alerts(severity: str | None = None, ticker: str | None = None, since: date | None = None,
                limit: int = 100, _: User = Depends(require_reader)) -> list[dict]:
    with session_scope() as s:
        return views.alerts(s, _mode(), severity=severity, ticker=ticker, since=since, limit=limit)


@app.get("/stocks/{ticker}")
def get_stock(ticker: str, days: int = 180, _: User = Depends(require_reader)) -> dict:
    with session_scope() as s:
        out = views.stock(s, ticker, days=max(20, min(days, 1000)))
    if out is None:
        raise HTTPException(404, "ticker not on the watchlist")
    return out


@app.get("/pipeline")
def get_pipeline(limit: int = 10, _: User = Depends(require_reader)) -> dict:
    with session_scope() as s:
        return views.pipeline(s, _mode(), limit)


@app.get("/watchlist")
def get_watchlist(_: User = Depends(require_reader)) -> list[dict]:
    with session_scope() as s:
        return views.watchlist(s, _mode())


@app.put("/watchlist")
def edit_watchlist(edits: list[WatchlistEdit], _: User = Depends(require_owner)) -> list[dict]:
    """Switch stocks on or off (at most MAX_ACTIVE on) and edit their aliases.

    Every NIFTY 50 stock is on the list; a newly switched-on one gets its full price history on
    the next post-close ETL run.
    """
    with session_scope() as s:
        for e in edits:
            w = s.get(Watchlist, e.symbol.upper())
            if w is None or w.is_demo != (_mode() == "demo"):
                raise HTTPException(404, f"{e.symbol} is not on the watchlist")
            if e.active is not None:
                if e.active and w.kind == "index":
                    raise HTTPException(422, f"{w.symbol} is a market index, not a stock to monitor")
                w.active = e.active
            if e.aliases is not None:
                w.aliases = [a.strip() for a in e.aliases if a.strip()][:20]
        s.flush()
        on = views.monitored(s, _mode())
        if len(on) > MAX_ACTIVE:  # the whole edit is rolled back
            raise HTTPException(422, f"At most {MAX_ACTIVE} stocks can be monitored at once "
                                     f"({len(on)} selected). Pause one first.")
        return views.watchlist(s, _mode())


@app.post("/internal/expire-approvals", dependencies=[Depends(require_internal)])
def expire_approvals() -> dict:
    """Called by GitHub Actions at 09:12 and 20:02 IST: expire paused runs past their window."""
    outs = runner.expire_overdue()
    return {"expired": [o.run_id for o in outs if o.status != "error"],
            "errors": {o.run_id: o.detail for o in outs if o.status == "error"}}
