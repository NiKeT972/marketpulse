"""Static data for the public demo site (BUILD_SPEC Phase 6).

Runs the pipeline in demo mode (the four fictional companies, rules only, no LLM calls, no email)
and writes the same JSON the API would return to `web/public/demo/`. The demo deployment reads
those files, so it needs no backend, no login and no keys. Real listed companies never appear
here (CLAUDE.md rule 10): the export refuses any ticker that is not marked as demo.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app import runner
from app.agents.graph import Deps
from app.api import views
from app.db.models import Watchlist
from app.db.session import session_scope

DEMO_DAY = date(2026, 12, 3)  # a Thursday; the demo fixtures are dated around it


def _write(root: Path, rel: str, data: Any) -> None:
    path = root / f"{rel}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n")


def export(out_dir: str | Path, today: date = DEMO_DAY) -> list[str]:
    """Create three demo runs and write their API views. Returns the run IDs."""
    root = Path(out_dir)
    deps = Deps()  # rules only, console emailer: deterministic and free
    prev = today - timedelta(days=1)
    done = runner.start_run("post_close", mode="demo", today=prev, deps=deps)
    if done.status == "paused":
        runner.resume_run(done.run_id, {t: "approve" for t in done.pending}, decided_by="demo", deps=deps)
    pre = runner.start_run("pre_market", mode="demo", today=today, deps=deps)
    if pre.status == "paused":
        runner.resume_run(pre.run_id, {t: "reject" for t in pre.pending}, decided_by="demo", deps=deps)
    paused = runner.start_run("post_close", mode="demo", today=today, deps=deps)  # left paused
    ids = [paused.run_id, pre.run_id, done.run_id]

    with session_scope() as s:
        demo_syms = set(s.scalars(select(Watchlist.symbol).where(Watchlist.is_demo.is_(True))))
        _write(root, "health", views.health(s, "demo"))
        _write(root, "runs", [r for r in views.runs(s, "demo", 200) if r["run_id"] in ids])
        for rid in ids:
            _write(root, f"runs/{rid}", views.run_detail(s, rid))
        _write(root, "alerts", [a for a in views.alerts(s, "demo", limit=500) if a["run_id"] in ids])
        wl = views.watchlist(s, "demo")
        _write(root, "watchlist", wl)
        for w in wl:
            if w["symbol"] not in demo_syms:  # rule 10: never export a real company
                raise RuntimeError(f"refusing to export non-demo ticker {w['symbol']}")
            _write(root, f"stocks/{w['symbol']}", views.stock(s, w["symbol"], days=180))
        _write(root, "pipeline", views.pipeline(s, "demo"))
        _write(root, "metrics", views.metrics(s, "demo", days=3650))
        _write(root, "index", {"run_ids": ids, "generated_for": today.isoformat(),
                               "tickers": sorted(demo_syms)})
    return ids
