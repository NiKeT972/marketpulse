"""Groq and Gemini clients, a token-aware rate limiter and a per-run token budget (DESIGN §9.1).

Both providers expose an OpenAI-compatible chat-completions endpoint, so one small httpx client
serves both. Every call:

1. checks the run's token budget for that model (gpt-oss-20b under 30K a run, gpt-oss-120b
   under 15K, Qwen under 30K for critic + overflow) and skips the
   model when it is spent, so the chain overflows instead of breaking the free-tier cap;
2. goes through the shared `RateLimiter`: at most 2 calls in flight, and a wait when Groq's
   `x-ratelimit-remaining-tokens` header says the next call would not fit this minute;
3. on HTTP 429 waits `retry-after` (if short) and tries again; a long wait means a daily cap, so
   the model is skipped and the chain moves on;
4. is traced to LangSmith as an `llm` run with the model name and token usage.

Analysts: gpt-oss-20b -> Qwen3.8 27B -> Gemini 3.5 Flash-Lite -> rules.
Critic: Qwen3.8 27B -> gpt-oss-120b -> Gemini 3.5 Flash-Lite -> rules (Qwen chosen on the dev set,
19 Dec 2026: severity macro-F1 0.413 vs 0.359, fewer tokens; owner approved the switch).
Chat: gpt-oss-120b -> Qwen3.8 27B -> Gemini 3.5 Flash-Lite -> rules.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, get_args, get_origin

import httpx
from langsmith.run_helpers import trace
from pydantic import BaseModel

from app.config import Settings
from app.llm import Completion, LLMClient, SkipModel

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

# Llama 3.1 8B / 3.3 70B / 4 Scout are gone from Groq and Gemini 2.5 Flash-Lite is closed to new
# keys (checked 11 Dec 2026); these replacements were approved by the owner.
MODEL_ANALYST = "openai/gpt-oss-20b"
MODEL_LARGE = "openai/gpt-oss-120b"  # chat; critic backup
MODEL_OVERFLOW = "qwen/qwen3.8-27b"
MODEL_CRITIC = MODEL_OVERFLOW  # dev-set critic choice (docs/EVALUATION.md, 19 Dec 2026)
MODEL_GEMINI = "gemini-3.5-flash-lite"

# Extra request fields per model. gpt-oss spends output tokens on hidden reasoning; "low" keeps
# that to a few dozen tokens so the JSON answer fits inside max_tokens.
EXTRA_BODY: dict[str, dict[str, Any]] = {
    MODEL_ANALYST: {"reasoning_effort": "low"},
    MODEL_LARGE: {"reasoning_effort": "low"},
}
# Output tokens added to max_tokens for the hidden reasoning. Without it, busy tickers (about 10
# headlines) hit the cap mid-answer and Groq rejects the call with 400 json_validate_failed.
REASONING_HEADROOM: dict[str, int] = {MODEL_ANALYST: 300, MODEL_LARGE: 300}

SYSTEM = ("You are a careful financial-news analyst for an educational event monitor. You never "
          "give investment advice. You answer with one JSON object only.")


class RateLimited(SkipModel):
    """HTTP 429 that did not clear after the allowed short waits: overflow to the next model."""


# --- budget ----------------------------------------------------------------------------------


class RunBudget:
    """Per-model token caps for one run, shared by every thread of that run.

    `reserve` checks and books a call's estimate in one locked step, so two calls in flight cannot
    both pass the check against the same remaining tokens; `settle` swaps the booking for the
    tokens the call really used (0 if it failed). The cap holds as long as the estimate is not
    below the real usage, which `estimate_tokens` makes likely by counting the full max_tokens.
    """

    def __init__(self, caps: dict[str, int] | None = None) -> None:
        self.caps = dict(caps or {})
        self.used: dict[str, int] = {}
        self.reserved: dict[str, int] = {}
        self._lock = threading.Lock()

    def reserve(self, model: str, estimate: int) -> None:
        """Book `estimate` tokens, or raise `SkipModel` if that would take the model over its cap."""
        cap = self.caps.get(model)
        with self._lock:
            used = self.used.get(model, 0)
            held = self.reserved.get(model, 0)
            if cap is not None and used + held + estimate > cap:
                raise SkipModel(f"run budget for {model} spent ({used} of {cap} tokens used, "
                                f"{held} booked, next call needs about {estimate})")
            self.reserved[model] = held + estimate

    def settle(self, model: str, estimate: int, tokens: int) -> None:
        """Release a booking made by `reserve` and charge the tokens actually used."""
        with self._lock:
            self.reserved[model] = max(0, self.reserved.get(model, 0) - estimate)
            self.used[model] = self.used.get(model, 0) + tokens


# --- rate limiter ----------------------------------------------------------------------------

_DUR = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")


def parse_duration(text: str | None) -> float | None:
    """Groq's reset format ('7.66s', '2m59.56s', '1h2m', '120ms') or plain seconds -> seconds."""
    if not text:
        return None
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        pass
    parts = _DUR.findall(text)
    if not parts:
        return None
    mult = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    return sum(float(n) * mult[u] for n, u in parts)


