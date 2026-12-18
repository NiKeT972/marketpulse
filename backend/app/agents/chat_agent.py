"""The chat agent (DESIGN §3): answer a question only from stored items, with citations.

Steps: guardrail (advice questions get the fixed refusal and never reach a model) -> find the
tickers and dates the question names (code, not an LLM) -> retrieve the top stored news and filings
by meaning (pgvector, bge-small embeddings; keyword search if embeddings are unavailable) plus the
verdicts for those tickers and dates and the items they cited -> ask the chat model for a
`ChatAnswer` -> keep only citations that were retrieved, refuse an answer that drifts into advice,
and log the exchange. Without a model (no key, daily cap reached, every model failed) a rules answer
lists the most relevant stored items. Retrieved text is untrusted and goes in a fenced data block.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.agents.chat import REFUSAL, is_advice_request
from app.agents.prompts import GUARDRAILS, sanitize, wrap_untrusted
from app.agents.schemas import Strict
from app.calendar import IST, ist_date
from app.config import NOT_ADVICE_FOOTER, get_settings
from app.db.models import ChatLog, Filing, NewsItem, Run, VerdictRow, Watchlist
from app.embed import Embedder, embed_query
from app.llm import LLMClient, call_structured
from app.timeutil import utcnow

log = logging.getLogger(__name__)

TOP_K = 8  # DESIGN §3: the top 8 stored news items, filings and verdicts
MAX_VERDICTS = 4
NO_ITEMS = ("I don't have stored news, filings or verdicts that answer this. I only answer from "
            "what MarketPulse has collected.")
CANNOT_ANSWER = "I can't answer that from the stored items."
SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1, "none": 0, "error": -1}
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_ID = re.compile(r"\[?((?:news|filing|verdict):[A-Za-z0-9_:.\-]+)\]?")


class ChatAnswer(Strict):
    """What the chat model returns."""

    answer: str = Field(max_length=1500)
    cited_ids: list[str] = Field(default_factory=list, max_length=12)
    answerable: bool = True


@dataclass
class Item:
    """One retrievable stored item."""

    id: str
    kind: str  # news | filing | verdict
    ticker: str
    day: str  # ISO date (IST)
    title: str
    text: str
    url: str | None = None

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "ticker": self.ticker, "date": self.day,
                "title": self.title, "url": self.url}


@dataclass
class ChatResult:
    answer: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    method: str = "rules"  # llm | rules | refusal | none
    model: str | None = None
    refused: bool = False
    tickers: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"answer": self.answer, "citations": self.citations, "method": self.method,
                "model": self.model, "refused": self.refused, "tickers": self.tickers,
                "dates": self.dates, "notice": NOT_ADVICE_FOOTER}


# --- question parsing (code, not an LLM) ------------------------------------------------------


def find_tickers(question: str, watchlist: Sequence[Watchlist]) -> list[str]:
    """Watchlist symbols named in the question, by symbol or by an alias/company name."""
    q = question.lower()
    found: list[str] = []
    for w in watchlist:
        names = [w.symbol, w.name, *(w.aliases or [])]
        for n in names:
            n = (n or "").strip().lower()
            if len(n) >= 2 and re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", q):
                found.append(w.symbol)
                break
    return found


def find_dates(question: str, today: date) -> list[date]:
    """Dates named in the question: ISO, '12 Dec [2026]', 'Dec 12', 'today', 'yesterday'."""
    q = question.lower()
    out: list[date] = []
    for y, m, d in re.findall(r"\b(20\d\d)-(\d\d)-(\d\d)\b", q):
        out.append(date(int(y), int(m), int(d)))
    pat_dm = r"\b(\d{1,2})(?!\d)(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(20\d\d))?"
    pat_md = r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?"
    for d, mon, y in re.findall(pat_dm, q):
        out.append(_resolve(int(d), _MONTHS[mon], y, today))
    for mon, d, y in re.findall(pat_md, q):
        out.append(_resolve(int(d), _MONTHS[mon], y, today))
    if re.search(r"\btoday\b", q):
        out.append(today)
    if re.search(r"\byesterday\b", q):
        out.append(today - timedelta(days=1))
    return sorted({d for d in out if d is not None})


def _resolve(day: int, month: int, year: str, today: date) -> date | None:
    """A day and month without a year means the most recent such date up to today."""
    try:
        if year:
            return date(int(year), month, day)
        d = date(today.year, month, day)
        return d if d <= today else date(today.year - 1, month, day)
    except ValueError:
        return None


# --- retrieval -------------------------------------------------------------------------------


def _ist_day(ts: datetime) -> str:
    return ts.astimezone(IST).date().isoformat()


def _news_item(n: NewsItem) -> Item:
    summary = (n.summary or "").strip()
    text = n.title if not summary or summary.lower().startswith(n.title.lower()[:40]) else (
        f"{n.title}. {summary}")
    return Item(f"news:{n.url_hash[:16]}", "news", n.ticker, _ist_day(n.published_at), n.title,
                f"{text} (source: {n.source})", n.url)


def _filing_item(f: Filing) -> Item:
    return Item(f"filing:{f.id}", "filing", f.ticker, _ist_day(f.published_at), f.subject,
                f"NSE announcement: {f.subject}. {f.details or ''}", f.url)


def _verdict_item(v: VerdictRow, session: date | None) -> Item:
    day = session.isoformat() if session else _ist_day(v.created_at)
    approval = f", approval {v.approval}" if v.approval not in ("n/a", None) else ""
    return Item(f"verdict:{v.run_id}:{v.ticker}", "verdict", v.ticker, day,
                f"{v.ticker} {v.severity} alert, {day}",
                f"MarketPulse verdict for {v.ticker} on session {day}: severity {v.severity}, "
                f"direction {v.direction}{approval}. Headline: {v.headline} Rationale: "
                f"{v.rationale} Evidence: {', '.join(v.evidence_ids or [])}")


def _window(dates: list[date]) -> tuple[datetime, datetime] | None:
    """News and filings from the day before the first named date to the end of the last one."""
    if not dates:
        return None
    start = datetime.combine(min(dates) - timedelta(days=1), time(0, 0), tzinfo=IST)
    end = datetime.combine(max(dates) + timedelta(days=1), time(0, 0), tzinfo=IST)
    return start, end


def retrieve(s: Session, question: str, tickers: list[str], dates: list[date], mode: str,
             query_vec: list[float] | None, k: int = TOP_K) -> list[Item]:
    """Verdicts for the named tickers/dates (and the items they cited), then the most relevant
    news and filings, de-duplicated, at most `k` news/filings plus `MAX_VERDICTS` verdicts."""
    items: list[Item] = []
    seen: set[str] = set()

    def add(it: Item) -> None:
        if it.id not in seen:
            seen.add(it.id)
            items.append(it)

    # 1. Verdicts (only when the question names a ticker or a date).
    if tickers or dates:
        q = (select(VerdictRow, Run.session_date).join(Run, Run.run_id == VerdictRow.run_id)
             .where(Run.mode == mode, VerdictRow.severity.notin_(("error",))))
        if tickers:
            q = q.where(VerdictRow.ticker.in_(tickers))
        if dates:
            q = q.where(Run.session_date.in_(dates))
        rows = list(s.execute(q.order_by(Run.started_at.desc()).limit(40)))
        rows.sort(key=lambda r: (-SEVERITY_RANK.get(r[0].severity, 0),
                                 -(r[1].toordinal() if r[1] else 0)))
        picked, keys = [], set()
        for v, sd in rows:
            if (v.ticker, sd) in keys:  # the latest run per ticker and session
                continue
            keys.add((v.ticker, sd))
            picked.append((v, sd))
            if len(picked) >= MAX_VERDICTS:
                break
        evidence: list[str] = []
        for v, sd in picked:
            add(_verdict_item(v, sd))
            evidence += [e for e in (v.evidence_ids or []) if not e.startswith("bar:")]
        _add_by_ids(s, evidence[:k], add)

    # 2. News and filings by meaning (or keywords), filtered by ticker and date window.
    window = _window(dates)
    for model, make in ((NewsItem, _news_item), (Filing, _filing_item)):
        # Only this mode's companies: demo questions never see live items, and vice versa.
        q = (select(model).join(Watchlist, Watchlist.symbol == model.ticker)
             .where(Watchlist.is_demo.is_(mode == "demo")))
        if tickers:
            q = q.where(model.ticker.in_(tickers))
        if window:
            q = q.where(model.published_at >= window[0], model.published_at < window[1])
        if query_vec is not None:
            q = q.where(model.embedding.is_not(None)).order_by(
                model.embedding.cosine_distance(query_vec))
        else:
            q = _keyword_filter(q, model, question).order_by(model.published_at.desc())
        for row in s.scalars(q.limit(k)):
            add(make(row))
    verdicts = [i for i in items if i.kind == "verdict"]
    others = [i for i in items if i.kind != "verdict"]
    if query_vec is not None and others:
        others = _rerank(s, others, query_vec)
    return verdicts + others[:k]


def _add_by_ids(s: Session, ids: list[str], add: Any) -> None:
    """Fetch the news and filings a verdict cited (news ids carry a 16-char url_hash prefix)."""
    prefixes = [i.split(":", 1)[1] for i in ids if i.startswith("news:")]
    filing_ids = [int(i.split(":", 1)[1]) for i in ids if i.startswith("filing:")
                  and i.split(":", 1)[1].isdigit()]
    if prefixes:
        for n in s.scalars(select(NewsItem).where(
                func.left(NewsItem.url_hash, 16).in_(prefixes))):
            add(_news_item(n))
    if filing_ids:
        for f in s.scalars(select(Filing).where(Filing.id.in_(filing_ids))):
            add(_filing_item(f))


def _keyword_filter(q: Any, model: Any, question: str) -> Any:
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", question.lower()) if w not in _STOP][:8]
    if not words:
        return q
    col = NewsItem.title if model is NewsItem else Filing.subject
    return q.where(or_(*[col.ilike(f"%{w}%") for w in words]))


def _rerank(s: Session, items: list[Item], query_vec: list[float]) -> list[Item]:
    """Order mixed news and filings by distance to the question (verdict evidence included)."""
    dist: dict[str, float] = {}
    news = {i.id.split(":", 1)[1]: i.id for i in items if i.kind == "news"}
    fil = {int(i.id.split(":", 1)[1]): i.id for i in items if i.kind == "filing"}
    if news:
        for h, d in s.execute(select(func.left(NewsItem.url_hash, 16),
                                     NewsItem.embedding.cosine_distance(query_vec))
                              .where(func.left(NewsItem.url_hash, 16).in_(list(news)))):
            if d is not None:
                dist[news[h]] = float(d)
    if fil:
        for fid, d in s.execute(select(Filing.id, Filing.embedding.cosine_distance(query_vec))
                                .where(Filing.id.in_(list(fil)))):
            if d is not None:
                dist[fil[fid]] = float(d)
    return sorted(items, key=lambda i: dist.get(i.id, 9.0))


_STOP = {"what", "why", "when", "which", "with", "that", "this", "from", "about", "were", "have",
         "flagged", "alert", "alerts", "news", "there", "their", "they", "does", "show", "tell",
         "happen", "happened", "stock", "share", "shares", "today", "yesterday", "price"}


# --- prompt and answer -----------------------------------------------------------------------


def chat_prompt(question: str, items: list[Item]) -> str:
    """The chat prompt: rules, the question, and the retrieved items as untrusted data."""
    block = wrap_untrusted([{"id": i.id, "text": i.text, "kind": i.kind, "ticker": i.ticker,
                             "date": i.day} for i in items])
    return "\n\n".join([
        "You answer questions about MarketPulse, an educational NSE event monitor, using ONLY "
        "the stored items below (news headlines, NSE announcements and MarketPulse verdicts).",
        GUARDRAILS,
        "Answer in at most 5 sentences. Cite the ids you rely on inline in square brackets, e.g. "
        "[news:abc123], and list them in cited_ids. Explain what happened and why it was flagged; "
        "do not predict prices or say what anyone should do. If the items do not answer the "
        "question, set answerable to false and say so.",
        f"Question: {sanitize(question, 400)}",
        block,
    ])


def _rules_answer(items: list[Item], capped: bool) -> tuple[str, list[str]]:
    lead = ("The daily limit for model answers is reached, so here are the most relevant stored "
            "items:" if capped else "Here are the most relevant stored items:")
    lines = [lead] + [f"- [{i.id}] {i.day} {i.ticker}: {sanitize(i.title, 160)}" for i in items[:6]]
    return "\n".join(lines), [i.id for i in items[:6]]


def _clean_answer(text: str, allowed: set[str]) -> tuple[str, list[str]]:
    """Drop inline citations that were not retrieved; return the ids that remain in the text."""
    kept: list[str] = []

    def sub(m: re.Match[str]) -> str:
        cid = m.group(1).rstrip(".,;")
        if cid in allowed:
            kept.append(cid)
            return f"[{cid}]"
        return ""

    return re.sub(r"\s{2,}", " ", _ID.sub(sub, text)).strip(), kept


def llm_calls_today(s: Session, now: datetime | None = None) -> int:
    day = ist_date(now or utcnow())
    start = datetime.combine(day, time(0, 0), tzinfo=IST)
    return s.scalar(select(func.count()).select_from(ChatLog)
                    .where(ChatLog.asked_at >= start, ChatLog.method == "llm")) or 0


def answer(
    s: Session,
    question: str,
    *,
    chain: Sequence[LLMClient] = (),
    embedder: Embedder | None = None,
    user_email: str | None = None,
    mode: str | None = None,
    today: date | None = None,
    log_it: bool = True,
) -> ChatResult:
    """Answer one question from stored items and record it in `chat_log`."""
    settings = get_settings()
    mode = mode or settings.mode
    question = (question or "").strip()[:500]
    result = _answer(s, question, chain, embedder, mode, today or ist_date(utcnow()),
                     settings.chat_daily_llm_cap)
    if log_it:
        s.add(ChatLog(asked_at=utcnow(), user_email=user_email, question=question,
                      answer=result.answer, cited_ids=[c["id"] for c in result.citations],
                      method=result.method, model=result.model, refused=result.refused,
                      tokens_in=result.tokens_in, tokens_out=result.tokens_out))
        s.flush()
    return result


def _answer(s: Session, question: str, chain: Sequence[LLMClient], embedder: Embedder | None,
            mode: str, today: date, cap: int) -> ChatResult:
    if not question:
        return ChatResult(CANNOT_ANSWER, method="none")
    if is_advice_request(question):
        return ChatResult(REFUSAL, method="refusal", refused=True)
    watch = list(s.scalars(select(Watchlist).where(Watchlist.is_demo.is_(mode == "demo"))))
    tickers, dates = find_tickers(question, watch), find_dates(question, today)
    vector = embed_query(question, embedder) if embedder is not None else None  # None: keywords
    items = retrieve(s, question, tickers, dates, mode, vector)
    base = dict(tickers=tickers, dates=[d.isoformat() for d in dates])
    if not items:
        return ChatResult(NO_ITEMS, method="none", **base)
    by_id = {i.id: i for i in items}
    capped = bool(chain) and llm_calls_today(s) >= cap
    use = [] if capped else list(chain)
    rules_text, rules_ids = _rules_answer(items, capped)
    res = call_structured(use, chat_prompt(question, items), ChatAnswer,
                          lambda: ChatAnswer(answer=rules_text, cited_ids=rules_ids),
                          purpose="chat")
    out: ChatAnswer = res.value
    text, inline = _clean_answer(out.answer, set(by_id))
    cited = list(dict.fromkeys([c for c in out.cited_ids if c in by_id] + inline))
    if res.method == "llm" and (not out.answerable or not cited):
        text, cited = CANNOT_ANSWER, []
    if is_advice_request(text):  # a model answer that drifts into advice is replaced
        text, cited = REFUSAL, []
        result = ChatResult(text, method=res.method, model=res.model, refused=True, **base)
    else:
        result = ChatResult(text, [by_id[c].public() for c in cited], res.method, res.model,
                            **base)
    result.tokens_in = sum(c.tokens_in for c in res.calls)
    result.tokens_out = sum(c.tokens_out for c in res.calls)
    return result
