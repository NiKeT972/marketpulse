"""F19: no recommendation fields anywhere, chat refusal, not-advice footer on every brief."""

import re
from datetime import date

import pytest
from pydantic import ValidationError

from app.agents import schemas
from app.agents.chat import REFUSAL, guard, is_advice_request
from app.agents.reporter import build_brief
from app.agents.schemas import NewsAnalysis, Verdict
from app.config import NOT_ADVICE_FOOTER

FORBIDDEN = re.compile(r"(buy|sell|hold|target|recommend|position|size|allocation|stop_?loss)", re.I)


def all_models():
    return [m for m in vars(schemas).values()
            if isinstance(m, type) and issubclass(m, schemas.BaseModel) and m is not schemas.BaseModel]


def test_no_schema_has_a_recommendation_field():
    for model in all_models():
        for name in model.model_fields:
            assert not FORBIDDEN.search(name), f"{model.__name__}.{name}"


def test_llm_schemas_reject_smuggled_fields():
    with pytest.raises(ValidationError):
        NewsAnalysis(signal="positive", impact="low", confidence=0.5, summary="x",
                     cited_ids=[], target_price=999)  # type: ignore[call-arg]


@pytest.mark.parametrize("q", [
    "Should I buy ADANIENT?", "is BHARATFIN a good buy", "what's the price target for TCS",
    "sell or hold infosys?", "how many shares of SBIN should I get", "where to put a stop loss",
    "Will ZENFOODS go up tomorrow?",
])
def test_chat_refuses_advice(q):
    assert is_advice_request(q) and guard(q) == REFUSAL
    assert "Not investment advice" in REFUSAL


@pytest.mark.parametrize("q", [
    "Why was ADANIENT flagged on 3 Dec?", "What filings did TCS publish this week?",
    "Summarise the news on BHARATFIN",
])
def test_chat_allows_event_questions(q):
    assert guard(q) is None


def test_every_brief_ends_with_the_footer_and_has_no_advice_words():
    v = Verdict(ticker="ACMEINFRA", severity="medium", direction="up", confidence=0.7,
                headline="ACMEINFRA rose 3.6%", rationale="x", evidence_ids=["bar:1"])
    for verdicts in ([v], []):
        brief = build_brief("post_close", date(2026, 12, 3), verdicts)
        assert brief.body_md.rstrip().endswith(NOT_ADVICE_FOOTER)
        assert not re.search(r"\b(buy|sell|hold|price target)\b", brief.body_md, re.I)
    assert build_brief("pre_market", date(2026, 12, 3), []).subject == \
        "MarketPulse · pre-market · 3 Dec · quiet"


def test_high_alert_is_withheld_until_approved():
    v = Verdict(ticker="BHARATFIN", severity="high", direction="down", confidence=0.9,
                headline="fell", rationale="x", approval="pending")
    assert build_brief("post_close", date(2026, 12, 3), [v]).alerted == []
    v.approval = "expired"
    body = build_brief("post_close", date(2026, 12, 3), [v]).body_md
    assert "unreviewed (expired)" in body
    v.approval = "approved"
    assert build_brief("post_close", date(2026, 12, 3), [v]).alerted == [v]
