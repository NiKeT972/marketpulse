"""SQLAlchemy 2 models for the data model in DESIGN §5.

All timestamp columns use `UTCDateTime`, which stores `timestamptz` and refuses naive values (F13).
Phase 2 adds the pipeline tables (§4A) and Phase 3 the forecasting tables (§4B).
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

EMBED_DIM = 384


class UTCDateTime(TypeDecorator):
    """A `timestamptz` column that rejects naive datetimes and always returns UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"naive datetime {value!r} cannot be stored; use an aware value")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        return value.astimezone(timezone.utc) if value is not None else None


class Base(DeclarativeBase):
    pass


class Watchlist(Base):
    __tablename__ = "watchlist"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    yf_symbol: Mapped[str | None] = mapped_column(String(40))
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    must_match: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    kind: Mapped[str] = mapped_column(String(10), default="equity", server_default="equity")


class EtlRun(Base):
    """One pipeline run (DESIGN §4A). `counts` holds rows in/out per stage."""

    __tablename__ = "etl_runs"

    etl_run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(64), index=True)
    run_type: Mapped[str] = mapped_column(String(20))
    session_date: Mapped[date | None] = mapped_column(Date, index=True)
    mode: Mapped[str] = mapped_column(String(10), default="live")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(20))
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class DqResult(Base):
    __tablename__ = "dq_results"

    etl_run_id: Mapped[str] = mapped_column(ForeignKey("etl_runs.etl_run_id"), primary_key=True)
    check_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)  # "*" for feed-wide checks
    level: Mapped[str] = mapped_column(String(10))  # error | warn
    passed: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class Quarantine(Base):
    __tablename__ = "quarantine"
    __table_args__ = (UniqueConstraint("source", "natural_key", "etl_run_id", name="uq_quarantine"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    etl_run_id: Mapped[str] = mapped_column(ForeignKey("etl_runs.etl_run_id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    natural_key: Mapped[str] = mapped_column(Text)
    check_id: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text)
    row: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class RawPayload(Base):
    """Raw source responses, kept 30 days so a run can be replayed."""

    __tablename__ = "raw_payloads"

    source: Mapped[str] = mapped_column(String(40), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, primary_key=True)
    etl_run_id: Mapped[str] = mapped_column(ForeignKey("etl_runs.etl_run_id"), index=True)
    url: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[str] = mapped_column(Text)


class FeatureDaily(Base):
    """Per-ticker daily features. Returns in percent, variances in percent squared."""

    __tablename__ = "features_daily"

    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    log_ret: Mapped[float | None] = mapped_column(Float)
    sq_ret: Mapped[float | None] = mapped_column(Float)
    parkinson_var: Mapped[float | None] = mapped_column(Float)
    rv_5: Mapped[float | None] = mapped_column(Float)
    rv_22: Mapped[float | None] = mapped_column(Float)
    india_vix: Mapped[float | None] = mapped_column(Float)
    is_ex_date: Mapped[bool] = mapped_column(Boolean, default=False)


class VolForecast(Base):
    """One volatility forecast (DESIGN §4B). `day` is the first day forecast; `fitted_through` the
    last day of data the model saw, always before `day` (no look-ahead, rule 9). `sigma2_hat` is the
    daily variance in percent squared; for horizon 5 it is the mean over the five days."""

    __tablename__ = "vol_forecasts"
    __table_args__ = (CheckConstraint("fitted_through < day", name="ck_vol_forecasts_no_lookahead"),)

    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    model: Mapped[str] = mapped_column(String(20), primary_key=True)
    horizon: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    sigma2_hat: Mapped[float] = mapped_column(Float)
    fitted_through: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class BacktestResult(Base):
    """Out-of-sample scores per ticker and model, as of `window_end`."""

    __tablename__ = "backtest_results"

    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), primary_key=True)
    model: Mapped[str] = mapped_column(String(20), primary_key=True)
    window_end: Mapped[date] = mapped_column(Date, primary_key=True)
    n: Mapped[int] = mapped_column(Integer)
    qlike: Mapped[float | None] = mapped_column(Float)  # vs Parkinson variance (headline)
    qlike_sq: Mapped[float | None] = mapped_column(Float)  # vs squared returns
    qlike_60: Mapped[float | None] = mapped_column(Float)  # trailing 60 sessions (champion pick)
    rmse_vol: Mapped[float | None] = mapped_column(Float)
    var95_breach_rate: Mapped[float | None] = mapped_column(Float)
    kupiec_p: Mapped[float | None] = mapped_column(Float)
    dm_stat_vs_ewma: Mapped[float | None] = mapped_column(Float)
    dm_p: Mapped[float | None] = mapped_column(Float)
    is_champion: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Run(Base):
    __tablename__ = "runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_type: Mapped[str] = mapped_column(String(20))
    session_date: Mapped[date | None] = mapped_column(Date)
    trigger: Mapped[str] = mapped_column(String(20), default="cli")
    mode: Mapped[str] = mapped_column(String(10), default="demo")
    status: Mapped[str] = mapped_column(String(20), index=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revisions: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    token_usage: Mapped[dict | None] = mapped_column(JSONB)  # per-model calls/tokens/fallbacks
    error: Mapped[str | None] = mapped_column(Text)
    graph_version: Mapped[str] = mapped_column(String(20))
    brief_md: Mapped[str | None] = mapped_column(Text)


class PriceBar(Base):
    __tablename__ = "price_bars"

    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    adj_close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(20))
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime)


