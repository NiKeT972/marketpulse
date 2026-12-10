"""Phase 4: Groq/Gemini client, token-aware limiter, per-run budget, overflow and usage records."""

from __future__ import annotations

import json
import threading

import httpx
import pytest
from pydantic import SecretStr

from app.agents.schemas import CriticReview, NewsAnalysis
from app.config import Settings
from app.llm import Completion, SkipModel, call_structured, summarise_usage
from app.llm_clients import (GEMINI_URL, GROQ_URL, MODEL_8B, MODEL_70B, MODEL_GEMINI, MODEL_SCOUT,
                             ChatClient, RateLimiter, RunBudget, build_chains, parse_duration,
                             parse_json, schema_hint)

GOOD = {"signal": "negative", "impact": "medium", "confidence": 0.7,
        "summary": "Regulator fined the company.", "cited_ids": ["news:a"]}


def groq_reply(content: dict, tin: int = 400, tout: int = 60, headers: dict | None = None,
               status: int = 200) -> httpx.Response:
    body = {"choices": [{"message": {"role": "assistant", "content": json.dumps(content)}}],
            "usage": {"prompt_tokens": tin, "completion_tokens": tout}}
    return httpx.Response(status, json=body, headers=headers or {})


def client_with(handler, *, name=MODEL_8B, budget=None, limiter=None, sleeps=None):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return ChatClient(name, GROQ_URL, "test-key", "groq", limiter or RateLimiter(sleep=lambda s: None),
                      budget, http, 300, sleep=(sleeps.append if sleeps is not None else lambda s: None))


def rules():
    return NewsAnalysis(signal="neutral", impact="none", confidence=0.3, summary="rules")


# --- parsing helpers -------------------------------------------------------------------------


@pytest.mark.parametrize("text,secs", [("7.66s", 7.66), ("2m59.56s", 179.56), ("1h2m", 3720.0),
                                       ("120ms", 0.12), ("30", 30.0), (None, None), ("abc", None)])
def test_parse_duration(text, secs):
    assert parse_duration(text) == (pytest.approx(secs) if secs is not None else None)


def test_parse_json_tolerates_fences_and_prose():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here you go: {"a": 2} done') == {"a": 2}
    with pytest.raises(ValueError):
        parse_json("[1, 2]")


def test_schema_hint_lists_literals_and_no_advice_fields():
    hint = schema_hint(CriticReview)
    assert "none|low|medium|high" in hint and "news|filings or null" in hint
    for word in ("buy", "sell", "target", "position"):
        assert word not in hint.lower()


# --- the client ------------------------------------------------------------------------------


def test_client_sends_json_mode_and_returns_tokens():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return groq_reply(GOOD)

    c = client_with(handler)
    out = c.complete_structured("Assess these headlines", NewsAnalysis)
    assert isinstance(out, Completion) and out.data == GOOD
    assert (out.tokens_in, out.tokens_out) == (400, 60)
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["model"] == MODEL_8B
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["temperature"] == 0
    assert "JSON object" in seen["body"]["messages"][1]["content"]


def test_short_429_waits_retry_after_then_succeeds():
    calls, sleeps = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "3"})
        return groq_reply(GOOD)

    out = client_with(handler, sleeps=sleeps).complete_structured("p", NewsAnalysis)
    assert out.data == GOOD and len(calls) == 2 and sleeps == [3.0]


def test_long_429_skips_the_model_so_the_chain_overflows():
    def handler(req):
        return httpx.Response(429, headers={"retry-after": "1800"})  # daily cap hit

    c = client_with(handler)
    with pytest.raises(SkipModel):
        c.complete_structured("p", NewsAnalysis)


