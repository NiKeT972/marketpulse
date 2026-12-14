"""Settings helpers: the libpq URL handed to the LangGraph checkpointer."""

from __future__ import annotations

import psycopg.conninfo

from app.config import Settings


def test_psycopg_url_drops_the_driver() -> None:
    s = Settings(database_url="postgresql+psycopg://u:pw@localhost:5432/db")
    assert s.psycopg_url == "postgresql://u:pw@localhost:5432/db"


def test_psycopg_url_encodes_special_characters_in_the_password() -> None:
    # A raw "?" makes libpq read the rest of the URL as query parameters.
    s = Settings(database_url="postgresql+psycopg://postgres.ref:a?b#c/d@pooler.example.com:5432/postgres")
    parts = psycopg.conninfo.conninfo_to_dict(s.psycopg_url)
    assert parts["password"] == "a?b#c/d"
    assert parts["host"] == "pooler.example.com"
    assert parts["user"] == "postgres.ref"
    assert parts["dbname"] == "postgres"