@dataclass
class _Window:
    remaining_tokens: int | None = None
    tokens_reset_at: float = 0.0
    remaining_requests: int | None = None
    requests_reset_at: float = 0.0


@dataclass
class RateLimiter:
    """At most `concurrency` calls in flight; waits when a model's per-minute window is spent."""

    concurrency: int = 2
    max_wait_s: float = 65.0
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    windows: dict[str, _Window] = field(default_factory=dict)
    waited_s: float = 0.0

    def __post_init__(self) -> None:
        self._sem = threading.BoundedSemaphore(self.concurrency)
        self._lock = threading.Lock()

    def acquire(self, model: str, estimate: int) -> None:
        self._sem.acquire()
        try:
            wait = self._wait_for(model, estimate)
            if wait > 0:
                log.info("rate limiter: waiting %.1fs for %s's token window", wait, model)
                self.waited_s += wait
                self.sleep(wait)
        except BaseException:
            self._sem.release()
            raise

    def release(self) -> None:
        self._sem.release()

    def _wait_for(self, model: str, estimate: int) -> float:
        with self._lock:
            w = self.windows.get(model)
            if w is None:
                return 0.0
            now = self.clock()
            wait = 0.0
            if w.remaining_tokens is not None and estimate > w.remaining_tokens:
                wait = max(wait, w.tokens_reset_at - now)
            if w.remaining_requests is not None and w.remaining_requests < 1:
                wait = max(wait, w.requests_reset_at - now)
            return min(max(wait, 0.0), self.max_wait_s)

    def update(self, model: str, headers: httpx.Headers | dict[str, str]) -> None:
        """Record Groq's x-ratelimit-* headers for this model."""
        h = {k.lower(): v for k, v in headers.items()}
        if not any(k.startswith("x-ratelimit-") for k in h):
            return
        now = self.clock()
        with self._lock:
            w = self.windows.setdefault(model, _Window())
            if "x-ratelimit-remaining-tokens" in h:
                w.remaining_tokens = int(float(h["x-ratelimit-remaining-tokens"]))
                w.tokens_reset_at = now + (parse_duration(h.get("x-ratelimit-reset-tokens")) or 60)
            if "x-ratelimit-remaining-requests" in h:
                w.remaining_requests = int(float(h["x-ratelimit-remaining-requests"]))
                w.requests_reset_at = now + (
                    parse_duration(h.get("x-ratelimit-reset-requests")) or 60)


# --- prompt helpers --------------------------------------------------------------------------


def _type_hint(annotation: Any) -> str:
    args = get_args(annotation)
    origin = get_origin(annotation)
    if origin is not None and str(origin).endswith("Literal"):
        return "|".join(str(a) for a in args)
    if args and type(None) in args:  # Optional[X]
        inner = [a for a in args if a is not type(None)]
        return _type_hint(inner[0]) + " or null" if inner else "null"
    if origin is list:
        return "list of strings"
    if annotation is float:
        return "number 0-1"
    return getattr(annotation, "__name__", str(annotation))


def schema_hint(schema: type[BaseModel]) -> str:
    """A compact JSON shape for the prompt (much cheaper than a full JSON Schema)."""
    shape = {name: _type_hint(f.annotation) for name, f in schema.model_fields.items()}
    return "Reply with a JSON object of exactly this shape:\n" + json.dumps(shape)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json(content: str) -> dict[str, Any]:
    """The JSON object in a model reply (tolerates code fences and surrounding prose)."""
    text = _FENCE.sub("", (content or "").strip())
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        out = json.loads(text[start:end + 1])
    if not isinstance(out, dict):
        raise ValueError("reply is not a JSON object")
    return out


def estimate_tokens(prompt: str, max_tokens: int) -> int:
    """Rough token estimate for the limiter and budget (about 4 characters per token)."""
    return len(prompt) // 4 + 60 + max_tokens


# --- client ----------------------------------------------------------------------------------


