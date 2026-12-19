"""Command line: `python -m app.cli <command>`.

  run --type pre_market|post_close [--demo] [--date YYYY-MM-DD] [--skip-etl] [--scheduled]
      [--dry-run]
  etl run --type pre_market|post_close [--demo] [--date YYYY-MM-DD]
  etl backfill --since 2019-01-01 [--demo] [--date YYYY-MM-DD]
  forecast backtest [--ticker T1,T2] [--oos 500]
  resume RUN_ID --approve T1,T2 --reject T3 [--by EMAIL]
  expire RUN_ID
  expire-overdue
  trace RUN_ID [--no-langsmith]
  embed backfill                        embed stored news and filings for the chat agent
  chat "QUESTION" [--demo] [--no-llm]   ask the chat agent from the command line
  eval run [--llm] [--critic] [--split test|dev|all] [--out FILE] [--demo]
  db upgrade
  seed watchlist
  watchdog --type pre_market|post_close [--date YYYY-MM-DD]

On GitHub Actions (CI=true) or Render a missing required secret stops the command (exit 2).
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


def _print_trace(run_id: str, langsmith: bool = True) -> int:
    """Token totals and models per node from the database, plus the LangSmith trace summary."""
    from app.tracing import langsmith_summary, run_summary

    try:
        r = run_summary(run_id)
    except KeyError:
        print(f"error: no run {run_id}", file=sys.stderr)
        return 2
    print(f"run {r['run_id']} ({r['mode']}, session {r['session_date']}): {r['status']}")
    print(f"  tokens in {r['tokens_in']:,} / out {r['tokens_out']:,} / llm calls {r['llm_calls']}")
    for model, m in sorted((r["usage"].get("per_model") or {}).items()):
        print(f"  {model:45s} calls {m['calls']:3d}  failed {m['failed']:2d}  "
              f"tokens {m['tokens_in'] + m['tokens_out']:7,d} (in {m['tokens_in']:,}, "
              f"out {m['tokens_out']:,})")
    for fb in r["usage"].get("fallbacks") or []:
        print(f"  fallback: {fb['purpose']} on {fb['model']}: {fb['error']}")
    print("  method:model per node:")
    for node, counts in sorted(r["by_node"].items()):
        print(f"    {node:8s} " + ", ".join(f"{k} x{n}" for k, n in sorted(counts.items())))
    for q in r["quant"][:20]:
        print(f"  quant: {q}")
    if langsmith:
        try:
            ls = langsmith_summary(run_id)
        except Exception as exc:  # noqa: BLE001
            print(f"  LangSmith: could not read the trace ({type(exc).__name__}: {exc})")
            return 0
        if ls is None:
            print("  LangSmith: not configured (LANGSMITH_API_KEY unset)")
        elif not ls["found"]:
            print("  LangSmith: no trace named after this run yet (uploads can lag a minute)")
        else:
            for t in ls["traces"]:
                print(f"  LangSmith trace {t['trace_id']} ({t['status']}): {t['url'] or ''}")
                for model, m in sorted(t["per_model"].items()):
                    print(f"    {model:43s} calls {m['calls']:3d}  errors {m['errors']:2d}  "
                          f"tokens in {m['tokens_in']:,} / out {m['tokens_out']:,}")
                for fb in t["fallbacks"]:
                    print(f"    fallback: {fb}")
    return 0


def _etl(a: argparse.Namespace) -> int:
    """`etl run` / `etl backfill`: load and check data, print the summary."""
    import json

    from app.calendar import IST, ist_date, previous_trading_day, session_date_for
    from app.demo.fixtures import DemoExtractor
    from app.etl.extract.live import LiveExtractor
    from app.etl.pipeline import dq_summary, run_etl
    from app.timeutil import utcnow

    mode = "demo" if a.demo else get_settings().mode
    if a.action == "run" and a.scheduled:
        # Same gate as the agents job: never load a half-day bar or redo a covered session.
        from app.runner import scheduled_gate
        action, why = scheduled_gate(a.type, utcnow(), mode, scheduled=True, today=a.date)
        if action != "run":
            print(f"etl skipped: {action} ({why})")
            return 0
    today = a.date or ist_date(utcnow())
    if a.action == "backfill":
        # Up to the last session that has closed (today's only after 16:00 IST).
        closed = a.date is not None or utcnow().astimezone(IST).hour >= 16
        run_type = "backfill"
        sd = today if (closed and session_date_for("post_close", today)) else previous_trading_day(today)
    else:
        run_type, sd = a.type, session_date_for(a.type, today) or today
    x = DemoExtractor(sd) if mode == "demo" else LiveExtractor()
    if run_type != "backfill" and session_date_for(run_type, today) is not None:
        # Same loading as an in-process run: a pre-market ETL first loads the session's prices
        # if the post-close ETL never did (e.g. it failed), then the overnight news and filings.
        from app.runner import ensure_etl
        outs = ensure_etl(run_type, sd, mode, extractor=x)
    else:  # backfill, or a holiday (run_etl records skipped_holiday)
        outs = [run_etl(run_type, sd, mode=mode, extractor=x,
                        since=a.since if run_type == "backfill" else None)]
    for o in outs:
        print(f"etl {o.etl_run_id}: {o.status} (session {sd})")
        print(json.dumps(o.counts, indent=2, default=str))
        print("dq_results:", json.dumps(dq_summary(o.results)))
        if o.blocked:
            print("not analysed this session:", json.dumps(o.blocked))
    return 0 if all(o.status != "failed" for o in outs) else 1


def _embed(a: argparse.Namespace) -> int:
    """`embed backfill`: vectors for every stored item that has none (idempotent)."""
    from app.db.session import session_scope
    from app.embed import embed_missing, get_embedder

    emb = get_embedder()
    if emb is None:
        print("embeddings are switched off (EMBED_ENABLED=false)", file=sys.stderr)
        return 2
    total = {"news": 0, "filings": 0}
    while True:  # in chunks so a long backfill commits as it goes
        with session_scope() as s:
            c = embed_missing(s, emb, limit=500)
        total = {k: total[k] + c[k] for k in total}
        print(f"embedded {c}", flush=True)
        if not c["news"] and not c["filings"]:
            break
    print(f"done: {total}")
    return 0


def _chat(a: argparse.Namespace) -> int:
    """`chat "QUESTION"`: the chat agent's answer and citations."""
    from app.agents import chat_agent
    from app.db.session import session_scope
    from app.embed import get_embedder
    from app.llm_clients import build_chains

    settings = get_settings()
    mode = "demo" if a.demo else settings.mode
    chain = [] if a.no_llm or not settings.use_llm else build_chains(settings).chat
    with session_scope() as s:
        r = chat_agent.answer(s, a.question, chain=chain, embedder=get_embedder(), mode=mode,
                              user_email="cli")
    print(r.answer)
    print()
    for c in r.citations:
        print(f"  [{c['id']}] {c['date']} {c['ticker']}: {c['title']}" + (f"  {c['url']}" if c['url'] else ""))
    print(f"\n  method={r.method} model={r.model} tickers={r.tickers} dates={r.dates} "
          f"tokens={r.tokens_in}+{r.tokens_out}")
    return 0


