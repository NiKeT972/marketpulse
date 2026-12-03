"""Structured LLM calls with retry, overflow and rules fallback (CLAUDE.md rule 4).

`call_structured` walks a chain of clients (e.g. 8B -> 70B -> Scout -> Gemini in Phase 4). Each
client is retried with exponential backoff; when every client fails, the rules function produces
the result. The returned `LLMResult` records which `method` and `model` produced the value.
Concrete Groq/Gemini clients arrive in Phase 4; until then the chain is empty and rules run.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMClient(Protocol):
    """Anything that can turn a prompt into an instance (or dict) of a Pydantic schema."""

    name: str

    def complete_structured(self, prompt: str, schema: type[BaseModel]) -> Any: ...


@dataclass
class LLMResult(Generic[T]):
    value: T
    method: str  # "llm" | "rules"
    model: str | None
    attempts: int
    error: str | None = None


def call_structured(
    chain: Sequence[LLMClient],
    prompt: str,
    schema: type[T],
    rules_fn: Callable[[], T],
    *,
    retries: int = 2,
    backoff_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> LLMResult[T]:
    """Return a validated `schema` instance from the first client that succeeds, else from rules."""
    attempts = 0
    last_error: str | None = None
    for client in chain:
        for i in range(retries + 1):
            attempts += 1
            try:
                raw = client.complete_structured(prompt, schema)
                data = raw.model_dump() if isinstance(raw, BaseModel) else raw
                value = schema.model_validate(data)
                return LLMResult(value, "llm", client.name, attempts)
            except Exception as exc:  # noqa: BLE001 - any failure moves down the chain
                last_error = f"{client.name}: {type(exc).__name__}: {exc}"
                log.warning("LLM call failed (%s), attempt %d", last_error, i + 1)
                if i < retries:
                    sleep(backoff_s * (2**i))
    return LLMResult(rules_fn(), "rules", None, attempts, last_error)
