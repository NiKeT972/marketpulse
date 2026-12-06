"""Command line: `python -m app.cli <command>`.

  run --type pre_market|post_close [--demo] [--date YYYY-MM-DD] [--skip-etl]
  etl run --type pre_market|post_close [--demo] [--date YYYY-MM-DD]
  etl backfill --since 2019-01-01 [--demo] [--date YYYY-MM-DD]
  forecast backtest [--ticker T1,T2] [--oos 500]
  resume RUN_ID --approve T1,T2 --reject T3 [--by EMAIL]
  expire RUN_ID
  db upgrade
  seed watchlist

"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from app.config import get_settings


def _split(v: str | None) -> list[str]:
    return [x.strip().upper() for x in (v or "").split(",") if x.strip()]


def _print_outcome(o) -> None:  # noqa: ANN001
    print(f"run {o.run_id}: {o.status}" + (f" (session {o.session_date})" if o.session_date else ""))
    if o.detail:
        print(f"  {o.detail}")
    if o.pending:
        print(f"  awaiting approval: {', '.join(o.pending)}")
        print(f"  resume with: python -m app.cli resume {o.run_id} --approve "
              f"{','.join(o.pending)}  (or --reject ...)")
    if o.report:
        print()
        print(o.report)


def _etl(a: argparse.Namespace) -> int:
    """`etl run` / `etl backfill`: load and check data, print the summary."""
    import json

    from app.calendar import IST, ist_date, previous_trading_day, session_date_for
    from app.demo.fixtures import DemoExtractor
    from app.etl.extract.live import LiveExtractor
    from app.etl.pipeline import dq_summary, run_etl
    from app.timeutil import utcnow

    mode = "demo" if a.demo else get_settings().mode
    today = a.date or ist_date(utcnow())
    if a.action == "backfill":
        # Up to the last session that has closed (today's only after 16:00 IST).
        closed = a.date is not None or utcnow().astimezone(IST).hour >= 16
        run_type = "backfill"
        sd = today if (closed and session_date_for("post_close", today)) else previous_trading_day(today)
    else:
        run_type, sd = a.type, session_date_for(a.type, today) or today
    x = DemoExtractor(sd) if mode == "demo" else LiveExtractor()
    o = run_etl(run_type, sd, mode=mode, extractor=x,
                since=a.since if run_type == "backfill" else None)
    print(f"etl {o.etl_run_id}: {o.status} (session {sd})")
    print(json.dumps(o.counts, indent=2, default=str))
    print("dq_results:", json.dumps(dq_summary(o.results)))
    if o.blocked:
        print("not analysed this session:", json.dumps(o.blocked))
    return 0 if o.status != "failed" else 1


def _forecast(a: argparse.Namespace) -> int:
    """`forecast backtest`: rolling backtest per ticker, printed as a model x ticker table."""
    import time

    from app.db import repo
    from app.db.session import session_scope
    from app.etl.features import MIN_CLEAN_SESSIONS
    from app.etl.pipeline import forecast_eligibility
    from app.forecast import report, service

    t0 = time.monotonic()
    with session_scope() as s:
        tickers = _split(a.ticker) or [w.symbol for w in repo.active_tickers(s, demo=False)]
        elig = forecast_eligibility(s, tickers)
    results: dict[str, tuple[str, dict]] = {}
    for t in tickers:
        if elig.get(t, 0) < MIN_CLEAN_SESSIONS:
            print(f"{t}: skipped ({elig.get(t, 0)} clean sessions < {MIN_CLEAN_SESSIONS})")
            continue
        with session_scope() as s:
            results[t] = service.run_backtest(s, t, oos=a.oos)
        print(f"{t}: champion {results[t][0]}", flush=True)
    md = report.markdown(results, a.oos, time.monotonic() - t0)
    print()
    print(md)
    if a.out:
        from pathlib import Path
        Path(a.out).write_text(md)
        print(f"written to {a.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli", description="MarketPulse command line")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the pipeline once")
    r.add_argument("--type", required=True, choices=["pre_market", "post_close"])
    r.add_argument("--demo", action="store_true", help="fictional companies only")
    r.add_argument("--date", type=date.fromisoformat, help="treat this IST date as today")
    r.add_argument("--skip-etl", action="store_true", help="analyse what the database holds")

    e = sub.add_parser("etl", help="run the data pipeline without the agents")
    e.add_argument("action", choices=["run", "backfill"])
    e.add_argument("--type", choices=["pre_market", "post_close"], default="post_close")
    e.add_argument("--since", type=date.fromisoformat, default=date(2019, 1, 1))
    e.add_argument("--demo", action="store_true", help="fictional companies only")
    e.add_argument("--date", type=date.fromisoformat, help="treat this IST date as today")

    rs = sub.add_parser("resume", help="approve or reject a paused run's alerts")
    rs.add_argument("run_id")
    rs.add_argument("--approve", default="")
    rs.add_argument("--reject", default="")
    rs.add_argument("--by", default=None, help="who decided (recorded as decided_by)")

    ex = sub.add_parser("expire", help="expire a paused run's pending approvals")
    ex.add_argument("run_id")

    db = sub.add_parser("db", help="database admin")
    db.add_argument("action", choices=["upgrade"])

    sd = sub.add_parser("seed", help="seed reference data")
    sd.add_argument("what", choices=["watchlist"])

    fb = sub.add_parser("forecast", help="volatility forecasting")
    fb.add_argument("action", choices=["backtest"])
    fb.add_argument("--ticker", default="", help="comma-separated; default all eligible")
    fb.add_argument("--oos", type=int, default=500, help="out-of-sample sessions")
    fb.add_argument("--out", default=None, help="write the table to this markdown file")

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")

    if a.cmd == "db":
        from alembic import command
        from alembic.config import Config

        from pathlib import Path
        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(cfg, "head")
        print("database at head")
        return 0

    if a.cmd == "seed":
        from app.db import repo
        from app.db.session import session_scope
        from app.watchlist import live_watchlist_rows
        with session_scope() as s:
            repo.upsert_watchlist(s, live_watchlist_rows())
        print("watchlist seeded (15 tickers)")
        return 0

    if a.cmd == "etl":
        return _etl(a)
    if a.cmd == "forecast":
        return _forecast(a)

    from app import runner

    if a.cmd == "run":
        mode = "demo" if a.demo else get_settings().mode
        o = runner.start_run(a.type, mode=mode, today=a.date, skip_etl=a.skip_etl)
        _print_outcome(o)
        return 0
    if a.cmd == "resume":
        decisions = {t: "approve" for t in _split(a.approve)} | {t: "reject" for t in _split(a.reject)}
        try:
            o = runner.resume_run(a.run_id, decisions, decided_by=a.by or get_settings().owner_email)
        except runner.RunError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        _print_outcome(o)
        return 0
    if a.cmd == "expire":
        try:
            o = runner.expire_run(a.run_id)
        except runner.RunError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        _print_outcome(o)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
