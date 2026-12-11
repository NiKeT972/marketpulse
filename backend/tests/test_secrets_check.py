"""Fail-fast secret checks for the cloud (Phase 5)."""

import pytest

from app import secrets_check
from app.secrets_check import MissingSecrets, check, missing, strict


def test_strict_only_in_the_cloud(monkeypatch):
    for k in ("CI", "RENDER", "STRICT_SECRETS"):
        monkeypatch.delenv(k, raising=False)
    assert not strict()
    monkeypatch.setenv("RENDER", "true")
    assert strict()


def test_missing_treats_blank_as_unset():
    assert missing(("A", "B", "C"), {"A": "x", "B": "  "}) == ["B", "C"]


def test_check_names_the_missing_secret_without_values(capsys):
    env = {"DATABASE_URL": "postgresql://secret-value@host/db"}
    with pytest.raises(MissingSecrets) as exc:
        check("run:live", env, force=True)
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "GROQ_API_KEY" in err and "secret-value" not in err and "DATABASE_URL" not in err


def test_check_passes_and_is_silent_locally(monkeypatch):
    check("run:live", {"DATABASE_URL": "x", "GROQ_API_KEY": "y"}, force=True)
    for k in ("CI", "RENDER", "STRICT_SECRETS"):
        monkeypatch.delenv(k, raising=False)
    check("run:live", {})  # not strict: no error


def test_every_cli_command_has_requirements():
    for purpose in ("run:live", "run:demo", "etl", "forecast", "db", "expire-overdue", "api"):
        assert "DATABASE_URL" in secrets_check.REQUIRED[purpose]
