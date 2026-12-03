"""Rule 4: retry with backoff, then overflow model, then rules; method and model recorded."""

from app.agents.schemas import NewsAnalysis
from app.llm import call_structured

GOOD = {"signal": "positive", "impact": "low", "confidence": 0.7, "summary": "ok", "cited_ids": []}


class Flaky:
    def __init__(self, name, fail_times):
        self.name, self.fail_times, self.calls = name, fail_times, 0

    def complete_structured(self, prompt, schema):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise TimeoutError("429 rate limited")
        return GOOD


def rules():
    return NewsAnalysis(signal="neutral", impact="none", confidence=0.3, summary="rules", cited_ids=[])


def test_retry_then_success_on_primary():
    sleeps = []
    a = Flaky("8b", 2)
    res = call_structured([a], "p", NewsAnalysis, rules, retries=2, backoff_s=1, sleep=sleeps.append)
    assert res.method == "llm" and res.model == "8b" and res.attempts == 3
    assert sleeps == [1, 2]  # exponential backoff


def test_overflow_to_next_model():
    a, b = Flaky("70b", 99), Flaky("scout", 0)
    res = call_structured([a, b], "p", NewsAnalysis, rules, retries=1, sleep=lambda s: None)
    assert res.model == "scout" and res.method == "llm" and a.calls == 2


def test_rules_fallback_when_chain_exhausted():
    res = call_structured([Flaky("70b", 99)], "p", NewsAnalysis, rules, retries=0, sleep=lambda s: None)
    assert res.method == "rules" and res.model is None and "429" in res.error
    assert res.value.summary == "rules"


def test_empty_chain_goes_straight_to_rules():
    res = call_structured([], "p", NewsAnalysis, rules)
    assert res.method == "rules" and res.attempts == 0
