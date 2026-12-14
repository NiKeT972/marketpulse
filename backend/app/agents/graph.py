"""The run graph (DESIGN §3): load_data -> supervisor -> analysts (Send fan-out) -> critic
(-> one revision round) -> persist -> approval gate (interrupt) -> reporter.

State holds plain dicts so checkpoints stay JSON-friendly. Runtime dependencies (LLM chains,
emailer) come in through LangGraph's runtime context, never through state. Findings and verdicts are
persisted in their own node before the approval gate (F10). `GRAPH_VERSION` is written to the run
row and checkpoint metadata so an old paused run is expired, not resumed, after a graph change (F20).
"""

from __future__ import annotations

import logging
import operator
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt
from sqlalchemy.orm import Session

from app.agents.analysts import run_filings_analyst, run_news_analyst
from app.agents.critic import latest_findings, llm_review, review_all, select_for_llm
from app.agents.quant import compute_metrics, run_quant
from app.agents.reporter import ConsoleEmailer, Emailer, build_brief
from app.agents.schemas import IMPACT_RANK, Bundle, FilingInput, Finding, NewsInput, Verdict
from app.config import get_settings
from app.db import repo
from app.db.models import Run, Watchlist
from app.db.session import session_scope
from app.forecast import service as forecast_service
from app.llm import LLMClient, summarise_usage
from app.timeutil import utcnow

log = logging.getLogger(__name__)

GRAPH_VERSION = "1.1.0"  # 1.1: critic LLM, token usage in state
MAX_REVISIONS = 1
DECISION_MAP = {"approve": "approved", "approved": "approved", "reject": "rejected",
                "rejected": "rejected", "expire": "expired", "expired": "expired"}


@dataclass
class Deps:
    """Per-invocation dependencies. Not checkpointed; pass them again on resume."""

    llm_chain: list[LLMClient] = field(default_factory=list)  # analysts: 8B -> Scout -> Gemini
    critic_chain: list[LLMClient] = field(default_factory=list)  # 70B -> Scout -> Gemini
    critic_llm_max_tickers: int = 6
    emailer: Emailer = field(default_factory=ConsoleEmailer)
    owner_email: str | None = None


class RunState(TypedDict, total=False):
    run_id: str
    run_type: str
    session_date: str
    mode: str
    tickers: list[str]
    bundles: dict[str, dict[str, Any]]
    findings: Annotated[list[dict[str, Any]], operator.add]
    revision_round: int
    revision_requests: list[dict[str, Any]]
    verdicts: dict[str, dict[str, Any]]
    approvals: dict[str, str]
    report: str
    trace: Annotated[list[dict[str, Any]], operator.add]
    token_usage: Annotated[list[dict[str, Any]], operator.add]  # one CallRecord per LLM attempt
    llm_reviews: dict[str, dict[str, Any]]  # critic-LLM verdicts from an earlier round


class TaskState(TypedDict):
    run_id: str
    ticker: str
    agent: str
    bundle: dict[str, Any]
    attempt: int
    feedback: str | None


def _trace(node: str, **info: Any) -> list[dict[str, Any]]:
    return [{"node": node, "at": utcnow().isoformat(), **info}]


# --- nodes -----------------------------------------------------------------------------------


def build_bundle(s: Session, run: Run, wl: Watchlist, session_date: date) -> Bundle:
    """Everything one ticker's analysts may see, read from the database only."""
    cutoff = repo.novelty_cutoff(s, run)
    bars = repo.recent_bars(s, wl.symbol, session_date)
    exd = repo.ex_dates(s, wl.symbol, session_date)
    try:
        fc = forecast_service.champion_view(s, wl.symbol, session_date)
    except Exception:  # noqa: BLE001 - a forecast problem falls back to EWMA, never fails
        log.exception("champion forecast unavailable for %s", wl.symbol)
        fc = None
    metrics = compute_metrics(wl.symbol, bars, session_date, exd, fc)
    news = [NewsInput(id=f"news:{n.url_hash[:16]}", title=n.title, summary=n.summary,
                      source=n.source, tier=n.tier, published_at=n.published_at.isoformat())
            for n in repo.new_news(s, wl.symbol, cutoff)]
    filings = [FilingInput(id=f"filing:{f.id}", subject=f.subject, details=f.details,
                           event_hint=f.event_hint,
                           ex_date=f.ex_date.isoformat() if f.ex_date else None,
                           published_at=f.published_at.isoformat())
               for f in repo.new_filings(s, wl.symbol, cutoff)]
    return Bundle(ticker=wl.symbol, name=wl.name, session_date=session_date.isoformat(),
                  metrics=metrics, news=news, filings=filings, stale=metrics is None)


