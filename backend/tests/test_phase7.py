"""Phase 7: chat agent (retrieval + citations + guardrails + cap), labels, evaluation, routes."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import evaluation, labels, runner
from app.agents import chat_agent
from app.agents.chat import REFUSAL
from app.agents.graph import Deps
from app.db.models import ChatLog, EMBED_DIM, Filing, Label, NewsItem, Watchlist
from app.db.session import session_scope
from app.embed import embed_missing
from app.llm import Completion

TODAY = date(2026, 12, 3)  # the demo day


class FakeEmbedder:
    """Deterministic bag-of-words vectors: shared words -> higher cosine similarity."""

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * EMBED_DIM
            for w in re.findall(r"[a-z]{3,}", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % EMBED_DIM] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeChat:
    """A fake chat model returning a queued ChatAnswer-shaped dict (or a function of the prompt)."""

    name = "fake-chat"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def complete_structured(self, prompt, schema):
        self.prompts.append(prompt)
        data = self.reply(prompt) if callable(self.reply) else self.reply
        return Completion(data, 500, 50)


def ids_in(prompt: str) -> list[str]:
    return re.findall(r'<item id="([^"]+)"', prompt)


@pytest.fixture
def demo(db):
    """A completed demo post-close run, with every stored item embedded."""
    runner.start_run("post_close", mode="demo", today=TODAY, deps=Deps())
    with session_scope() as s:
        embed_missing(s, FakeEmbedder())
    return db


# --- question parsing ------------------------------------------------------------------------


def test_find_tickers_by_symbol_name_or_alias():
    wl = [Watchlist(symbol="ETERNAL", name="Eternal Ltd", aliases=["Zomato", "Blinkit"]),
          Watchlist(symbol="ITC", name="ITC Ltd", aliases=[]),
          Watchlist(symbol="INFY", name="Infosys Ltd", aliases=["Infosys"])]
    assert chat_agent.find_tickers("Why did zomato move?", wl) == ["ETERNAL"]
    assert chat_agent.find_tickers("infosys and ITC news", wl) == ["ITC", "INFY"]
    assert chat_agent.find_tickers("bitcoin is up", wl) == []  # 'itc' inside a word never matches


def test_find_dates_in_common_formats():
    today = date(2026, 12, 18)
    f = chat_agent.find_dates
    assert f("why on 2026-12-10?", today) == [date(2026, 12, 10)]
    assert f("flagged on 10 Dec", today) == [date(2026, 12, 10)]
    assert f("Dec 3rd and 4 December 2025", today) == [date(2025, 12, 4), date(2026, 12, 3)]
    assert f("what about 25 Dec", today) == [date(2025, 12, 25)]  # no year: the most recent one
    assert f("today vs yesterday", today) == [date(2026, 12, 17), date(2026, 12, 18)]
    assert f("no date here", today) == []


# --- the chat agent --------------------------------------------------------------------------


def test_advice_question_is_refused_without_a_model_call(demo):
    model = FakeChat({"answer": "buy", "cited_ids": [], "answerable": True})
    with session_scope() as s:
        r = chat_agent.answer(s, "Should I buy BHARATFIN now?", chain=[model],
                              embedder=FakeEmbedder(), mode="demo", today=TODAY)
        assert r.refused and r.answer == REFUSAL and r.method == "refusal"
        assert s.scalar(select(ChatLog.refused)) is True
    assert model.prompts == []


def test_why_flagged_retrieves_the_verdict_and_its_evidence(demo):
    def reply(prompt):
        got = ids_in(prompt)
        verdict = next(i for i in got if i.startswith("verdict:"))
        other = next(i for i in got if not i.startswith("verdict:"))
        return {"answer": f"It was flagged after a penalty [{verdict}] [{other}] [news:invented123].",
                "cited_ids": [verdict, "filing:999999"], "answerable": True}

    model = FakeChat(reply)
    with session_scope() as s:
        r = chat_agent.answer(s, "Why was BHARATFIN flagged on 3 Dec?", chain=[model],
                              embedder=FakeEmbedder(), mode="demo", today=TODAY)
    prompt = model.prompts[0]
    assert "<<<UNTRUSTED_DATA>>>" in prompt and "Should" not in prompt.split("Question:")[0][-5:]
    assert r.method == "llm" and r.model == "fake-chat" and r.tickers == ["BHARATFIN"]
    assert r.dates == ["2026-12-03"]
    cited = [c["id"] for c in r.citations]
    assert cited[0].startswith("verdict:") and all(c["ticker"] == "BHARATFIN" for c in r.citations)
    assert "news:invented123" not in r.answer and "filing:999999" not in cited  # never invented
    assert len(cited) == 2


def test_no_valid_citation_means_cannot_answer(demo):
    model = FakeChat({"answer": "The moon is made of cheese.", "cited_ids": ["news:nope"],
                      "answerable": True})
    with session_scope() as s:
        r = chat_agent.answer(s, "What did ZENFOODS announce?", chain=[model],
                              embedder=FakeEmbedder(), mode="demo", today=TODAY)
    assert r.answer == chat_agent.CANNOT_ANSWER and r.citations == []


def test_answer_that_drifts_into_advice_is_replaced(demo):
    def reply(prompt):
        return {"answer": f"Should I buy it? Price target is 500 [{ids_in(prompt)[0]}]",
                "cited_ids": [ids_in(prompt)[0]], "answerable": True}

    with session_scope() as s:
        r = chat_agent.answer(s, "What happened to ACMEINFRA?", chain=[FakeChat(reply)],
                              embedder=FakeEmbedder(), mode="demo", today=TODAY)
    assert r.refused and r.answer == REFUSAL and r.citations == []


def test_rules_answer_without_a_model_and_after_the_daily_cap(demo, monkeypatch):
    with session_scope() as s:
        r = chat_agent.answer(s, "What happened to ACMEINFRA?", chain=[], embedder=FakeEmbedder(),
                              mode="demo", today=TODAY)
    assert r.method == "rules" and r.citations and all(c["ticker"] == "ACMEINFRA" for c in r.citations)

    monkeypatch.setenv("CHAT_DAILY_LLM_CAP", "1")
    from app.config import get_settings
    get_settings.cache_clear()
    good = lambda p: {"answer": f"ok [{ids_in(p)[0]}]", "cited_ids": [ids_in(p)[0]], "answerable": True}  # noqa: E731
    model = FakeChat(good)
    with session_scope() as s:
        first = chat_agent.answer(s, "What happened to ACMEINFRA?", chain=[model],
                                  embedder=FakeEmbedder(), mode="demo", today=TODAY)
    with session_scope() as s:
        second = chat_agent.answer(s, "What happened to ZENFOODS?", chain=[model],
                                   embedder=FakeEmbedder(), mode="demo", today=TODAY)
    assert first.method == "llm" and second.method == "rules" and "daily limit" in second.answer
    assert len(model.prompts) == 1
    get_settings.cache_clear()


def test_keyword_fallback_without_embeddings_and_mode_isolation(demo):
    with session_scope() as s:
        r = chat_agent.answer(s, "penalty fine regulator", chain=[], embedder=None, mode="demo",
                              today=TODAY, log_it=False)
        assert r.citations  # keyword search still finds stored items
        live = chat_agent.answer(s, "penalty fine regulator", chain=[], embedder=FakeEmbedder(),
                                 mode="live", today=TODAY, log_it=False)
        assert live.method == "none" and live.citations == []  # demo items never leak into live


def test_embed_missing_is_idempotent(demo):
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(NewsItem)
                        .where(NewsItem.embedding.is_(None))) == 0
        assert embed_missing(s, FakeEmbedder()) == {"news": 0, "filings": 0}


# --- labels ----------------------------------------------------------------------------------


def test_labels_are_blind_and_the_first_30_form_the_dev_set(demo, monkeypatch):
    monkeypatch.setattr(labels, "DEV_SET_SIZE", 3)  # the demo day has only a few headlines
    with session_scope() as s:
        item = labels.next_item(s, "news", "demo")
        assert item and set(item) >= {"item_id", "title", "ticker"}
        assert not {"signal", "impact", "summary_by_model"} & set(item)  # no model output
        out = labels.save(s, labels.LabelIn(item_type="news", item_id=item["item_id"],
                                            true_signal="negative", impact="high"), "o@x")
        assert out["split"] == "dev"
        assert labels.next_item(s, "news", "demo")["item_id"] != item["item_id"]
        nxt = labels.next_item(s, "news", "demo")
        skipped = labels.next_item(s, "news", "demo", skip=[nxt["item_id"]])
        assert skipped is None or skipped["item_id"] != nxt["item_id"]
        with pytest.raises(LookupError):
            labels.save(s, labels.LabelIn(item_type="news", item_id="missing", true_signal="neutral",
                                          impact="none"), "o@x")
        # Fill the dev set, then new labels go to test; re-labelling keeps the split.
        for n in s.scalars(select(NewsItem).where(NewsItem.url_hash != item["item_id"]).limit(4)):
            labels.save(s, labels.LabelIn(item_type="news", item_id=n.url_hash,
                                          true_signal="neutral", impact="none"), "o@x")
        st = labels.stats(s)
        assert st["dev_needed"] == 0 and st["by_type"]["news"]["test"] >= 1
        again = labels.save(s, labels.LabelIn(item_type="news", item_id=item["item_id"],
                                              true_signal="positive", impact="low"), "o@x")
        assert again["split"] == "dev"
        assert s.get(Label, ("news", item["item_id"])).true_signal == "positive"


# --- evaluation ------------------------------------------------------------------------------


def test_macro_f1_and_confusion_by_hand():
    t = ["high", "high", "low", "none"]
    p = ["high", "low", "low", "none"]
    # high: P=1, R=.5, F1=.667; low: P=.5, R=1, F1=.667; none: F1=1 -> mean .7778
    assert evaluation.macro_f1(t, p, evaluation.IMPACTS) == pytest.approx(0.7778, abs=1e-4)
    assert evaluation.accuracy(t, p) == 0.75
    cm = evaluation.confusion(t, p, evaluation.IMPACTS)
    assert cm["high"]["low"] == 1 and cm["high"]["high"] == 1 and cm["medium"]["medium"] == 0
    assert evaluation.macro_f1([], [], evaluation.IMPACTS) is None


def test_report_with_rules_llm_and_critic_choice(demo):
    with session_scope() as s:
        for n in s.scalars(select(NewsItem).limit(6)):
            labels.save(s, labels.LabelIn(item_type="news", item_id=n.url_hash,
                                          true_signal="negative", impact="medium"), "o@x")
        for f in s.scalars(select(Filing).limit(3)):
            labels.save(s, labels.LabelIn(item_type="filing", item_id=str(f.id), true_signal="negative",
                                          impact="high", event_type="regulatory"), "o@x")

    def analyst(prompt):
        cid = ids_in(prompt)[0]
        return {"signal": "negative", "impact": "medium", "confidence": 0.7, "summary": "s",
                "cited_ids": [cid], **({"event_type": "regulatory"} if cid.startswith("filing") else {})}

    def critic_sev(sev):
        return FakeChat({"severity": sev, "direction": "down", "confidence": 0.6,
                         "headline": "h", "rationale": "r"})

    a_model = FakeChat(analyst)
    a_model.name = "fake-analyst"
    with session_scope() as s:
        rep = evaluation.build_report(s, "demo", analyst_chain=[a_model], split="dev",
                                      critic_candidates={"good": [critic_sev("medium")],
                                                         "bad": [critic_sev("low")]})
    news = rep["news_analyst"]
    assert news["n"] == 6 and news["llm"]["direction_accuracy"] == 1.0
    assert news["llm"]["impact_macro_f1"] == 1.0 and "rules" in news
    assert rep["filings_analyst"]["llm"]["event_type_accuracy"] == 1.0
    assert rep["critic_choice"]["winner"] == "good" and rep["critic_choice"]["inconclusive"] is None
    assert len(a_model.prompts) <= 9  # at most once per labelled item: the critic reuses findings
    assert rep["event_study"]["status"] == "pending"  # one demo session < 10 trading days
    md = evaluation.render_markdown(rep)
    assert "News analyst" in md and "Decision: **good**" in md and "Not investment advice" in md


def test_critic_choice_is_inconclusive_when_calls_fail(demo):
    """A spent budget made both candidates fall back to the same answer and tie (19 Dec): a
    comparison with failed calls must not name a winner."""
    from app.llm import SkipModel

    with session_scope() as s:
        for n in s.scalars(select(NewsItem).limit(3)):
            labels.save(s, labels.LabelIn(item_type="news", item_id=n.url_hash,
                                          true_signal="negative", impact="medium"), "o@x")

    class Spent(FakeChat):
        def complete_structured(self, prompt, schema):
            raise SkipModel("run budget spent")

    a_model = FakeChat(lambda p: {"signal": "negative", "impact": "medium", "confidence": 0.7,
                                  "summary": "s", "cited_ids": [ids_in(p)[0]]})
    a_model.name = "fake-analyst"
    ok = FakeChat({"severity": "medium", "direction": "down", "confidence": 0.6,
                   "headline": "h", "rationale": "r"})
    spent = Spent(None)
    spent.name = "spent"
    with session_scope() as s:
        rep = evaluation.build_report(s, "demo", analyst_chain=[a_model], split="dev",
                                      critic_candidates={"ok": [ok], "spent": [spent]})
    c = rep["critic_choice"]
    assert c["winner"] is None and "spent: 3 failed calls" in c["inconclusive"]
    assert "Decision: **inconclusive**" in evaluation.render_markdown(rep)


# --- routes ----------------------------------------------------------------------------------


@pytest.fixture
def api(demo, monkeypatch):
    from tests.test_api import OWNER, READER, SECRET
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("OWNER_EMAIL", OWNER)
    from app.config import get_settings
    get_settings.cache_clear()
    from app.db.models import AppUser
    with session_scope() as s:
        s.add(AppUser(email=READER, role="reader"))
    from app.api.main import app
    yield TestClient(app)
    get_settings.cache_clear()


def test_routes_chat_for_readers_labels_for_the_owner(api, monkeypatch):
    from tests.test_api import OWNER, READER, hdr, token

    def no_model_in_the_api():  # API_EMBED defaults to off: Render's 512MB can't hold the model
        raise AssertionError("the API loaded the embedding model")
    monkeypatch.setattr("app.embed.get_embedder", no_model_in_the_api)
    reader, owner = hdr(token(READER)), hdr(token(OWNER))
    assert api.post("/chat", json={"question": "hi"}).status_code == 401
    r = api.post("/chat", json={"question": "Should I sell ZENFOODS?"}, headers=reader).json()
    assert r["refused"] and "Not investment advice" in r["notice"]
    r = api.post("/chat", json={"question": "What happened to BHARATFIN on 3 Dec?"}, headers=reader)
    assert r.status_code == 200 and r.json()["citations"]  # rules answer (no LLM in tests)

    assert api.get("/labels/next", headers=reader).status_code == 403
    nxt = api.get("/labels/next?item_type=news", headers=owner).json()
    body = {"item_type": "news", "item_id": nxt["item"]["item_id"], "true_signal": "negative",
            "impact": "high"}
    assert api.post("/labels", json=body, headers=reader).status_code == 403
    saved = api.post("/labels", json=body, headers=owner).json()
    assert saved["saved"]["split"] == "dev" and saved["stats"]["total"] == 1
    assert api.post("/labels", json={**body, "impact": "huge"}, headers=owner).status_code == 422

    m = api.get("/metrics").json()
    assert "evaluation" in m and m["evaluation"] is None  # no report yet
