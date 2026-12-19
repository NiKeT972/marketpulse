"""Structured LLM calls with retry, overflow and rules fallback.

`call_structured` walks a chain of clients (analysts: gpt-oss-20b -> Qwen -> Gemini; critic:
Qwen -> gpt-oss-120b -> Gemini; chat: gpt-oss-120b -> Qwen -> Gemini; see `app.llm_clients`). Each client is retried with exponential backoff;
a client that raises `SkipModel` (per-run token budget spent, daily cap hit, no key) is skipped
at once. When every client fails, the rules function produces the result. The returned
`LLMResult` records which `method` and `model` produced the value and one `CallRecord` per attempt,
so token usage and fallbacks can be stored on the run and shown in the trace.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Generic, Protocol, TypeVar

from langsmith import traceable
from pydantic import BaseModel

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class SkipModel(Exception):
    """This model cannot serve the call now (budget spent, daily cap, missing key): don't retry it,
    move down the chain."""


@dataclass
class Completion:
    """A raw JSON answer plus the tokens it cost."""

    data: dict[str, Any]
    tokens_in: int = 0
    tokens_out: int = 0


class LLMClient(Protocol):
    """Anything that can turn a prompt into an instance, dict or `Completion` of a schema."""

    name: str

    def complete_structured(self, prompt: str, schema: type[BaseModel]) -> Any: ...


@dataclass
class CallRecord:
    """One attempt against one model. Failed attempts are recorded too (they are fallbacks)."""

    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    ok: bool = True
    error: str | None = None
    purpose: str | None = None  # "news" | "filings" | "critic" | "chat"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LLMResult(Generic[T]):
    value: T
    method: str  # "llm" | "rules"
    model: str | None
    attempts: int
    error: str | None = None
    calls: list[CallRecord] = field(default_factory=list)

    @property
    def fallbacks(self) -> list[str]:
        """Models that failed before the answer was produced, in order."""
        return [c.model for c in self.calls if not c.ok]


def _outputs(res: LLMResult[Any]) -> dict[str, Any]:
    return {"method": res.method, "model": res.model, "attempts": res.attempts,
            "fallbacks": res.fallbacks, "error": res.error}


def _inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    chain = inputs.get("chain") or []
    schema = inputs.get("schema")
    return {"chain": [getattr(c, "name", "?") for c in chain],
            "schema": getattr(schema, "__name__", str(schema)), "purpose": inputs.get("purpose")}


@traceable(run_type="chain", name="structured_call", process_inputs=_inputs,
           process_outputs=_outputs)
def call_structured(
    chain: Sequence[LLMClient],
    prompt: str,
    schema: type[T],
    rules_fn: Callable[[], T],
    *,
    retries: int = 2,
    backoff_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
    purpose: str | None = None,
) -> LLMResult[T]:
    """Return a validated `schema` instance from the first client that succeeds, else from rules."""
    attempts = 0
    last_error: str | None = None
    calls: list[CallRecord] = []
    for client in chain:
        for i in range(retries + 1):
            attempts += 1
            rec = CallRecord(model=client.name, purpose=purpose)
            try:
                raw = client.complete_structured(prompt, schema)
                if isinstance(raw, Completion):
                    rec.tokens_in, rec.tokens_out = raw.tokens_in, raw.tokens_out
                    data: Any = raw.data
                else:
                    data = raw.model_dump() if isinstance(raw, BaseModel) else raw
                value = schema.model_validate(data)
                calls.append(rec)
                return LLMResult(value, "llm", client.name, attempts, calls=calls)
            except SkipModel as exc:
                last_error = f"{client.name}: skipped: {exc}"
                rec.ok, rec.error = False, last_error
                calls.append(rec)
                log.warning("LLM %s", last_error)
                break  # no retry: go to the next model
            except Exception as exc:  # noqa: BLE001 - any failure moves down the chain
                last_error = f"{client.name}: {type(exc).__name__}: {exc}"
                rec.ok, rec.error = False, last_error[:300]
                calls.append(rec)
                log.warning("LLM call failed (%s), attempt %d", last_error, i + 1)
                if i < retries:
                    sleep(backoff_s * (2**i))
    return LLMResult(rules_fn(), "rules", None, attempts, last_error, calls)


def summarise_usage(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Totals and a per-model breakdown from `CallRecord.as_dict()` rows."""
    per_model: dict[str, dict[str, int]] = {}
    for r in records:
        m = per_model.setdefault(r["model"], {"calls": 0, "tokens_in": 0, "tokens_out": 0,
                                              "failed": 0})
        m["calls"] += 1
        m["tokens_in"] += int(r.get("tokens_in") or 0)
        m["tokens_out"] += int(r.get("tokens_out") or 0)
        m["failed"] += 0 if r.get("ok", True) else 1
    return {
        "tokens_in": sum(m["tokens_in"] for m in per_model.values()),
        "tokens_out": sum(m["tokens_out"] for m in per_model.values()),
        "llm_calls": sum(m["calls"] for m in per_model.values()),
        "per_model": per_model,
        "fallbacks": [{"model": r["model"], "purpose": r.get("purpose"), "error": r.get("error")}
                      for r in records if not r.get("ok", True)],
    }
