"""Command line: `python -m app.cli <command>`.

  run --type pre_market|post_close [--demo] [--date YYYY-MM-DD]
  resume RUN_ID --approve T1,T2 --reject T3 [--by EMAIL]
  expire RUN_ID
  db upgrade
  seed watchlist

ETL and forecasting commands arrive in Phases 2 and 3.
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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli", description="MarketPulse command line")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the pipeline once")
    r.add_argument("--type", required=True, choices=["pre_market", "post_close"])
    r.add_argument("--demo", action="store_true", help="fictional companies only")
    r.add_argument("--date", type=date.fromisoformat, help="treat this IST date as today")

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

    from app import runner

    if a.cmd == "run":
        mode = "demo" if a.demo else get_settings().mode
        o = runner.start_run(a.type, mode=mode, today=a.date)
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