def load_data(state: RunState) -> dict[str, Any]:
    """Build one bundle per ticker from the database only. A ticker that failed a blocking DQ check
    or raised while loading gets an error bundle; the rest carry on (F17)."""
    sd = date.fromisoformat(state["session_date"])
    bundles: dict[str, dict[str, Any]] = {}
    with session_scope() as s:
        run = s.get(Run, state["run_id"])
        blocked = repo.blocked_tickers(s, sd, state.get("mode", run.mode))
        for t in state["tickers"]:
            if t in blocked:  # failed a blocking data-quality check in this session's ETL
                bundles[t] = Bundle(ticker=t, name=t, session_date=sd.isoformat(),
                                    error="data quality failed: " + ", ".join(sorted(blocked[t]))
                                    ).model_dump()
                continue
            try:
                wl = s.get(Watchlist, t)
                if wl is None:
                    raise LookupError(f"{t} is not in the watchlist")
                bundles[t] = build_bundle(s, run, wl, sd).model_dump()
            except Exception as exc:  # noqa: BLE001
                log.exception("load_data failed for %s", t)
                bundles[t] = Bundle(ticker=t, name=t, session_date=sd.isoformat(),
                                    error=f"{type(exc).__name__}: {exc}").model_dump()
    counts = {t: (len(b["news"]), len(b["filings"]), b["stale"]) for t, b in bundles.items()}
    return {"bundles": bundles, "revision_round": 0, "revision_requests": [],
            "trace": _trace("load_data", items=counts)}


def supervisor(state: RunState) -> dict[str, Any]:
    n = len(_tasks(state))
    return {"trace": _trace("supervisor", tasks=n, revision_round=state.get("revision_round", 0))}


def _tasks(state: RunState) -> list[TaskState]:
    bundles = state["bundles"]
    reqs = state.get("revision_requests") or []
    if reqs:
        return [TaskState(run_id=state["run_id"], ticker=r["ticker"], agent=r["agent"],
                          bundle=bundles[r["ticker"]], attempt=state.get("revision_round", 1) + 1,
                          feedback=r["feedback"]) for r in reqs]
    tasks: list[TaskState] = []
    for t, b in bundles.items():
        if b.get("error"):
            continue
        for agent, has_input in (("news", b["news"]), ("filings", b["filings"]),
                                 ("quant", b["metrics"])):
            if has_input:
                tasks.append(TaskState(run_id=state["run_id"], ticker=t, agent=agent, bundle=b,
                                       attempt=1, feedback=None))
    return tasks


def dispatch(state: RunState) -> list[Send] | str:
    tasks = _tasks(state)
    return [Send("analyst", t) for t in tasks] if tasks else "critic"


def analyst(task: TaskState, runtime: Runtime[Deps]) -> dict[str, Any]:
    """Run one (ticker, agent) task. Exceptions become an `error` finding for that pair only."""
    bundle = Bundle.model_validate(task["bundle"])
    chain = runtime.context.llm_chain if runtime.context else []
    usage: list[dict[str, Any]] = []
    try:
        if task["agent"] == "news":
            f = run_news_analyst(bundle, chain, task["attempt"], task["feedback"], usage)
        elif task["agent"] == "filings":
            f = run_filings_analyst(bundle, chain, task["attempt"], task["feedback"], usage)
        else:
            assert bundle.metrics is not None
            f = run_quant(bundle.ticker, bundle.metrics, task["attempt"])
    except Exception as exc:  # noqa: BLE001
        log.exception("%s analyst failed for %s", task["agent"], task["ticker"])
        f = Finding(ticker=task["ticker"], agent=task["agent"], signal="neutral",  # type: ignore[arg-type]
                    impact="none", confidence=0.0, summary=f"{task['agent']} failed: {exc}",
                    attempt=task["attempt"], method="error")
    return {"findings": [f.model_dump()], "token_usage": usage,
            "trace": _trace("analyst", ticker=f.ticker, agent=f.agent, attempt=f.attempt,
                            method=f.method, model=f.model, impact=f.impact,
                            tokens=sum(u["tokens_in"] + u["tokens_out"] for u in usage),
                            fallbacks=[u["model"] for u in usage if not u["ok"]])}


