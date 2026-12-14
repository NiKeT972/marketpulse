"""Email brief: HTML rendering, the Resend call, and the choice of emailer."""

from __future__ import annotations

import json

import httpx
import pytest

from app import emailer as em
from app.agents.reporter import ConsoleEmailer
from app.config import NOT_ADVICE_FOOTER, Settings

BRIEF = "\n".join([
    "# MarketPulse · post-close · 11 Dec · 1 high",
    "",
    "## Alerts",
    "- **NTPC** · high · positive: Wins <big> order _Evidence: n1. Verdict by llm._",
    "",
    "---",
    NOT_ADVICE_FOOTER,
])


def test_brief_html_renders_the_brief_subset_and_escapes_text() -> None:
    out = em.brief_html(BRIEF, dashboard_url="https://example.app")
    assert "<h1" in out and "<h2" in out and "<li" in out and "<hr" in out
    assert "<strong>NTPC</strong>" in out
    assert "&lt;big&gt;" in out and "<big>" not in out  # untrusted headline text is escaped
    assert "<em" in out and "Evidence: n1." in out
    assert NOT_ADVICE_FOOTER in out
    assert 'href="https://example.app"' in out


def test_brief_html_adds_the_footer_if_missing() -> None:
    assert NOT_ADVICE_FOOTER in em.brief_html("# Quiet day")


def test_resend_emailer_posts_html_and_text(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def fake_post(url, json=None, timeout=None, headers=None):  # noqa: A002
        seen.update(url=url, body=json, headers=headers)
        return httpx.Response(200, text='{"id":"e1"}')

    monkeypatch.setattr(em.httpx, "post", fake_post)
    em.ResendEmailer(api_key="test-key").send("owner@example.com", "Subject", BRIEF)
    assert seen["url"] == em.RESEND_URL
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["body"]["to"] == ["owner@example.com"]
    assert seen["body"]["text"] == BRIEF and "<html>" in seen["body"]["html"]


def test_resend_emailer_raises_on_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(em.httpx, "post", lambda *a, **k: httpx.Response(403, text="domain not verified"))
    with pytest.raises(em.EmailError, match="403"):
        em.ResendEmailer(api_key="k").send("o@example.com", "s", BRIEF)


def test_default_emailer_needs_key_owner_and_live_mode() -> None:
    live = dict(mode="live", resend_api_key="k", owner_email="o@example.com")
    assert isinstance(em.default_emailer(Settings(**live)), em.ResendEmailer)
    assert isinstance(em.default_emailer(Settings(**{**live, "mode": "demo"})), ConsoleEmailer)
    assert isinstance(em.default_emailer(Settings(**{**live, "resend_api_key": None})), ConsoleEmailer)
    assert isinstance(em.default_emailer(Settings(**{**live, "owner_email": None})), ConsoleEmailer)


def test_payload_is_json_serialisable() -> None:
    json.dumps({"html": em.brief_html(BRIEF)})
