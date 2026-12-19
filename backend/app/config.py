"""Application settings, read from the environment and an optional `.env` file.

Secrets are only ever read from the environment; `.env.example` lists the names.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

DEFAULT_DB_URL = "postgresql+psycopg://marketpulse:marketpulse@localhost:5432/marketpulse"

NOT_ADVICE_FOOTER = "Educational project. Not investment advice."


class Settings(BaseSettings):
    """Runtime configuration. Field names map to upper-case environment variables."""

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    mode: Literal["demo", "live"] = "demo"
    database_url: str = DEFAULT_DB_URL

    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "marketpulse"
    resend_api_key: SecretStr | None = None
    resend_from: str | None = None  # default: Resend's test sender (delivers to the account owner only)
    owner_email: str | None = None
    dashboard_url: str | None = None  # linked from the email brief

    # Phase 6: browser origins allowed to call the API (comma-separated), e.g. the Vercel URLs.
    allowed_origins: str = "http://localhost:3000"

    # Phase 5: API auth and the expiry job. SUPABASE_URL gives the JWKS endpoint for the new
    # asymmetric signing keys; SUPABASE_JWT_SECRET (legacy HS256) is accepted too while it exists.
    supabase_url: str | None = None
    supabase_jwt_secret: SecretStr | None = None
    internal_cron_secret: SecretStr | None = None

    langsmith_tracing: bool = True  # traces go to LangSmith only when a key is set as well

    approval_threshold: Literal["medium", "high"] = "high"
    max_concurrency: int = 2

    # LLM budget per run (DESIGN §9.1): analyst model under 30K tokens, critic model under 15K;
    # overflow models capped. The original 8B/70B Llama models were retired on Groq (11 Dec 2026).
    budget_analyst_tokens: int = 30_000  # 25K was 97% used on a full day (11 Dec)
    budget_critic_tokens: int = 15_000
    budget_overflow_tokens: int = 30_000
    critic_llm_max_tickers: int = 6
    budget_eval_tokens: int = 400_000  # per model for `eval run`: one call per labelled item
    use_llm: bool = True  # False forces the rules path (tests, offline runs)

    # Phase 7: embeddings (fastembed bge-small-en) and the chat agent.
    embed_enabled: bool = True  # False: no embeddings (tests); chat falls back to keyword search
    embed_model: str = "BAAI/bge-small-en-v1.5"
    # The model needs ~220MB more RAM than the API itself: too much for Render's 512MB free plan.
    # Off: the API's chat retrieves by ticker, date and keywords; ETL jobs still embed.
    api_embed: bool = False
    chat_daily_llm_cap: int = 15  # DESIGN §9.1: up to 15 chat questions a day on the 70B-class model

    @property
    def psycopg_url(self) -> str:
        """The database URL in the plain libpq form the LangGraph checkpointer expects.

        SQLAlchemy accepts a password with raw special characters (`?`, `#`, `/`), but libpq
        does not, so the URL is re-rendered with the password percent-encoded.
        """
        url = make_url(self.database_url).set(drivername="postgresql")
        return url.render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings. Tests call `get_settings.cache_clear()` after changing env."""
    return Settings()
