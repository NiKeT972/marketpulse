"""Email delivery for the brief: Resend in the cloud, the console everywhere else.

The brief is written as a small, fixed subset of markdown by `app.agents.reporter`. `brief_html`
turns exactly that subset into a plain, inline-styled HTML email (no markdown library, no remote
images, every line escaped first). A failed send never fails the run: the reporter catches it,
leaves the alerts unlogged so the next run can send them, and records the failure on the run.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass

import httpx

from app.config import NOT_ADVICE_FOOTER, Settings

log = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_FROM = "MarketPulse <onboarding@resend.dev>"  # Resend's test sender: delivers to the account owner only

_NAVY = "#0b1f3a"
_INK = "#1f2937"
_MUTED = "#6b7280"


def _inline(text: str) -> str:
    """Escape, then apply the two inline styles the brief uses: **bold** and _italic_."""
    out = html.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![\w])_(.+?)_(?![\w])", r'<em style="color:%s">\1</em>' % _MUTED, out)
    return out


def brief_html(body_md: str, dashboard_url: str | None = None) -> str:
    """Render the reporter's markdown brief as an HTML email."""
    parts: list[str] = []
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            parts.append("</ul>")
            in_list = False

    for raw in body_md.splitlines():
        line = raw.rstrip()
        if line.startswith("- "):
            if not in_list:
                parts.append('<ul style="padding-left:18px;margin:6px 0 14px">')
                in_list = True
            parts.append(f'<li style="margin:0 0 8px">{_inline(line[2:])}</li>')
            continue
        close_list()
        if not line:
            continue
        if line.startswith("# "):
            parts.append(f'<h1 style="font-size:18px;color:{_NAVY};margin:0 0 12px">{_inline(line[2:])}</h1>')
        elif line.startswith("## "):
            parts.append(f'<h2 style="font-size:15px;color:{_NAVY};margin:18px 0 6px">{_inline(line[3:])}</h2>')
        elif line == "---":
            parts.append('<hr style="border:none;border-top:1px solid #e5e7eb;margin:18px 0">')
        else:
            parts.append(f'<p style="margin:0 0 10px">{_inline(line)}</p>')
    close_list()
    if NOT_ADVICE_FOOTER not in body_md:  # the reporter always adds it; never send without it
        parts.append(f'<p style="color:{_MUTED}">{NOT_ADVICE_FOOTER}</p>')
    link = (f'<p style="margin:14px 0 0"><a href="{html.escape(dashboard_url)}" style="color:{_NAVY}">'
            "Open the dashboard</a></p>") if dashboard_url else ""
    return ('<!doctype html><html><body style="margin:0;background:#f3f5f9">'
            '<div style="max-width:640px;margin:0 auto;padding:24px;background:#ffffff;'
            f'font-family:Segoe UI,Arial,sans-serif;font-size:14px;line-height:1.5;color:{_INK}">'
            + "".join(parts) + link + "</div></body></html>")


class EmailError(RuntimeError):
    """The provider refused or could not be reached."""


@dataclass
class ResendEmailer:
    """Sends the brief through Resend's HTTP API."""

    api_key: str
    sender: str = DEFAULT_FROM
    dashboard_url: str | None = None
    name: str = "resend"
    timeout: float = 20.0

    def send(self, to: str, subject: str, body_md: str) -> None:
        payload = {"from": self.sender, "to": [to], "subject": subject,
                   "html": brief_html(body_md, self.dashboard_url), "text": body_md}
        try:
            r = httpx.post(RESEND_URL, json=payload, timeout=self.timeout,
                           headers={"Authorization": f"Bearer {self.api_key}"})
        except httpx.HTTPError as exc:
            raise EmailError(f"resend unreachable: {type(exc).__name__}") from exc
        if r.status_code >= 300:
            raise EmailError(f"resend refused the email: HTTP {r.status_code} {r.text[:200]}")
        log.info("brief sent to %s via resend: %s", to, subject)


def default_emailer(settings: Settings):
    """Resend when a key and an owner address are set and the mode is live; else the console."""
    from app.agents.reporter import ConsoleEmailer

    key = settings.resend_api_key.get_secret_value() if settings.resend_api_key else ""
    if key and settings.owner_email and settings.mode == "live":
        return ResendEmailer(api_key=key, sender=settings.resend_from or DEFAULT_FROM,
                             dashboard_url=settings.dashboard_url)
    return ConsoleEmailer()