@dataclass
class ChatClient:
    """One model on an OpenAI-compatible chat endpoint, returning `Completion`s."""

    name: str
    url: str
    api_key: str
    provider: str
    limiter: RateLimiter
    budget: RunBudget | None = None
    http: httpx.Client | None = None
    max_tokens: int = 300
    max_429_retries: int = 2
    max_retry_after_s: float = 30.0
    timeout_s: float = 45.0
    sleep: Callable[[float], None] = time.sleep

    def complete_structured(self, prompt: str, schema: type[BaseModel]) -> Completion:
        user = f"{prompt}\n\n{schema_hint(schema)}"
        max_tokens = self.max_tokens + REASONING_HEADROOM.get(self.name, 0)
        estimate = estimate_tokens(SYSTEM + user, max_tokens)
        if self.budget is not None:
            self.budget.reserve(self.name, estimate)
        body = {
            "model": self.name,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            **EXTRA_BODY.get(self.name, {}),
        }
        meta = {"ls_provider": self.provider, "ls_model_name": self.name,
                "ls_model_type": "chat", "ls_temperature": 0}
        tin = tout = 0
        try:
            with trace(self.name, "llm", inputs={"messages": body["messages"]},
                       metadata=meta) as rt:
                data = self._post(body, estimate)
                usage = data.get("usage") or {}
                tin = int(usage.get("prompt_tokens", 0))
                tout = int(usage.get("completion_tokens", 0))
                content = data["choices"][0]["message"]["content"]
                rt.end(outputs={"choices": data["choices"],
                                "usage_metadata": {"input_tokens": tin, "output_tokens": tout,
                                                   "total_tokens": tin + tout}})
        finally:
            if self.budget is not None:
                self.budget.settle(self.name, estimate, tin + tout)
        return Completion(parse_json(content), tin, tout)

    def _post(self, body: dict[str, Any], estimate: int) -> dict[str, Any]:
        http = self.http or httpx.Client(timeout=self.timeout_s)
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            for i in range(self.max_429_retries + 1):
                self.limiter.acquire(self.name, estimate)
                try:
                    resp = http.post(self.url, json=body, headers=headers, timeout=self.timeout_s)
                finally:
                    self.limiter.release()
                self.limiter.update(self.name, resp.headers)
                if resp.status_code == 429:
                    wait = parse_duration(resp.headers.get("retry-after")) or 5.0
                    if wait > self.max_retry_after_s:
                        raise SkipModel(f"429 with retry-after {wait:.0f}s (daily cap?)")
                    if i == self.max_429_retries:
                        raise RateLimited(f"429 after {i + 1} tries")
                    log.info("%s: 429, waiting %.1fs", self.name, wait)
                    self.sleep(wait)
                    continue
                if resp.status_code in (401, 403):
                    raise SkipModel(f"HTTP {resp.status_code}: key rejected")
                if resp.status_code == 400 and "json_validate_failed" in resp.text:
                    # Deterministic at temperature 0: retrying the same prompt fails the same way.
                    raise SkipModel("HTTP 400: json_validate_failed (no valid JSON within max_tokens)")
                if resp.status_code == 404:
                    raise SkipModel(f"HTTP 404: model {self.name} not available")
                resp.raise_for_status()
                return resp.json()
            raise RateLimited("429")  # pragma: no cover - loop always returns or raises
        finally:
            if self.http is None:
                http.close()


# --- chains ----------------------------------------------------------------------------------


@dataclass
class Chains:
    analyst: list[LLMClient]
    critic: list[LLMClient]
    chat: list[LLMClient]
    budget: RunBudget
    limiter: RateLimiter


def build_chains(settings: Settings, *, http: httpx.Client | None = None,
                 limiter: RateLimiter | None = None) -> Chains:
    """The model chains for one run. Models without a key are left out; no keys -> rules only."""
    budget = RunBudget({MODEL_ANALYST: settings.budget_analyst_tokens,
                        MODEL_LARGE: settings.budget_critic_tokens,
                        MODEL_OVERFLOW: settings.budget_overflow_tokens,  # critic + overflow
                        MODEL_GEMINI: settings.budget_overflow_tokens})
    lim = limiter or RateLimiter(concurrency=settings.max_concurrency)
    groq = settings.groq_api_key.get_secret_value() if settings.groq_api_key else None
    gemini = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None

    def groq_client(model: str, max_tokens: int) -> ChatClient:
        return ChatClient(model, GROQ_URL, groq or "", "groq", lim, budget, http, max_tokens)

    def overflow(max_tokens: int) -> list[LLMClient]:
        out: list[LLMClient] = []
        if groq:
            out.append(groq_client(MODEL_OVERFLOW, max_tokens))
        if gemini:
            out.append(ChatClient(MODEL_GEMINI, GEMINI_URL, gemini, "google", lim, budget, http,
                                  max_tokens))
        return out

    analyst = ([groq_client(MODEL_ANALYST, 300)] if groq else []) + overflow(300)
    critic = ([groq_client(MODEL_CRITIC, 450), groq_client(MODEL_LARGE, 450)] if groq else []) + [
        c for c in overflow(450) if c.name != MODEL_CRITIC]
    chat = ([groq_client(MODEL_LARGE, 600)] if groq else []) + overflow(600)
    return Chains(analyst, critic, chat, budget, lim)
