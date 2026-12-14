"""LangSmith tracing and the per-run trace summary.

Tracing is on when `LANGSMITH_API_KEY` is set (and `LANGSMITH_TRACING` is not false). LangGraph
traces every node; `app.llm_clients` adds one `llm` run per model call with the model name and
token usage, and `call_structured` adds a `structured_call` run that records fallbacks. The root
trace of a run is named after its run_id, so `trace_summary` can find it again.
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from typing import Any

from app.config import Settings, get_settings

log = logging.getLogger(__name__)


def configure_tracing(settings: Settings | None = None) -> bool:
    """Export the LangSmith settings to the environment the SDK reads. True if tracing is on."""
    settings = settings or get_settings()
    if not (settings.langsmith_tracing and settings.langsmith_api_key):
        os.environ["LANGSMITH_TRACING"] = "false"
        return False
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.get_secret_value()
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_TRACING"] = "true"
    return True


def flush_tracing() -> None:
    """Wait for queued traces to upload (the CLI exits straight after a run)."""
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        from langsmith.run_trees import get_cached_client

        wait_for_all_tracers()
        get_cached_client().flush()
    except Exception:  # noqa: BLE001 - tracing must never fail a run
        log.warning("could not flush LangSmith traces", exc_info=True)


def summarise_llm_runs(llm_runs: list[Any]) -> dict[str, Any]:
    """Per-model calls, tokens and errors from LangSmith `llm` runs."""
    per_model: dict[str, dict[str, int]] = defaultdict(
        lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "errors": 0})
    for r in llm_runs:
        meta = (getattr(r, "extra", None) or {}).get("metadata", {})
        model = meta.get("ls_model_name") or r.name
        m = per_model[model]
        m["calls"] += 1
        m["tokens_in"] += int(getattr(r, "prompt_tokens", 0) or 0)
        m["tokens_out"] += int(getattr(r, "completion_tokens", 0) or 0)
        m["errors"] += 1 if getattr(r, "error", None) else 0
    return dict(per_model)


def langsmith_summary(run_id: str, client: Any = None,
                      settings: Settings | None = None) -> dict[str, Any] | None:
    """Find the run's root trace in LangSmith and summarise its LLM calls; None if unavailable."""
    settings = settings or get_settings()
    if client is None:
        if not settings.langsmith_api_key:
            return None
        from langsmith import Client
        client = Client(api_key=settings.langsmith_api_key.get_secret_value())
    roots = list(client.list_runs(project_name=settings.langsmith_project, is_root=True,
                                  filter=f'eq(name, "{run_id}")', limit=5))
    if not roots:
        return {"found": False}
    out: dict[str, Any] = {"found": True, "traces": []}
    for root in roots:
        llm_runs = list(client.list_runs(project_name=settings.langsmith_project,
                                         trace_id=root.trace_id, run_type="llm"))
        nodes = list(client.list_runs(project_name=settings.langsmith_project,
                                      trace_id=root.trace_id, run_type="chain",
                                      filter='eq(name, "structured_call")'))
        fallbacks = [{"purpose": (n.inputs or {}).get("purpose"),
                      "fallbacks": (n.outputs or {}).get("fallbacks"),
                      "final": (n.outputs or {}).get("model") or (n.outputs or {}).get("method")}
                     for n in nodes if (n.outputs or {}).get("fallbacks")]
        try:
            url = client.get_run_url(run=root, project_name=settings.langsmith_project)
        except Exception:  # noqa: BLE001
            url = None
        out["traces"].append({"trace_id": str(root.trace_id), "url": url,
                              "status": getattr(root, "status", None),
                              "per_model": summarise_llm_runs(llm_runs),
                              "fallbacks": fallbacks})
    return out


def run_summary(run_id: str) -> dict[str, Any]:
    """What the database recorded for a run: tokens per model, method/model per finding and verdict."""
    from sqlalchemy import select

    from app.db.models import FindingRow, Run, VerdictRow
    from app.db.session import session_scope

    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise KeyError(run_id)
        findings = s.scalars(select(FindingRow).where(FindingRow.run_id == run_id)).all()
        verdicts = s.scalars(select(VerdictRow).where(VerdictRow.run_id == run_id)).all()
        by_node: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for f in findings:
            by_node[f.agent][f"{f.method}:{f.model or '-'}"] += 1
        for v in verdicts:
            by_node["critic"][f"{v.method}:{v.model or '-'}"] += 1
        quant = [f"{f.ticker}: {f.summary}" for f in findings if f.agent == "quant"]
        return {
            "run_id": run.run_id, "status": run.status, "mode": run.mode,
            "session_date": run.session_date.isoformat() if run.session_date else None,
            "tokens_in": run.tokens_in, "tokens_out": run.tokens_out, "llm_calls": run.llm_calls,
            "usage": run.token_usage or {},
            "by_node": {k: dict(v) for k, v in by_node.items()},
            "quant": quant,
        }
