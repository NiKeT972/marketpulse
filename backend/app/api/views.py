"""Read models for the dashboard (DESIGN §7), as plain JSON-ready dicts.

The API routes return these, and `cli export-demo` writes the same dicts to static files for the
public demo site, so the two can never drift apart. Every function takes an open session and only
reads. Timestamps are ISO 8601 in UTC; the dashboard shows them in IST (rule 6).
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.graph import GRAPH_VERSION
from app.config import NOT_ADVICE_FOOTER
from app.db.models import (BacktestResult, DqResult, EtlRun, Filing, FindingRow, NewsItem,
                           PriceBar, Run, VerdictRow, VolForecast, Watchlist)
from app.forecast.champion import FALLBACK
from app.forecast.models import DISPLAY, EWMA_LAMBDA, next_trading_day

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "error": 3, "none": 4}
BAND_SIGMAS = 2.0


def _iso(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _row(obj: Any, skip: tuple[str, ...] = ("embedding",)) -> dict[str, Any]:
    return {c.key: _iso(getattr(obj, c.key)) for c in obj.__table__.columns if c.key not in skip}


def run_summary(r: Run) -> dict[str, Any]:
    return {
        "run_id": r.run_id, "run_type": r.run_type, "session_date": _iso(r.session_date),
        "trigger": r.trigger, "mode": r.mode, "status": r.status,
        "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
        "revisions": r.revisions, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out,
        "llm_calls": r.llm_calls, "error": r.error, "graph_version": r.graph_version,
    }


def _mode_filter(mode: str) -> Any:
    return Run.mode == mode


def health(s: Session, mode: str) -> dict[str, Any]:
    rows = s.execute(select(Run.run_type, func.max(Run.finished_at))
                     .where(Run.status == "done").group_by(Run.run_type)).all()
    return {"status": "ok", "version": GRAPH_VERSION, "mode": mode,
            "last_success": {t: _iso(ts) for t, ts in rows}, "notice": NOT_ADVICE_FOOTER}


def runs(s: Session, mode: str, limit: int = 50) -> list[dict[str, Any]]:
    q = select(Run).where(_mode_filter(mode)).order_by(Run.started_at.desc()).limit(min(limit, 200))
    out = []
    for r in s.scalars(q):
        d = run_summary(r)
        counts = dict(s.execute(select(VerdictRow.severity, func.count()).where(
            VerdictRow.run_id == r.run_id).group_by(VerdictRow.severity)).all())
        d["severity_counts"] = counts
        d["pending"] = sorted(s.scalars(select(VerdictRow.ticker).where(
            VerdictRow.run_id == r.run_id, VerdictRow.approval == "pending")))
        out.append(d)
    return out


def _evidence(s: Session, ids: set[str]) -> dict[str, dict[str, Any]]:
    """Resolve evidence IDs (`news:<hash16>`, `filing:<id>`, quant IDs) to a title and a link."""
    out: dict[str, dict[str, Any]] = {}
    hashes = {i.split(":", 1)[1]: i for i in ids if i.startswith("news:")}
    for prefix, eid in hashes.items():
        n = s.scalar(select(NewsItem).where(NewsItem.url_hash.startswith(prefix)).limit(1))
        if n:
            out[eid] = {"kind": "news", "title": n.title, "url": n.url, "source": n.source,
                        "tier": n.tier, "published_at": _iso(n.published_at)}
    fids = {int(i.split(":", 1)[1]): i for i in ids
            if i.startswith("filing:") and i.split(":", 1)[1].isdigit()}
    if fids:
        for f in s.scalars(select(Filing).where(Filing.id.in_(fids))):
            out[fids[f.id]] = {"kind": "filing", "title": f.subject, "url": f.url,
                               "source": f.source, "published_at": _iso(f.published_at)}
    for i in ids - set(out):
        quant = i.startswith(("bar:", "price:", "quant:", "vol:"))
        title = f"Daily price bar {i.split(':', 2)[2]}" if i.startswith("bar:") and i.count(":") == 2 else i
        out[i] = {"kind": "quant" if quant else "other", "title": title, "url": None}
    return out


def run_detail(s: Session, run_id: str) -> dict[str, Any] | None:
    r = s.get(Run, run_id)
    if r is None:
        return None
    findings = [_row(f) for f in s.scalars(select(FindingRow).where(FindingRow.run_id == run_id)
                                           .order_by(FindingRow.ticker, FindingRow.agent))]
    verdicts = [_row(v) for v in s.scalars(select(VerdictRow).where(VerdictRow.run_id == run_id))]
    verdicts.sort(key=lambda v: (SEVERITY_ORDER.get(v["severity"], 9), v["ticker"]))
    ids = {i for row in findings + verdicts for i in row["evidence_ids"] or []}
    etl = s.scalar(select(EtlRun).where(EtlRun.run_id == run_id).order_by(EtlRun.started_at.desc()))
    return {**run_summary(r), "brief_md": r.brief_md, "token_usage": r.token_usage,
            "findings": findings, "verdicts": verdicts, "evidence": _evidence(s, ids),
            "etl_run_id": etl.etl_run_id if etl else None}


def alerts(s: Session, mode: str, severity: str | None = None, ticker: str | None = None,
           since: date | None = None, limit: int = 100) -> list[dict[str, Any]]:
    q = (select(VerdictRow, Run.session_date, Run.run_type).join(Run, Run.run_id == VerdictRow.run_id)
         .where(_mode_filter(mode)))
    if severity:
        q = q.where(VerdictRow.severity.in_(severity.split(",")))
    if ticker:
        q = q.where(VerdictRow.ticker == ticker.upper())
    if since:
        q = q.where(Run.session_date >= since)
    q = q.order_by(Run.started_at.desc(), VerdictRow.ticker).limit(min(limit, 500))
    return [{**_row(v), "session_date": _iso(d), "run_type": t} for v, d, t in s.execute(q)]


def watchlist(s: Session, mode: str) -> list[dict[str, Any]]:
    q = select(Watchlist).where(Watchlist.is_demo.is_(mode == "demo")).order_by(
        Watchlist.kind, Watchlist.symbol)
    return [_row(w) for w in s.scalars(q)]


def monitored(s: Session, mode: str) -> list[str]:
    """Symbols of the equities the pipeline currently analyses."""
    q = select(Watchlist.symbol).where(Watchlist.is_demo.is_(mode == "demo"), Watchlist.active.is_(True),
                                       Watchlist.kind == "equity").order_by(Watchlist.symbol)
    return list(s.scalars(q))


def _champions(s: Session, ticker: str) -> list[tuple[date, str]]:
    return list(s.execute(select(BacktestResult.window_end, BacktestResult.model).where(
        BacktestResult.ticker == ticker, BacktestResult.is_champion.is_(True))
        .order_by(BacktestResult.window_end)).all())


def _champion_on(history: list[tuple[date, str]], day: date) -> str:
    """Same rule as `forecast.service.champion_for`: latest pick with window_end before `day`."""
    best = FALLBACK
    for window_end, model in history:
        if window_end < day:
            best = model
        else:
            break
    return best


def _ewma_var_before(bars: list[PriceBar], warmup: int = 20) -> tuple[dict[date, float], float | None]:
    """EWMA variance (percent squared) known before each day: day t uses returns through t-1 only
    (rule 9). Seeded with the mean squared return of the first `warmup` returns. Also returns the
    variance after the last bar, i.e. the forecast for the next session."""
    rets = [(b.day, 100.0 * math.log(b.close / a.close)) for a, b in zip(bars, bars[1:])
            if a.close > 0 and b.close > 0]
    if len(rets) <= warmup:
        return {}, None
    var = sum(r * r for _, r in rets[:warmup]) / warmup
    out: dict[date, float] = {}
    for i in range(warmup, len(rets)):
        day, r = rets[i]
        out[day] = var  # forecast for `day`, made before its return is seen
        var = EWMA_LAMBDA * var + (1 - EWMA_LAMBDA) * r * r
    return out, var


def stock(s: Session, ticker: str, days: int = 180) -> dict[str, Any] | None:
    w = s.get(Watchlist, ticker.upper())
    if w is None:
        return None
    t = w.symbol
    bars = list(s.scalars(select(PriceBar).where(PriceBar.ticker == t)
                          .order_by(PriceBar.day.desc()).limit(min(days, 1000))))[::-1]
    start = bars[0].day if bars else date.today() - timedelta(days=days)
    fc = {(f.day, f.model): f.sigma2_hat for f in s.scalars(select(VolForecast).where(
        VolForecast.ticker == t, VolForecast.horizon == 1, VolForecast.day >= start))}
    history = _champions(s, t)
    prev_close: dict[date, float] = {}
    for a, b in zip(bars, bars[1:]):
        prev_close[b.day] = a.close

    ewma, ewma_next = _ewma_var_before(bars)

    def band_for(day: date, base: float | None, fallback: float | None = None) -> dict[str, Any] | None:
        model, source = _champion_on(history, day), "stored"
        s2 = fc.get((day, model))
        if s2 is None and model != FALLBACK:
            model, s2 = FALLBACK, fc.get((day, FALLBACK))
        if s2 is None:  # before the daily forecast job existed: EWMA from returns through day-1
            model, source, s2 = FALLBACK, "computed", ewma.get(day, fallback)
        if s2 is None or base is None:
            return None
        sig = math.sqrt(s2)  # daily volatility in percent
        k = BAND_SIGMAS * sig / 100.0
        return {"day": day.isoformat(), "model": model, "source": source, "sigma_pct": round(sig, 4),
                "lower": round(base * math.exp(-k), 4), "upper": round(base * math.exp(k), 4)}

    band = [b for b in (band_for(bar.day, prev_close.get(bar.day)) for bar in bars) if b]
    nxt = None  # forecast for the next session, around the last close
    if bars:
        later = sorted({d for d, _ in fc if d > bars[-1].day})
        nxt_day = later[0] if later else next_trading_day(bars[-1].day)
        nxt = band_for(nxt_day, bars[-1].close, fallback=ewma_next)
    markers = alerts(s, "demo" if w.is_demo else "live", severity="medium,high", ticker=t, since=start)
    news = [_row(n) for n in s.scalars(select(NewsItem).where(NewsItem.ticker == t)
                                       .order_by(NewsItem.published_at.desc()).limit(15))]
    filings = [_row(f) for f in s.scalars(select(Filing).where(Filing.ticker == t)
                                          .order_by(Filing.published_at.desc()).limit(10))]
    champion = _champion_on(history, (bars[-1].day + timedelta(days=1)) if bars else date.today())
    return {"ticker": t, "name": w.name, "kind": w.kind,
            "prices": [{"day": b.day.isoformat(), "open": b.open, "high": b.high, "low": b.low,
                        "close": b.close, "volume": b.volume} for b in bars],
            "band": band, "next_band": nxt, "band_sigmas": BAND_SIGMAS,
            "champion": {"model": champion, "display": DISPLAY.get(champion, champion)},
            "markers": markers, "news": news, "filings": filings}


def pipeline(s: Session, mode: str, limit: int = 10) -> dict[str, Any]:
    etls = list(s.scalars(select(EtlRun).where(EtlRun.mode == mode)
                          .order_by(EtlRun.started_at.desc()).limit(min(limit, 50))))
    latest = etls[0] if etls else None
    dq = []
    if latest:
        dq = [_row(d) for d in s.scalars(select(DqResult).where(DqResult.etl_run_id == latest.etl_run_id)
                                         .order_by(DqResult.check_id, DqResult.ticker))]
    demo = mode == "demo"
    tickers = select(Watchlist.symbol).where(Watchlist.is_demo.is_(demo))
    last_bar = dict(s.execute(select(PriceBar.ticker, func.max(PriceBar.day))
                              .where(PriceBar.ticker.in_(tickers)).group_by(PriceBar.ticker)).all())
    last_news = s.scalar(select(func.max(NewsItem.first_seen_at)).where(NewsItem.ticker.in_(tickers)))
    last_filing = s.scalar(select(func.max(Filing.first_seen_at)).where(Filing.ticker.in_(tickers)))
    return {
        "etl_runs": [_row(e) for e in etls],
        "latest_dq": dq,
        "freshness": {"last_etl_finished_at": _iso(latest.finished_at) if latest else None,
                      "last_etl_status": latest.status if latest else None,
                      "last_price_day": {k: _iso(v) for k, v in sorted(last_bar.items())},
                      "last_news_seen_at": _iso(last_news), "last_filing_seen_at": _iso(last_filing)},
    }


def metrics(s: Session, mode: str, days: int = 30) -> dict[str, Any]:
    """Ops numbers and the forecasting table. Analyst accuracy arrives with labels (Phase 7)."""
    since = datetime.now().astimezone() - timedelta(days=days)
    rs = list(s.scalars(select(Run).where(_mode_filter(mode), Run.started_at >= since)))
    counted = [r for r in rs if r.status not in ("skipped_holiday",)]
    ok = [r for r in counted if r.status in ("done", "expired", "paused")]
    finished = [r for r in rs if r.llm_calls]
    by_status: dict[str, int] = {}
    for r in rs:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    latest_window = s.scalar(select(func.max(BacktestResult.window_end)))
    table = []
    if latest_window:
        demo = mode == "demo"
        q = (select(BacktestResult).join(Watchlist, Watchlist.symbol == BacktestResult.ticker)
             .where(BacktestResult.window_end == latest_window, Watchlist.is_demo.is_(demo))
             .order_by(BacktestResult.ticker, BacktestResult.model))
        table = [_row(b) for b in s.scalars(q)]
    return {
        "window_days": days,
        "runs": {"total": len(rs), "by_status": by_status,
                 "success_rate": round(len(ok) / len(counted), 4) if counted else None},
        "tokens_per_run": round(sum(r.tokens_in + r.tokens_out for r in finished) / len(finished))
        if finished else None,
        "llm_calls_per_run": round(sum(r.llm_calls for r in finished) / len(finished), 1)
        if finished else None,
        "backtest": {"window_end": _iso(latest_window), "rows": table},
        "evaluation": _latest_eval(s, mode),
        "latest_run": _latest_run(s, mode),
    }


def _latest_run(s: Session, mode: str) -> dict[str, Any] | None:
    """The newest finished run as totals only: no tickers, headlines or verdicts (DESIGN §9.4)."""
    # A paused run has finished its analysis and is only waiting at the approval gate.
    r = s.scalar(select(Run).where(_mode_filter(mode), Run.status.in_(("done", "expired", "paused")))
                 .order_by(Run.started_at.desc()).limit(1))
    if r is None:
        return None
    sev = dict(s.execute(select(VerdictRow.severity, func.count()).where(VerdictRow.run_id == r.run_id)
                         .group_by(VerdictRow.severity)).all())
    return {"run_type": r.run_type, "session_date": _iso(r.session_date),
            "started_at": _iso(r.started_at), "status": r.status,
            "stocks_analysed": sum(sev.values()),
            "flagged": sum(n for k, n in sev.items() if k in ("medium", "high")),
            "llm_calls": r.llm_calls}


def _latest_eval(s: Session, mode: str) -> dict[str, Any] | None:
    """The latest evaluation report (written by `cli eval run`), trimmed for the Metrics page."""
    from sqlalchemy.exc import ProgrammingError

    from app.db.models import EvalReport

    try:
        with s.begin_nested():  # a database not yet migrated to 0005 must not break /metrics
            row = s.scalar(select(EvalReport).where(EvalReport.mode == mode)
                           .order_by(EvalReport.created_at.desc()).limit(1))
    except ProgrammingError:
        return None
    if row is None:
        return None
    rep = dict(row.report)
    for key in ("news_analyst", "filings_analyst"):
        for system in ("rules", "llm"):
            if isinstance(rep.get(key, {}).get(system), dict):
                rep[key][system] = {k: v for k, v in rep[key][system].items()
                                    if k != "impact_confusion"}
    rep["created_at"] = row.created_at.isoformat()
    return rep
