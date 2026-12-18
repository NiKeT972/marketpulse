"""Shared fixtures. DB tests use TEST_DATABASE_URL (default: the local docker-compose database)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://marketpulse:marketpulse@localhost:5432/marketpulse_test",
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["MODE"] = "demo"
os.environ.pop("OWNER_EMAIL", None)
os.environ["USE_LLM"] = "false"  # tests never call a real model
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["EMBED_ENABLED"] = "false"  # tests inject a fake embedder; no model download
for _k in ("GROQ_API_KEY", "GEMINI_API_KEY", "LANGSMITH_API_KEY"):
    os.environ.pop(_k, None)

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

DOMAIN_TABLES = ["chat_log", "eval_reports", "alert_log", "verdicts", "findings", "news_items", "filings", "price_bars",
                 "labels", "app_users", "runs", "watchlist", "dq_results", "quarantine",
                 "raw_payloads", "features_daily", "etl_runs", "vol_forecasts",
                 "backtest_results"]
CHECKPOINT_TABLES = ["checkpoint_writes", "checkpoint_blobs", "checkpoints"]


@pytest.fixture(scope="session")
def migrated_db():
    """Bring the test database to the latest migration once per session."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db.session import get_engine

    try:
        with get_engine().connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"test database unreachable at {TEST_DB} ({exc}); run `make dev-db`")
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.attributes["url"] = TEST_DB
    command.upgrade(cfg, "head")
    return TEST_DB


@pytest.fixture
def db(migrated_db):
    """A clean database for one test."""
    from sqlalchemy import inspect, text

    from app.db.session import get_engine

    eng = get_engine()
    existing = set(inspect(eng).get_table_names())
    tables = [t for t in DOMAIN_TABLES + CHECKPOINT_TABLES if t in existing]
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield eng