class NewsItem(Base):
    __tablename__ = "news_items"

    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), index=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(200))
    tier: Mapped[int] = mapped_column(SmallInteger)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    first_seen_run: Mapped[str] = mapped_column(ForeignKey("etl_runs.etl_run_id"), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))


class Filing(Base):
    __tablename__ = "filings"
    __table_args__ = (UniqueConstraint("ticker", "url", "published_at", name="uq_filings_natural"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("watchlist.symbol"), index=True)
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime)
    source: Mapped[str] = mapped_column(String(20), default="nse_rss", server_default="nse_rss")
    subject: Mapped[str] = mapped_column(Text)
    details: Mapped[str | None] = mapped_column(Text)
    event_hint: Mapped[str | None] = mapped_column(String(40))
    ex_date: Mapped[date | None] = mapped_column(Date)
    first_seen_run: Mapped[str] = mapped_column(ForeignKey("etl_runs.etl_run_id"), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM))


class FindingRow(Base):
    __tablename__ = "findings"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    agent: Mapped[str] = mapped_column(String(20), primary_key=True)
    signal: Mapped[str] = mapped_column(String(20))
    impact: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text)
    event_type: Mapped[str | None] = mapped_column(String(40))
    evidence_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    method: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class VerdictRow(Base):
    __tablename__ = "verdicts"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    severity: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)
    headline: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    event_type: Mapped[str | None] = mapped_column(String(40))
    evidence_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    already_alerted: Mapped[bool] = mapped_column(Boolean, default=False)
    approval: Mapped[str] = mapped_column(String(20), default="n/a")
    decided_by: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    method: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class AlertLog(Base):
    __tablename__ = "alert_log"

    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"))
    severity: Mapped[str] = mapped_column(String(20))
    sent_to: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Label(Base):
    __tablename__ = "labels"

    item_type: Mapped[str] = mapped_column(String(20), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    true_signal: Mapped[str | None] = mapped_column(String(20))
    impact: Mapped[str | None] = mapped_column(String(20))
    event_type: Mapped[str | None] = mapped_column(String(40))
    labelled_at: Mapped[datetime] = mapped_column(UTCDateTime)
    split: Mapped[str] = mapped_column(String(10), default="test", server_default="test")  # dev|test
    labelled_by: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)


class ChatLog(Base):
    """One question to the chat agent and what it answered (Phase 7)."""

    __tablename__ = "chat_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asked_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    user_email: Mapped[str | None] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    cited_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    method: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    refused: Mapped[bool] = mapped_column(Boolean, default=False)


class EvalReport(Base):
    """One run of the evaluation scripts (DESIGN §11); the Metrics page shows the latest."""

    __tablename__ = "eval_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    mode: Mapped[str] = mapped_column(String(10))
    report: Mapped[dict] = mapped_column(JSONB)


class AppUser(Base):
    __tablename__ = "app_users"

    email: Mapped[str] = mapped_column(String(200), primary_key=True)
    role: Mapped[str] = mapped_column(String(10))
