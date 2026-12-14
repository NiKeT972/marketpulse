"""Pydantic contracts for everything that flows through the graph.

By design (F19, SEBI boundary) no schema has a field for buy/sell/hold calls, price targets or
position sizing, and every LLM-facing schema forbids extra fields, so a model cannot smuggle one in.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Signal = Literal["positive", "negative", "neutral", "mixed"]
Impact = Literal["none", "low", "medium", "high"]
Severity = Literal["none", "low", "medium", "high", "error"]
Direction = Literal["up", "down", "mixed", "none"]
Agent = Literal["news", "filings", "quant"]
Method = Literal["llm", "rules", "code", "error"]
Approval = Literal["n/a", "pending", "approved", "rejected", "expired"]

IMPACT_RANK: dict[str, int] = {"none": 0, "low": 1, "medium": 2, "high": 3, "error": -1}

EventType = Literal[
    "results",
    "dividend",
    "bonus",
    "split",
    "demerger",
    "order_win",
    "acquisition",
    "fund_raise",
    "rating",
    "management_change",
    "regulatory",
    "litigation",
    "board_meeting",
    "other",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- LLM-facing outputs (validated; Phase 4 wires real models) -------------------------------


class NewsAnalysis(Strict):
    """What the news analyst returns for one ticker's new headlines."""

    signal: Signal
    impact: Impact
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str = Field(max_length=600)
    cited_ids: list[str] = Field(default_factory=list, max_length=20)


class FilingAnalysis(Strict):
    """What the filings analyst returns for one ticker's new NSE announcements."""

    event_type: EventType
    signal: Signal
    impact: Impact
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str = Field(max_length=600)
    cited_ids: list[str] = Field(default_factory=list, max_length=20)


class CriticReview(Strict):
    """What the critic returns for one ticker."""

    severity: Literal["none", "low", "medium", "high"]
    direction: Direction
    confidence: float = Field(ge=0.0, le=1.0)
    headline: str = Field(max_length=200)
    rationale: str = Field(max_length=1200)
    revise_agent: Literal["news", "filings"] | None = None
    revise_feedback: str | None = Field(default=None, max_length=400)


# --- Graph records ---------------------------------------------------------------------------


class NewsInput(Strict):
    id: str
    title: str
    summary: str | None = None
    source: str
    tier: int
    published_at: str


class FilingInput(Strict):
    id: str
    subject: str
    details: str | None = None
    event_hint: str | None = None
    ex_date: str | None = None
    published_at: str


class QuantMetrics(Strict):
    """Price metrics computed in code from adjusted closes (F16)."""

    session_date: str
    close: float
    adj_close: float
    log_return: float
    sigma: float | None
    shock: float | None
    volume_ratio: float | None
    is_ex_date: bool
    evidence_id: str
    sigma_model: str | None = None  # the forecast behind `sigma` (champion, DESIGN §4B)
    regime_high: bool | None = None  # 5-day forecast above its own 1-year 90th percentile
    sigma5_pct: float | None = None
    sigma5_p90_pct: float | None = None


class Bundle(Strict):
    """Everything one ticker's analysts may see in one run."""

    ticker: str
    name: str
    session_date: str
    metrics: QuantMetrics | None = None
    news: list[NewsInput] = Field(default_factory=list)
    filings: list[FilingInput] = Field(default_factory=list)
    stale: bool = False
    error: str | None = None

    def allowed_ids(self, agent: str) -> set[str]:
        if agent == "news":
            return {n.id for n in self.news}
        if agent == "filings":
            return {f.id for f in self.filings}
        return {self.metrics.evidence_id} if self.metrics else set()


class Finding(Strict):
    """One analyst attempt for one ticker. The latest attempt per (ticker, agent) wins."""

    ticker: str
    agent: Agent
    signal: Signal
    impact: Impact
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    event_type: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    attempt: int = 1
    method: Method
    model: str | None = None


class Verdict(Strict):
    """The critic's decision for one ticker in one run."""

    ticker: str
    severity: Severity
    direction: Direction
    confidence: float = Field(ge=0.0, le=1.0)
    headline: str
    rationale: str
    event_type: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    fingerprint: str | None = None
    already_alerted: bool = False
    approval: Approval = "n/a"
    method: Method = "rules"
    model: str | None = None


class RevisionRequest(Strict):
    ticker: str
    agent: Literal["news", "filings"]
    feedback: str
