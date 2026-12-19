"""The missed-run watchdog and the non-destructive watchlist seed."""

from datetime import date, datetime, timezone

import pytest

from app.db.models import Run, Watchlist
from app.db.session import session_scope
from app.watchdog import alert_text, check_session

pytestmark = pytest.mark.db

DAY = date(2026, 12, 17)  # a Thursday, NSE open
NOW = datetime(2026, 12, 17, 14, 0, tzinfo=timezone.utc)


def _run(run_id: str, status: str, run_type: str = "post_close", mode: str = "live") -> Run:
    return Run(run_id=run_id, run_type=run_type, session_date=DAY, mode=mode, status=status,
               started_at=NOW, graph_version="x")


def test_missed_session_lists_its_attempts(db):
    with session_scope() as s:
        s.add_all([_run("a", "missed_late"), _run("b", "missed_late"), _run("c", "failed"),
                   _run("d", "done", run_type="pre_market"), _run("e", "done", mode="demo")])
    with session_scope() as s:
        c = check_session(s, "post_close", DAY)
    assert c.missed and c.attempts == {"missed_late": 2, "failed": 1}
    subject, body = alert_text(c, "https://dash.example/")
    assert "post-close" in subject and "Thu 17 Dec 2026" in subject
    assert "2× missed late" in body and "1× failed" in body
    assert "https://dash.example/pipeline" in body and "Not investment advice" in body


def test_covered_paused_and_holiday_sessions_do_not_alert(db):
    with session_scope() as s:
        s.add_all([_run("a", "missed_late"), _run("b", "paused")])  # paused = waiting for approval
    with session_scope() as s:
        assert check_session(s, "post_close", DAY).status == "covered"
        assert check_session(s, "pre_market", DAY).missed  # nothing at all for pre-market
        assert check_session(s, "post_close", date(2026, 12, 25)).status == "holiday"
        assert check_session(s, "post_close", date(2026, 12, 19)).status == "holiday"  # Saturday


def test_no_attempt_at_all_says_the_scheduler_did_not_start(db):
    with session_scope() as s:
        c = check_session(s, "post_close", DAY)
    assert c.missed and c.attempts == {}
    assert "did not start the workflow" in alert_text(c)[1]


def test_watchdog_command_emails_once_when_missed(db, monkeypatch, capsys):
    from app import cli
    from app.agents.reporter import ConsoleEmailer

    out = ConsoleEmailer()
    monkeypatch.setattr("app.emailer.default_emailer", lambda settings: out)
    monkeypatch.setenv("OWNER_EMAIL", "owner@example.com")
    monkeypatch.setenv("RESEND_API_KEY", "test-key-not-used")  # strict secret check on CI; emailer is faked
    monkeypatch.setenv("MODE", "live")
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        assert cli.main(["watchdog", "--type", "post_close", "--date", DAY.isoformat()]) == 0
        assert "missed" in capsys.readouterr().out
        assert len(out.outbox) == 1 and out.outbox[0][0] == "owner@example.com"
        with session_scope() as s:
            s.add(_run("z", "done"))
        assert cli.main(["watchdog", "--type", "post_close", "--date", DAY.isoformat()]) == 0
        assert len(out.outbox) == 1  # covered now: no second email
    finally:
        get_settings.cache_clear()


def test_seed_keeps_the_owners_choices(db):
    from app import cli

    assert cli.main(["seed", "watchlist"]) == 0
    with session_scope() as s:
        assert s.get(Watchlist, "CIPLA").active is False and s.get(Watchlist, "TCS").active is True
        s.get(Watchlist, "CIPLA").active = True   # the owner swaps CIPLA in for TCS
        s.get(Watchlist, "TCS").active = False
    assert cli.main(["seed", "watchlist"]) == 0  # e.g. the setup-database workflow again
    with session_scope() as s:
        assert s.get(Watchlist, "CIPLA").active is True and s.get(Watchlist, "TCS").active is False
        assert s.query(Watchlist).filter(Watchlist.is_demo.is_(False)).count() == 51  # 50 + India VIX
