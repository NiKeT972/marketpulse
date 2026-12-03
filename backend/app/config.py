"""Application settings, read from the environment and an optional `.env` file.

Secrets are only ever read from the environment; `.env.example` lists the names.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    owner_email: str | None = None

    approval_threshold: Literal["medium", "high"] = "high"
    max_concurrency: int = 2

    @property
    def psycopg_url(self) -> str:
        """The database URL in the plain libpq form the LangGraph checkpointer expects."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings. Tests call `get_settings.cache_clear()` after changing env."""
    return Settings()