def _eval(a: argparse.Namespace) -> int:
    """`eval run`: the DESIGN §11 evaluation; stores the report and optionally writes markdown."""
    from pathlib import Path

    from app import evaluation
    from app.db.models import EvalReport
    from app.db.session import session_scope
    from app.llm_clients import MODEL_LARGE, MODEL_OVERFLOW, build_chains
    from app.timeutil import utcnow

    settings = get_settings()
    mode = "demo" if a.demo else settings.mode
    analyst: list = []
    candidates = None
    if a.llm or a.critic:
        # Run budgets are sized for one pipeline run; scoring every label needs its own.
        b = settings.budget_eval_tokens
        ch = build_chains(settings.model_copy(update={
            "budget_analyst_tokens": b, "budget_critic_tokens": b, "budget_overflow_tokens": b}))
        analyst = ch.analyst
        if a.critic:
            candidates = {m: [c for c in ch.critic if c.name == m] for m in (MODEL_LARGE, MODEL_OVERFLOW)}
            candidates = {m: c for m, c in candidates.items() if c}
    split = None if a.split == "all" else a.split
    with session_scope() as s:
        rep = evaluation.build_report(s, mode, analyst_chain=analyst, critic_candidates=candidates,
                                      split=split, progress=lambda m: print(f"... {m}", flush=True))
        s.add(EvalReport(created_at=utcnow(), mode=mode, report=rep))
    md = evaluation.render_markdown(rep)
    print(md)
    if a.out:
        Path(a.out).write_text(md)
        print(f"written to {a.out}")
    return 0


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