def test_rejected_key_skips_the_model():
    c = client_with(lambda req: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(SkipModel):
        c.complete_structured("p", NewsAnalysis)


def test_server_error_is_retryable_not_skipped():
    c = client_with(lambda req: httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        c.complete_structured("p", NewsAnalysis)


# --- limiter ---------------------------------------------------------------------------------


def test_limiter_waits_for_the_token_window_from_groq_headers():
    t = [100.0]
    sleeps = []
    lim = RateLimiter(clock=lambda: t[0], sleep=sleeps.append)
    lim.update(MODEL_8B, {"x-ratelimit-remaining-tokens": "500",
                          "x-ratelimit-reset-tokens": "7.5s",
                          "x-ratelimit-remaining-requests": "29",
                          "x-ratelimit-reset-requests": "2s"})
    lim.acquire(MODEL_8B, 400)  # fits: no wait
    lim.release()
    assert sleeps == []
    lim.acquire(MODEL_8B, 1200)  # does not fit in the 500 left this minute
    lim.release()
    assert sleeps == [pytest.approx(7.5)]
    lim.acquire(MODEL_70B, 5000)  # other model: no window known
    lim.release()
    assert len(sleeps) == 1


def test_limiter_waits_when_requests_are_spent():
    sleeps = []
    lim = RateLimiter(clock=lambda: 0.0, sleep=sleeps.append)
    lim.update(MODEL_8B, {"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "4s"})
    lim.acquire(MODEL_8B, 10)
    lim.release()
    assert sleeps == [4.0]


def test_limiter_caps_concurrency_at_two():
    lim = RateLimiter(concurrency=2, sleep=lambda s: None)
    inside, peak, lock = [0], [0], threading.Lock()
    gate = threading.Event()

    def work():
        lim.acquire(MODEL_8B, 10)
        with lock:
            inside[0] += 1
            peak[0] = max(peak[0], inside[0])
        gate.wait(0.05)
        with lock:
            inside[0] -= 1
        lim.release()

    threads = [threading.Thread(target=work) for _ in range(6)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert peak[0] == 2


def test_client_feeds_headers_to_the_limiter():
    lim = RateLimiter(sleep=lambda s: None, clock=lambda: 0.0)
    c = client_with(lambda req: groq_reply(GOOD, headers={"x-ratelimit-remaining-tokens": "1234",
                                                         "x-ratelimit-reset-tokens": "1s"}),
                    limiter=lim)
    c.complete_structured("p", NewsAnalysis)
    assert lim.windows[MODEL_8B].remaining_tokens == 1234


# --- budget and the chain --------------------------------------------------------------------


def test_budget_skips_the_model_once_the_run_cap_is_spent():
    budget = RunBudget({MODEL_8B: 1000})
    calls = []

    def handler(req):
        calls.append(1)
        return groq_reply(GOOD, tin=500, tout=100)

    c8 = client_with(handler, budget=budget)
    call_structured([c8], "p", NewsAnalysis, rules, sleep=lambda s: None)
    assert budget.used[MODEL_8B] == 600
    res = call_structured([c8], "p", NewsAnalysis, rules, sleep=lambda s: None)
    assert res.method == "rules" and len(calls) == 1  # no HTTP call over budget
    assert res.calls[0].ok is False and "budget" in res.calls[0].error


def test_overflow_8b_to_scout_records_every_attempt():
    def h8(req):
        return httpx.Response(429, headers={"retry-after": "3600"})

    def hs(req):
        return groq_reply(GOOD, tin=300, tout=50)

    c8 = client_with(h8, name=MODEL_8B)
    cs = client_with(hs, name=MODEL_SCOUT)
    res = call_structured([c8, cs], "p", NewsAnalysis, rules, sleep=lambda s: None, purpose="news")
    assert res.method == "llm" and res.model == MODEL_SCOUT
    assert res.fallbacks == [MODEL_8B]
    assert [c.model for c in res.calls] == [MODEL_8B, MODEL_SCOUT]
    assert res.calls[1].tokens_in == 300 and res.calls[1].purpose == "news"


def test_invalid_json_from_the_model_falls_back_to_rules():
    def handler(req):
        return groq_reply({"signal": "strong buy", "impact": "high", "confidence": 2})

    res = call_structured([client_with(handler)], "p", NewsAnalysis, rules, retries=1,
                          sleep=lambda s: None)
    assert res.method == "rules" and len(res.calls) == 2
    assert res.calls[0].tokens_in == 400  # tokens spent on a bad answer still count


def test_summarise_usage_totals_and_fallbacks():
    recs = [{"model": MODEL_8B, "tokens_in": 400, "tokens_out": 60, "ok": True, "purpose": "news"},
            {"model": MODEL_8B, "tokens_in": 0, "tokens_out": 0, "ok": False,
             "error": "429", "purpose": "news"},
            {"model": MODEL_70B, "tokens_in": 900, "tokens_out": 120, "ok": True,
             "purpose": "critic"}]
    u = summarise_usage(recs)
    assert (u["tokens_in"], u["tokens_out"], u["llm_calls"]) == (1300, 180, 3)
    assert u["per_model"][MODEL_8B] == {"calls": 2, "tokens_in": 400, "tokens_out": 60, "failed": 1}
    assert u["fallbacks"] == [{"model": MODEL_8B, "purpose": "news", "error": "429"}]


# --- chain construction ----------------------------------------------------------------------


def test_chains_follow_the_overflow_order():
    s = Settings(groq_api_key=SecretStr("g"), gemini_api_key=SecretStr("m"))
    ch = build_chains(s)
    assert [c.name for c in ch.analyst] == [MODEL_8B, MODEL_SCOUT, MODEL_GEMINI]
    assert [c.name for c in ch.critic] == [MODEL_70B, MODEL_SCOUT, MODEL_GEMINI]
    assert [c.name for c in ch.chat] == [MODEL_70B, MODEL_SCOUT, MODEL_GEMINI]
    assert ch.analyst[-1].url == GEMINI_URL
    assert ch.budget.caps[MODEL_8B] == 25_000 and ch.budget.caps[MODEL_70B] == 15_000
    assert ch.limiter.concurrency == 2


def test_no_keys_means_rules_only():
    ch = build_chains(Settings(groq_api_key=None, gemini_api_key=None))
    assert ch.analyst == ch.critic == ch.chat == []


def test_gemini_only_when_groq_key_missing():
    ch = build_chains(Settings(groq_api_key=None, gemini_api_key=SecretStr("m")))
    assert [c.name for c in ch.analyst] == [MODEL_GEMINI]
