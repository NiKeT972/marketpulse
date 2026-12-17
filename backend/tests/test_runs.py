"""End-to-end runs against Postgres with the Postgres checkpointer (F1, F2, F4, F8, F10, F17, F20)."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select, text

from app import runner
from app.agents import graph as graph_mod
from app.agents.graph import Deps
from app.agents.reporter import ConsoleEmailer
from app.db.models import AlertLog, Filing, FindingRow, NewsItem, PriceBar, Run, VerdictRow
from app.db.session import session_scope
from app.demo import fixtures as demo

pytestmark = pytest.mark.db
TODAY = date(2026, 12, 3)  # a Thursday and a trading day


def deps() -> Deps:
    return Deps(emailer=ConsoleEmailer(), owner_email="owner@test")


def count(model) -> int:
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_holiday_exits_as_skipped_not_failed(db):  # F2
    out = runner.start_run("post_close", mode="demo", today=date(2026, 12, 25), deps=deps())
    assert out.status == "skipped_holiday" and out.session_date is None
    with session_scope() as s:
        run = s.get(Run, out.run_id)
        assert run.status == "skipped_holiday" and "Christmas" in run.error
    assert count(PriceBar) == 0  # nothing was fetched or analysed


def test_pre_market_run_analyses_previous_session(db):  # F1
    out = runner.start_run("pre_market", mode="demo", today=TODAY, deps=deps())
    assert out.session_date == date(2026, 12, 2)
    with session_scope() as s:
        assert s.get(Run, out.run_id).session_date == date(2026, 12, 2)
        q = select(FindingRow.evidence_ids).where(FindingRow.agent == "quant")
        assert all(ev[0].endswith("2026-12-02") for ev in s.scalars(q))


def test_demo_run_pauses_and_findings_are_saved_before_the_gate(db):  # F10, F4
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=deps())
    assert out.status == "paused" and out.pending == ["BHARATFIN"]
    with session_scope() as s:
        verdicts = {v.ticker: v for v in s.scalars(select(VerdictRow).where(VerdictRow.run_id == out.run_id))}
        assert set(verdicts) == {"ACMEINFRA", "BHARATFIN", "ZENFOODS", "VAYUMOTORS"}
        assert verdicts["BHARATFIN"].severity == "high" and verdicts["BHARATFIN"].approval == "pending"
        assert verdicts["ACMEINFRA"].severity == "medium"
        assert verdicts["ZENFOODS"].severity == "low"  # bonus ex-date is not a crash (F16)
        assert s.scalar(select(func.count()).select_from(FindingRow)
                        .where(FindingRow.run_id == out.run_id)) >= 8
        # the checkpoint lives in Postgres
        n = s.execute(text("select count(*) from checkpoints where thread_id = :t"),
                      {"t": out.run_id}).scalar()
        assert n > 0
    assert count(AlertLog) == 0  # nothing emailed before approval


def test_approve_resumes_from_checkpoint_and_emails_once(db):
    d = deps()
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=d)
    done = runner.resume_run(out.run_id, {"BHARATFIN": "approve"}, decided_by="owner@test", deps=d)
    assert done.status == "done"
    to, subject, body = d.emailer.outbox[-1]
    assert subject == "MarketPulse · post-close · 3 Dec · 1 high, 1 medium"
    assert body.rstrip().endswith("Educational project. Not investment advice.")
    with session_scope() as s:
        v = s.get(VerdictRow, (out.run_id, "BHARATFIN"))
        assert v.approval == "approved" and v.decided_by == "owner@test" and v.decided_at.tzinfo
        assert s.get(Run, out.run_id).brief_md == body
    assert count(AlertLog) == 2
    with pytest.raises(runner.NotPaused):
        runner.resume_run(out.run_id, {"BHARATFIN": "approve"})


def test_reject_and_expiry_do_not_email_the_high_alert(db):
    d = deps()
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=d)
    runner.resume_run(out.run_id, {"BHARATFIN": "reject"}, deps=d)
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(AlertLog)
                        .where(AlertLog.ticker == "BHARATFIN")) == 0
    out2 = runner.start_run("pre_market", mode="demo", today=date(2026, 12, 4), deps=d)
    assert out2.status == "paused"
    exp = runner.expire_run(out2.run_id, deps=d)
    assert exp.status == "expired"
    assert "unreviewed (expired)" in d.emailer.outbox[-1][2]


def test_rerun_does_not_reanalyse_or_realert(db):  # F8
    d = deps()
    first = runner.start_run("post_close", mode="demo", today=TODAY, deps=d)
    runner.resume_run(first.run_id, {"BHARATFIN": "approve"}, deps=d)
    news_before, filings_before = count(NewsItem), count(Filing)

    # Next morning's pre-market run analyses the same session: no new items, same price shock.
    second = runner.start_run("pre_market", mode="demo", today=date(2026, 12, 4), deps=d)
    assert second.session_date == TODAY
    assert second.status == "done", "an already-alerted story must not pause again"
    assert (count(NewsItem), count(Filing)) == (news_before, filings_before)
    with session_scope() as s:
        agents = set(s.scalars(select(FindingRow.agent).where(FindingRow.run_id == second.run_id)))
        assert agents == {"quant"}  # no new news or filings -> those analysts do not run
        v = s.get(VerdictRow, (second.run_id, "BHARATFIN"))
        assert v.already_alerted and v.approval == "n/a"
        # same story: this run's evidence (the price bar) was part of the alert already sent
        sent = s.get(VerdictRow, (first.run_id, "BHARATFIN"))
        assert set(v.evidence_ids) < set(sent.evidence_ids)
    assert count(AlertLog) == 2  # nothing sent twice
    assert "Already alerted earlier" in d.emailer.outbox[-1][2]


def test_ingestion_is_idempotent(db):  # rule 7
    from app.etl.pipeline import run_etl

    def etl():
        return run_etl("post_close", TODAY, mode="demo", extractor=demo.DemoExtractor(TODAY),
                       now=datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc))

    first = etl()
    totals = (count(PriceBar), count(NewsItem), count(Filing))
    again = etl()
    assert first.counts["news"]["inserted"] == 6 and first.counts["filings"]["inserted"] == 2
    assert first.counts["news"]["dropped_irrelevant"] == 1  # the cyclone story is filtered out
    assert again.counts["news"]["inserted"] == 0 and again.counts["filings"]["inserted"] == 0
    assert again.counts["prices"]["inserted"] == 0 and again.counts["prices"]["updated"] == 0
    assert again.counts["features"]["inserted"] == 0 and again.counts["features"]["updated"] == 0
    assert (count(PriceBar), count(NewsItem), count(Filing)) == totals
    assert first.status == again.status == "ok", first.results


def test_dq_blocked_ticker_gets_an_error_verdict(db, monkeypatch):  # rule 8
    real = demo.price_rows

    def stale(symbol, sd):  # VAYUMOTORS repeats the same bar: DQ-9 blocks it
        rows = real(symbol, sd)
        if symbol == "VAYUMOTORS":
            for r in rows[-3:]:
                r.update({k: rows[-4][k] for k in ("open", "high", "low", "close", "volume")})
        return rows

    monkeypatch.setattr(demo, "price_rows", stale)
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=deps())
    assert out.status == "paused"
    with session_scope() as s:
        v = s.get(VerdictRow, (out.run_id, "VAYUMOTORS"))
        assert v.severity == "error" and "DQ-9" in v.rationale
        assert s.get(VerdictRow, (out.run_id, "BHARATFIN")).severity == "high"


def test_one_ticker_failing_never_fails_the_run(db, monkeypatch):  # F17
    real = graph_mod.build_bundle

    def flaky(s, run, wl, sd):
        if wl.symbol == "VAYUMOTORS":
            raise ConnectionError("feed down")
        return real(s, run, wl, sd)

    monkeypatch.setattr(graph_mod, "build_bundle", flaky)
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=deps())
    assert out.status == "paused"
    with session_scope() as s:
        v = s.get(VerdictRow, (out.run_id, "VAYUMOTORS"))
        assert v.severity == "error" and "feed down" in v.rationale
        assert s.get(VerdictRow, (out.run_id, "BHARATFIN")).severity == "high"
    d = deps()
    runner.resume_run(out.run_id, {"BHARATFIN": "approve"}, deps=d)
    assert "**VAYUMOTORS**: Not analysed: error" in d.emailer.outbox[-1][2]


def test_old_graph_version_is_expired_not_resumed(db, monkeypatch):  # F20
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=deps())
    monkeypatch.setattr(runner, "GRAPH_VERSION", "9.9.9")
    with pytest.raises(runner.VersionMismatch):
        runner.resume_run(out.run_id, {"BHARATFIN": "approve"})
    with session_scope() as s:
        run = s.get(Run, out.run_id)
        assert run.status == "expired" and "graph version changed" in run.error
        assert s.get(VerdictRow, (out.run_id, "BHARATFIN")).approval == "expired"
        md = s.execute(text("select metadata->>'graph_version' from checkpoints "
                            "where thread_id = :t limit 1"), {"t": out.run_id}).scalar()
    assert md == graph_mod.GRAPH_VERSION
    assert count(AlertLog) == 0


def test_naive_timestamp_cannot_be_stored(db):  # F13
    with pytest.raises(Exception, match="naive"):
        with session_scope() as s:
            s.add(Run(run_id="r2", run_type="post_close", status="running", graph_version="x",
                      started_at=datetime(2026, 12, 3, 10, 0)))


def test_scheduled_run_after_deadline_records_missed_late_and_fetches_nothing(db):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("a late run must not fetch anything")

    late = datetime(2026, 12, 3, 13, 5, tzinfo=timezone.utc)  # 18:35 IST, after 18:30
    out = runner.start_run("post_close", mode="demo", now=late, scheduled=True, deps=Deps(),
                           extractor=Boom())
    assert out.status == "missed_late" and "18:30" in out.detail
    with session_scope() as s:
        run = s.get(Run, out.run_id)
        assert run.status == "missed_late" and run.trigger == "schedule"
        assert s.scalar(select(func.count()).select_from(VerdictRow)) == 0


class _BrokenEmailer(ConsoleEmailer):
    def __init__(self) -> None:
        super().__init__(name="broken")

    def send(self, to: str, subject: str, body_md: str) -> None:
        raise RuntimeError("provider down")


def test_failed_email_finishes_the_run_and_keeps_alerts_unsent(db):  # Phase 6
    d = Deps(emailer=_BrokenEmailer(), owner_email="owner@test")
    out = runner.start_run("post_close", mode="demo", today=TODAY, deps=d)
    done = runner.resume_run(out.run_id, {"BHARATFIN": "approve"}, decided_by="owner@test", deps=d)
    assert done.status == "done"
    with session_scope() as s:
        run = s.get(Run, out.run_id)
        assert run.brief_md and "email not sent (broken)" in run.error
    assert count(AlertLog) == 0  # the next run can still send them


class _NoFetch:
    def __getattr__(self, name):
        raise AssertionError("this run must not fetch anything")


def test_scheduled_run_before_the_close_is_too_early_and_touches_nothing(db):
    early = datetime(2026, 12, 3, 5, 3, tzinfo=timezone.utc)  # 10:33 IST, market open
    out = runner.start_run("post_close", mode="demo", now=early, scheduled=True, deps=Deps(),
                           extractor=_NoFetch())
    assert out.status == "too_early" and "16:00" in out.detail
    assert count(Run) == 0 and count(PriceBar) == 0  # no half-day bar, no run row


def test_second_scheduled_attempt_for_a_covered_session_is_already_done(db):
    first_at = datetime(2026, 12, 3, 11, 17, tzinfo=timezone.utc)  # 16:47 IST
    first = runner.start_run("post_close", mode="demo", now=first_at, scheduled=True, deps=deps())
    assert first.status in ("paused", "done")
    runs, bars = count(Run), count(PriceBar)
    again = runner.start_run("post_close", mode="demo", scheduled=True, deps=deps(),
                             now=datetime(2026, 12, 3, 11, 47, tzinfo=timezone.utc),
                             extractor=_NoFetch())
    assert again.status == "already_done" and first.run_id in again.detail
    assert count(Run) == runs and count(PriceBar) == bars


def test_failed_or_stale_running_runs_do_not_block_a_retry(db):
    from app.db import repo

    now = datetime(2026, 12, 3, 11, 47, tzinfo=timezone.utc)
    with session_scope() as s:
        for rid, status, started in [("f", "failed", now), ("old", "running", datetime(
                2026, 12, 3, 9, 0, tzinfo=timezone.utc))]:
            s.add(Run(run_id=rid, run_type="post_close", session_date=TODAY, mode="demo",
                      status=status, graph_version="x", started_at=started))
    with session_scope() as s:
        assert repo.scheduled_run_exists(s, "post_close", TODAY, "demo", now) is None
        s.add(Run(run_id="live", run_type="post_close", session_date=TODAY, mode="demo",
                  status="running", graph_version="x", started_at=now))
    with session_scope() as s:
        assert repo.scheduled_run_exists(s, "post_close", TODAY, "demo", now) == "live"
        # another mode or run type is not covered
        assert repo.scheduled_run_exists(s, "post_close", TODAY, "live", now) is None
        assert repo.scheduled_run_exists(s, "pre_market", TODAY, "demo", now) is None


def test_scheduled_etl_outside_the_window_loads_nothing(db, capsys, monkeypatch):
    from app import cli
    from app.etl.extract import live

    monkeypatch.setattr(live, "LiveExtractor", lambda *a, **k: _NoFetch())
    monkeypatch.setattr("app.timeutil.utcnow",
                        lambda: datetime(2026, 12, 3, 5, 3, tzinfo=timezone.utc))
    assert cli.main(["etl", "run", "--type", "post_close", "--scheduled"]) == 0
    assert "etl skipped: too_early" in capsys.readouterr().out
    assert count(PriceBar) == 0
