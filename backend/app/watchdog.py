"""Missed-run watchdog: after a session's start window has closed, email the owner if no run
covered it.

GitHub's free cron can start runs hours late, and a late start is skipped on purpose
(`missed_late`), so a session can pass with no analysis and nobody noticing. The `watchdog`
workflow calls `check_session` once per session (after 09:10 IST for pre-market, after 19:00 IST
for post-close) and sends one short email when the session was not covered. Non-trading days are
skipped. The email names attempt statuses only; it never carries verdicts.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar import is_trading_day
from app.config import NOT_ADVICE_FOOTER
from app.db.models import Run

COVERED = ("done", "paused", "expired")  # the analysis finished (paused = waiting for approval)
LABEL = {"pre_market": "pre-market", "post_close": "post-close"}


@dataclass
class SessionCheck:
    run_type: str
    session_date: date
    status: str  # "covered" | "missed" | "holiday"
    attempts: dict[str, int]  # status -> count of attempts for this session

    @property
    def missed(self) -> bool:
        return self.status == "missed"


def check_session(s: Session, run_type: str, session_date: date, mode: str = "live") -> SessionCheck:
    """Was this session analysed? Looks only at runs stored for that session and mode."""
    if not is_trading_day(session_date):
        return SessionCheck(run_type, session_date, "holiday", {})
    statuses = list(s.scalars(select(Run.status).where(
        Run.mode == mode, Run.run_type == run_type, Run.session_date == session_date)))
    attempts = dict(Counter(statuses))
    covered = any(st in COVERED for st in statuses)
    return SessionCheck(run_type, session_date, "covered" if covered else "missed", attempts)


def alert_text(c: SessionCheck, dashboard_url: str | None = None) -> tuple[str, str]:
    """Subject and markdown body for a missed session."""
    label = LABEL.get(c.run_type, c.run_type)
    day = c.session_date.strftime("%a %d %b %Y")
    subject = f"MarketPulse: the {label} run for {day} did not happen"
    if c.attempts:
        tried = ", ".join(f"{n}× {st.replace('_', ' ')}" for st, n in sorted(c.attempts.items()))
        what = f"Attempts recorded: {tried}."
    else:
        what = "No attempt was recorded at all: the scheduler did not start the workflow."
    hints = [
        "- **missed late**: the workflow started after its window. Check the cron-job.org timer "
        "(docs/SCHEDULER.md).",
        "- **failed**: open the run in GitHub Actions and read the error.",
        "- You can start it by hand: Actions, then the run workflow, then **Run workflow**.",
    ]
    lines = [f"# {subject}", "", what, "", "## What to check", *hints, ""]
    if dashboard_url:
        lines += [f"Pipeline page: {dashboard_url.rstrip('/')}/pipeline", ""]
    lines += ["---", NOT_ADVICE_FOOTER]
    return subject, "\n".join(lines)