def _llm_critic(
    state: RunState, deps: Deps, bundles: dict[str, Bundle], findings: list[Finding],
    verdicts: dict[str, Verdict], requests: list[Any], allow_revision: bool,
) -> tuple[list[Any], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Re-review up to `critic_llm_max_tickers` tickers with the critic LLM (in place).

    Round 0 picks the tickers; a revision round re-reviews only the revised ones among them and
    reuses the earlier LLM verdicts for the rest, so the per-run cap holds across rounds."""
    latest = latest_findings(findings)
    by_ticker: dict[str, list[Finding]] = {}
    for (t, _), f in latest.items():
        by_ticker.setdefault(t, []).append(f)
    previous = dict(state.get("llm_reviews") or {})
    if previous:
        revised = {r["ticker"] for r in state.get("revision_requests") or []}
        chosen = [t for t in previous if t in revised]
    else:
        chosen = select_for_llm(verdicts, by_ticker, deps.critic_llm_max_tickers)
    usage: list[dict[str, Any]] = []
    reviewed = dict(previous)
    if deps.critic_chain:
        requests = [r for r in requests if r.ticker not in chosen]
        for t in chosen:
            try:
                v, reqs = llm_review(bundles[t], by_ticker.get(t, []), verdicts[t],
                                     deps.critic_chain, allow_revision=allow_revision, usage=usage)
            except Exception:  # noqa: BLE001 - keep the rules verdict for this ticker
                log.exception("critic LLM failed for %s", t)
                continue
            verdicts[t] = v
            reviewed[t] = v.model_dump()
            requests.extend(reqs)
    for t, v in previous.items():  # tickers not re-reviewed keep their earlier LLM verdict
        if t not in chosen and t in verdicts and verdicts[t].severity != "error":
            verdicts[t] = Verdict.model_validate(v)
    return requests, reviewed, usage


def critic(state: RunState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context or Deps()
    bundles = {t: Bundle.model_validate(b) for t, b in state["bundles"].items()}
    findings = [Finding.model_validate(f) for f in state.get("findings", [])]
    rnd = state.get("revision_round", 0)
    allow = rnd < MAX_REVISIONS
    verdicts, requests = review_all(bundles, findings, allow_revision=allow)
    requests, reviewed, usage = _llm_critic(state, deps, bundles, findings, verdicts, requests,
                                            allow)
    llm_info = {t: f"{v['method']}:{v.get('model')}" for t, v in reviewed.items()}
    if requests:
        return {"revision_requests": [r.model_dump() for r in requests], "revision_round": rnd + 1,
                "llm_reviews": reviewed, "token_usage": usage,
                "trace": _trace("critic", revisions=[f"{r.ticker}/{r.agent}" for r in requests],
                                llm_reviewed=llm_info)}

    threshold = IMPACT_RANK[get_settings().approval_threshold]
    with session_scope() as s:
        sent = repo.sent_fingerprints(s, [v.fingerprint for v in verdicts.values() if v.fingerprint])
        covered = repo.alerted_evidence(s, verdicts)
    for v in verdicts.values():
        same_story = bool(v.evidence_ids) and set(v.evidence_ids) <= covered.get(
            (v.ticker, v.direction), set())
        v.already_alerted = bool(v.fingerprint) and (v.fingerprint in sent or same_story)
        needs_gate = v.severity in ("medium", "high") and IMPACT_RANK[v.severity] >= threshold
        if needs_gate and not v.already_alerted:
            v.approval = "pending"
    return {"verdicts": {t: v.model_dump() for t, v in verdicts.items()}, "revision_requests": [],
            "llm_reviews": reviewed, "token_usage": usage,
            "trace": _trace("critic", severities={t: v.severity for t, v in verdicts.items()},
                            llm_reviewed=llm_info,
                            tokens=sum(u["tokens_in"] + u["tokens_out"] for u in usage))}


def route_after_critic(state: RunState) -> str:
    return "supervisor" if state.get("revision_requests") else "persist"


def persist(state: RunState) -> dict[str, Any]:
    """Save the latest findings and all verdicts before any pause (F10)."""
    latest = latest_findings(Finding.model_validate(f) for f in state.get("findings", []))
    verdicts = [Verdict.model_validate(v) for v in state["verdicts"].values()]
    usage = summarise_usage(state.get("token_usage") or [])
    with session_scope() as s:
        repo.save_findings(s, state["run_id"], latest.values())
        repo.save_verdicts(s, state["run_id"], verdicts)
        repo.update_run(s, state["run_id"], revisions=state.get("revision_round", 0),
                        tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"],
                        llm_calls=usage["llm_calls"], token_usage=usage)
    return {"trace": _trace("persist", findings=len(latest), verdicts=len(verdicts),
                            tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"],
                            llm_calls=usage["llm_calls"])}


def approval_gate(state: RunState) -> dict[str, Any]:
    """Pause for the owner when any verdict needs approval; resume with {'decisions': {...}}."""
    pending = sorted(t for t, v in state["verdicts"].items() if v["approval"] == "pending")
    if not pending:
        return {"approvals": {}}
    answer = interrupt({"run_id": state["run_id"], "pending": pending})
    raw = (answer or {}).get("decisions", {})
    decisions = {t: DECISION_MAP.get(str(raw.get(t, "expired")).lower(), "expired") for t in pending}
    with session_scope() as s:
        repo.record_decisions(s, state["run_id"], decisions, (answer or {}).get("decided_by"))
    return {"approvals": decisions, "trace": _trace("approval_gate", decisions=decisions)}


def reporter(state: RunState, runtime: Runtime[Deps]) -> dict[str, Any]:
    deps = runtime.context or Deps()
    approvals = state.get("approvals") or {}
    verdicts = []
    for t, v in state["verdicts"].items():
        vv = Verdict.model_validate(v)
        if t in approvals:
            vv.approval = approvals[t]  # type: ignore[assignment]
        verdicts.append(vv)
    brief = build_brief(state["run_type"], date.fromisoformat(state["session_date"]), verdicts)
    to = deps.owner_email or get_settings().owner_email or "owner"
    sent, send_error = True, None
    try:
        deps.emailer.send(to, brief.subject, brief.body_md)
    except Exception as exc:  # noqa: BLE001 - a failed email never fails the run
        sent, send_error = False, f"email not sent ({deps.emailer.name}): {exc}"
        log.error("%s: %s", state["run_id"], send_error)
    status = "expired" if "expired" in approvals.values() else "done"
    with session_scope() as s:
        if sent:  # unsent alerts stay unlogged, so the next run sends them
            repo.log_alerts(s, state["run_id"], brief.alerted, f"{deps.emailer.name}:{to}")
        repo.update_run(s, state["run_id"], status=status, finished_at=utcnow(),
                        brief_md=brief.body_md, **({"error": send_error} if send_error else {}))
    return {"report": brief.body_md,
            "trace": _trace("reporter", alerts=len(brief.alerted), emailed=sent)}


# --- graph -----------------------------------------------------------------------------------


def build_graph(checkpointer: Any = None):
    g = StateGraph(RunState, context_schema=Deps)
    g.add_node("load_data", load_data)
    g.add_node("supervisor", supervisor)
    g.add_node("analyst", analyst)
    g.add_node("critic", critic)
    g.add_node("persist", persist)
    g.add_node("approval_gate", approval_gate)
    g.add_node("reporter", reporter)
    g.add_edge(START, "load_data")
    g.add_edge("load_data", "supervisor")
    g.add_conditional_edges("supervisor", dispatch, ["analyst", "critic"])
    g.add_edge("analyst", "critic")
    g.add_conditional_edges("critic", route_after_critic, ["supervisor", "persist"])
    g.add_edge("persist", "approval_gate")
    g.add_edge("approval_gate", "reporter")
    g.add_edge("reporter", END)
    return g.compile(checkpointer=checkpointer)