def _dry_run(a: argparse.Namespace) -> int:
    """Print what a run started now would do. Reads the calendar, the clock and the runs table."""
    from app.runner import scheduled_gate
    from app.timeutil import utcnow

    mode = "demo" if a.demo else get_settings().mode
    action, why = scheduled_gate(a.type, utcnow(), mode, scheduled=a.scheduled, today=a.date)
    print(f"dry run: {action} ({why})")
    return 0


def _watchdog(a: argparse.Namespace) -> int:
    """`watchdog`: email the owner once if today's session (or --date) has no completed run."""
    from app.calendar import ist_date
    from app.db.session import session_scope
    from app.emailer import default_emailer
    from app.timeutil import utcnow
    from app.watchdog import alert_text, check_session

    settings = get_settings()
    day = a.date or ist_date(utcnow())
    with session_scope() as s:
        c = check_session(s, a.type, day, mode=settings.mode)
    print(f"{a.type} {day}: {c.status} {c.attempts}")
    if c.missed and settings.owner_email:
        subject, body = alert_text(c, settings.dashboard_url)
        default_emailer(settings).send(settings.owner_email, subject, body)
        print("owner alerted")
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
    r.add_argument("--scheduled", action="store_true",
                   help="cron run: enforce the start deadline (late -> missed_late)")
    r.add_argument("--dry-run", action="store_true",
                   help="print what the run would do (run / skipped_holiday / too_early / already_done / "
                        "missed_late), touch nothing")

    e = sub.add_parser("etl", help="run the data pipeline without the agents")
    e.add_argument("action", choices=["run", "backfill"])
    e.add_argument("--type", choices=["pre_market", "post_close"], default="post_close")
    e.add_argument("--since", type=date.fromisoformat, default=date(2019, 1, 1))
    e.add_argument("--demo", action="store_true", help="fictional companies only")
    e.add_argument("--date", type=date.fromisoformat, help="treat this IST date as today")
    e.add_argument("--scheduled", action="store_true",
                   help="cron run: skip outside the start window or when the session is covered")

    rs = sub.add_parser("resume", help="approve or reject a paused run's alerts")
    rs.add_argument("run_id")
    rs.add_argument("--approve", default="")
    rs.add_argument("--reject", default="")
    rs.add_argument("--by", default=None, help="who decided (recorded as decided_by)")

    ex = sub.add_parser("expire", help="expire a paused run's pending approvals")
    ex.add_argument("run_id")
    sub.add_parser("expire-overdue", help="expire every paused run past its approval window")

    tr = sub.add_parser("trace", help="token totals, models per node and the LangSmith trace")
    tr.add_argument("run_id")
    tr.add_argument("--no-langsmith", action="store_true", help="database summary only")

    db = sub.add_parser("db", help="database admin")
    db.add_argument("action", choices=["upgrade"])

    sd = sub.add_parser("seed", help="seed reference data")
    sd.add_argument("what", choices=["watchlist"])

    fb = sub.add_parser("forecast", help="volatility forecasting")
    fb.add_argument("action", choices=["backtest"])
    fb.add_argument("--ticker", default="", help="comma-separated; default all eligible")
    fb.add_argument("--oos", type=int, default=500, help="out-of-sample sessions")
    fb.add_argument("--out", default=None, help="write the table to this markdown file")

    em = sub.add_parser("embed", help="embeddings for the chat agent")
    em.add_argument("action", choices=["backfill"])

    ch = sub.add_parser("chat", help="ask the chat agent")
    ch.add_argument("question")
    ch.add_argument("--demo", action="store_true", help="fictional companies only")
    ch.add_argument("--no-llm", action="store_true", help="rules answer only")

    ev = sub.add_parser("eval", help="evaluation scripts (DESIGN §11)")
    ev.add_argument("action", choices=["run"])
    ev.add_argument("--llm", action="store_true", help="also score the LLM analysts (uses tokens)")
    ev.add_argument("--critic", action="store_true", help="compare critic models on the dev set")
    ev.add_argument("--split", choices=["test", "dev", "all"], default="test")
    ev.add_argument("--out", default=None, help="write the markdown report here")
    ev.add_argument("--demo", action="store_true", help="fictional companies only")

    wd = sub.add_parser("watchdog", help="email the owner if a session was not analysed")
    wd.add_argument("--type", required=True, choices=["pre_market", "post_close"])
    wd.add_argument("--date", type=date.fromisoformat, help="the IST session date; default today")

    xd = sub.add_parser("export-demo", help="write the demo site's static data (fictional companies)")
    xd.add_argument("--out", default="../web/public/demo")
    xd.add_argument("--date", type=date.fromisoformat, default=None)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")

    if a.cmd == "run" and a.dry_run:
        return _dry_run(a)
    from app import secrets_check
    purpose = a.cmd
    if a.cmd == "run":
        purpose = "run:demo" if (a.demo or get_settings().mode == "demo") else "run:live"
    secrets_check.check(purpose)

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
        from app.watchlist import INDEX_ROWS, live_watchlist_rows
        rows = live_watchlist_rows() + INDEX_ROWS
        with session_scope() as s:  # insert missing only: the owner's on/off choices survive
            repo.insert_watchlist_missing(s, rows)
        print(f"watchlist seeded ({len(rows)} rows; existing rows and choices kept)")
        return 0

    if a.cmd == "watchdog":
        return _watchdog(a)

    if a.cmd == "etl":
        return _etl(a)
    if a.cmd == "trace":
        return _print_trace(a.run_id, langsmith=not a.no_langsmith)
    if a.cmd == "embed":
        return _embed(a)
    if a.cmd == "chat":
        return _chat(a)
    if a.cmd == "eval":
        return _eval(a)
    if a.cmd == "forecast":
        return _forecast(a)
    if a.cmd == "export-demo":
        from app.demo.export import DEMO_DAY, export
        ids = export(a.out, a.date or DEMO_DAY)
        print(f"demo data for {len(ids)} runs written to {a.out}")
        return 0

    from app import runner

    if a.cmd == "run":
        mode = "demo" if a.demo else get_settings().mode
        today = a.date
        if mode == "demo" and today is None and not a.scheduled:
            # A demo tried on a weekend or holiday should still show a run, not "skipped".
            from app.calendar import ist_date, latest_trading_day
            from app.timeutil import utcnow
            today = latest_trading_day(ist_date(utcnow()))
        o = runner.start_run(a.type, mode=mode, today=today, skip_etl=a.skip_etl,
                             scheduled=a.scheduled)
        _print_outcome(o)
        if o.status not in ("skipped_holiday", "missed_late", "too_early", "already_done"):
            print()
            _print_trace(o.run_id, langsmith=False)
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
    if a.cmd == "expire-overdue":
        outs = runner.expire_overdue()
        for o in outs:
            print(f"run {o.run_id}: {o.status}" + (f" ({o.detail})" if o.detail else ""))
        print(f"{len(outs)} paused run(s) past their approval window")
        return 1 if any(o.status == "error" for o in outs) else 0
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
