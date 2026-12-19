"""The staged ETL pipeline (DESIGN §4A): extract -> validate -> load -> features -> record.

Filings are loaded before prices so a same-day corporate action explains a DQ-7 jump.

- pre_market: news and filings only (no new price bar exists before the open, F1).
- post_close: prices (+ India VIX), bhavcopy cross-check, news, filings, features.
- backfill:   filings (for corporate actions), prices and features from a start date; no news.

One source failing never fails the others; one ticker failing a check is marked "not analysed"
for runs on that session (`blocked`). Every write is idempotent. Stage 5 (post_close) writes volatility
forecasts (DESIGN §4B).
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calendar import IST, holiday_name, is_trading_day
from app.db import repo
from app.db.models import EtlRun, FeatureDaily, Filing, NewsItem, PriceBar, Watchlist
from app.db.session import session_scope
from app.etl import checks, features, load
from app.etl.corporate_actions import KNOWN_ACTIONS, bhav_row
from app.etl.events import PRICE_ADJUSTING_EVENTS
from app.etl.extract.live import Extractor, Raw
from app.etl.extract.nse_rss import WatchItem
from app.timeutil import utcnow
from app.watchlist import INDEX_ROWS, live_watchlist_rows

log = logging.getLogger(__name__)

PRICE_LOOKBACK_DAYS = 60  # calendar days fetched on a daily run (covers DQ-6's 30 sessions)
FEATURE_LOOKBACK_DAYS = 120  # bars loaded to recompute features (rv_22 needs history)
FEATURE_WRITE_DAYS = 30  # daily runs rewrite only recent feature rows
HISTORY_START = date(2019, 1, 1)  # same start as `etl backfill`
MIN_HISTORY_BARS = 250  # fewer stored bars than this: a newly monitored stock, fetch from HISTORY_START
ACTION_WINDOW = 3  # days either side of a corporate action that explain a jump


@dataclass
class EtlOutcome:
    etl_run_id: str
    status: str
    counts: dict[str, Any]
    results: list[checks.CheckResult] = field(default_factory=list)

    @property
    def blocked(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for r in self.results:
            if r.blocks:
                out[r.ticker].append(r.check_id)
        return dict(out)


def _watch(s: Session, demo: bool) -> tuple[list[WatchItem], list[WatchItem]]:
    rows = s.scalars(select(Watchlist).where(Watchlist.is_demo.is_(demo)).order_by(Watchlist.symbol))
    eq, idx = [], []
    for w in rows:
        item = WatchItem(w.symbol, w.name, list(w.aliases or []), list(w.must_match or []),
                         w.yf_symbol, w.kind)
        if w.kind == "index":
            idx.append(item)
        elif w.active:
            eq.append(item)
    return eq, idx


def _seed(s: Session, mode: str, etl_run_id: str) -> None:
    """Reference data, inserted only if missing so dashboard edits are never overwritten."""
    if mode == "demo":
        from app.demo.fixtures import watchlist_rows
        repo.insert_watchlist_missing(s, watchlist_rows())
        return
    repo.insert_watchlist_missing(s, live_watchlist_rows() + INDEX_ROWS)
    known = [{**a, "published_at": datetime.combine(a["ex_date"], time(9, 0), tzinfo=IST),
              "details": a["subject"], "source": "seed"} for a in KNOWN_ACTIONS]
    repo.insert_filings(s, known, etl_run_id)


def short_history(s: Session, tickers: list[str]) -> set[str]:
    """Monitored stocks with fewer than MIN_HISTORY_BARS stored bars, i.e. newly switched on."""
    if not tickers:
        return set()
    q = (select(PriceBar.ticker, func.count()).where(PriceBar.ticker.in_(tickers))
         .group_by(PriceBar.ticker))
    have = {t: n for t, n in s.execute(q)}
    return {t for t in tickers if have.get(t, 0) < MIN_HISTORY_BARS}


def _actions(s: Session, ticker: str) -> dict[date, str]:
    """Dates of price-adjusting corporate actions (split, bonus, demerger) for a ticker."""
    q = select(Filing.ex_date, Filing.event_hint).where(
        Filing.ticker == ticker, Filing.ex_date.is_not(None),
        Filing.event_hint.in_(PRICE_ADJUSTING_EVENTS))
    return {d: e for d, e in s.execute(q)}


def _near_action(d: date, actions: dict[date, str]) -> bool:
    return any(abs((d - a).days) <= ACTION_WINDOW for a in actions)


class _Run:
    """State for one pipeline execution."""

    def __init__(self, etl_run_id: str, extractor: Extractor, now: datetime) -> None:
        self.id = etl_run_id
        self.x = extractor
        self.now = now
        self.counts: dict[str, Any] = {}
        self.results: list[checks.CheckResult] = []
        self.errors: list[str] = []
        self.fresh: set[str] = set()  # newly monitored stocks that need their full history
        self._bhav: dict[date, dict[str, dict[str, Any]] | None] = {}

    def raw(self, s: Session, raws: list[Raw]) -> None:
        for r in raws:
            load.save_raw(s, self.id, r.source, r.payload, r.url)

    def bhavcopy(self, s: Session, day: date) -> dict[str, dict[str, Any]] | None:
        if day not in self._bhav:
            try:
                data, raws = self.x.bhavcopy(day)
                self.raw(s, raws)
            except Exception as exc:  # noqa: BLE001
                self.errors.append(f"bhavcopy {day}: {exc}")
                data = None
            self._bhav[day] = data
        return self._bhav[day]


# --- prices ----------------------------------------------------------------------------------


def _row_checks(
    r: _Run, s: Session, item: WatchItem, rows: list[dict[str, Any]], session_date: date,
    *, final: bool,
) -> tuple[list[dict[str, Any]], list[checks.CheckResult]]:
    """DQ-2/3/4/5/7/9 on one ticker's fetched bars. Returns the clean rows and the results."""
    rows = sorted(rows, key=lambda x: x["day"])
    res = [checks.dq2_uniqueness(item.symbol, [x["day"].isoformat() for x in rows])]
    seen: set[date] = set()
    rows = [x for x in rows if not (x["day"] in seen or seen.add(x["day"]))]  # keep first copy
    res += [checks.dq3_ohlc(item.symbol, rows), checks.dq5_calendar(item.symbol, rows),
            checks.dq4_volume(item.symbol, rows, item.kind)]
    if item.kind == "equity":
        res.append(checks.dq9_stale(item.symbol, rows))
        first = rows[0]["day"] if rows else session_date
        prev = s.scalar(select(PriceBar.close).where(PriceBar.ticker == item.symbol,
                                                     PriceBar.day < first)
                        .order_by(PriceBar.day.desc()).limit(1))
        clean_for_jumps = [x for x in rows if x["close"] and x["close"] > 0]
        jumps = checks.find_jumps(clean_for_jumps, prev)
        actions = _actions(s, item.symbol)
        confirmed = set()
        for d, lr in jumps.items():
            if not _near_action(d, actions):
                bhav = r.bhavcopy(s, d)
                if checks.confirmed_by_bhavcopy(lr, bhav_row(bhav, item.symbol)):
                    confirmed.add(d)
        res.append(checks.dq7_jumps(item.symbol, jumps, actions, confirmed))
    bad: dict[str, str] = {}
    for c in res:
        for k in c.bad_keys:
            bad.setdefault(k, c.check_id)
    clean = []
    for x in rows:
        k = x["day"].isoformat()
        if k in bad:
            load.quarantine(s, r.id, "price_bars", f"{item.symbol}:{k}", bad[k],
                            f"failed {bad[k]}", x)
        else:
            clean.append(x)
    if not final:  # a refill's own results replace nothing; only the final pass is recorded
        return clean, []
    return clean, res


def _prices_stage(r: _Run, s: Session, eq: list[WatchItem], idx: list[WatchItem],
                  run_type: str, session_date: date, since: date | None) -> bool:
    items = eq + idx
    start = since or session_date - timedelta(days=PRICE_LOOKBACK_DAYS)
    # Newly monitored stocks get their full history in a second request (backfills already do).
    longer = [] if since else [w for w in eq if w.symbol in r.fresh]
    groups = [(start, [w for w in items if w not in longer]), (HISTORY_START, longer)]
    try:
        fetched = []
        for g_start, g_items in groups:
            if not g_items:
                continue
            rows, raws = r.x.prices({(w.yf_symbol or w.symbol): w.symbol for w in g_items},
                                    g_start, session_date)
            fetched += rows
            r.raw(s, raws)
    except Exception as exc:  # noqa: BLE001
        r.errors.append(f"prices: {exc}")
        r.counts["prices"] = {"error": str(exc)}
        for w in eq:
            r.results.append(checks.dq1_freshness(w.symbol, [], session_date))
        return False
    by_t: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in fetched:
        by_t[row["ticker"]].append(row)

    bhav = r.bhavcopy(s, session_date) if run_type == "post_close" else None
    c = {"in": len(fetched), "inserted": 0, "updated": 0, "quarantined": 0, "refilled": 0}
    for w in items:
        try:
            rows = by_t.get(w.symbol, [])
            clean, res = _row_checks(r, s, w, rows, session_date, final=True)
            c["quarantined"] += len(rows) - len(clean)
            ins, upd = load.upsert_bars(s, [{**x, "ticker": w.symbol} for x in clean])
            c["inserted"] += ins
            c["updated"] += upd
            r.results += res
            if w.kind != "equity":
                continue
            if run_type == "post_close":
                yf_close = next((x["close"] for x in clean if x["day"] == session_date), None)
                b = bhav_row(bhav, w.symbol)
                r.results.append(checks.dq8_cross_source(w.symbol, yf_close,
                                                         b["close"] if b else None))
            r.results += _gaps_and_freshness(r, s, w, session_date, c)
        except Exception as exc:  # noqa: BLE001 - one ticker never fails the run
            log.exception("price checks failed for %s", w.symbol)
            r.errors.append(f"{w.symbol}: {exc}")
            r.results.append(checks.CheckResult("DQ-1", w.symbol, "error", False,
                                                {"exception": str(exc)}))
    r.counts["prices"] = c
    return True


def _days(s: Session, ticker: str, start: date, end: date) -> list[date]:
    return list(s.scalars(select(PriceBar.day).where(PriceBar.ticker == ticker,
                                                     PriceBar.day.between(start, end))))


def _gaps_and_freshness(r: _Run, s: Session, w: WatchItem, session_date: date,
                        c: dict[str, int]) -> list[checks.CheckResult]:
    window_start = session_date - timedelta(days=checks.GAP_WINDOW * 2 + 20)
    first = s.scalar(select(func.min(PriceBar.day)).where(PriceBar.ticker == w.symbol))
    missing = checks.missing_sessions(_days(s, w.symbol, window_start, session_date), session_date,
                                      first_day=first)
    refilled = False
    if missing:  # DQ-6: refill once from the source, then re-check
        refilled = True
        try:
            rows, raws = r.x.prices({(w.yf_symbol or w.symbol): w.symbol}, min(missing), session_date)
            r.raw(s, raws)
            clean, _ = _row_checks(r, s, w, rows, session_date, final=False)
            ins, _upd = load.upsert_bars(s, [{**x, "ticker": w.symbol} for x in clean])
            c["refilled"] += ins
        except Exception as exc:  # noqa: BLE001
            r.errors.append(f"refill {w.symbol}: {exc}")
        missing = checks.missing_sessions(_days(s, w.symbol, window_start, session_date),
                                          session_date, first_day=first)
    return [checks.dq6_gaps(w.symbol, missing, refilled),
            checks.dq1_freshness(w.symbol, _days(s, w.symbol, session_date, session_date),
                                 session_date)]


# --- news and filings ------------------------------------------------------------------------


def _window_start(session_date: date) -> datetime:
    return datetime.combine(session_date - timedelta(days=1), time.min, tzinfo=IST)


def _news_stage(r: _Run, s: Session, eq: list[WatchItem], session_date: date) -> None:
    c = {"in": 0, "dropped_irrelevant": 0, "inserted": 0, "quarantined": 0, "errors": 0}
    start = _window_start(session_date)
    for w in eq:
        try:
            rows, dropped, raws = r.x.news(w)
            r.raw(s, raws)
        except Exception as exc:  # noqa: BLE001
            r.errors.append(f"news {w.symbol}: {exc}")
            c["errors"] += 1
            continue
        c["in"] += len(rows) + dropped
        c["dropped_irrelevant"] += dropped
        res10, keep = checks.dq10_timestamps(w.symbol, rows, r.now, start)
        for it in rows:
            if str(it.get("url")) in res10.bad_keys:
                load.quarantine(s, r.id, "news_items", str(it.get("url")), "DQ-10",
                                "bad timestamp", it)
        c["quarantined"] += len(res10.bad_keys)
        hashes = [repo.url_hash(it["url"]) for it in keep]
        res2 = checks.dq2_uniqueness(w.symbol, hashes, "news_items")
        uniq = list({repo.url_hash(it["url"]): it for it in reversed(keep)}.values())
        c["inserted"] += repo.insert_news(s, uniq, r.id)
        today = sum(1 for it in uniq if it["published_at"] >= r.now - timedelta(days=1))
        r.results += [res10, res2, checks.dq12_news_volume(w.symbol, today,
                                                           _daily_news_counts(s, w.symbol, r.now))]
    r.counts["news"] = c


def _daily_news_counts(s: Session, ticker: str, now: datetime) -> list[int]:
    day = func.date(func.timezone("Asia/Kolkata", NewsItem.published_at))
    q = (select(day, func.count()).where(NewsItem.ticker == ticker,
                                         NewsItem.published_at >= now - timedelta(days=21),
                                         NewsItem.published_at < now - timedelta(days=1))
         .group_by(day))
    counts = {d: n for d, n in s.execute(q)}
    days = [(now - timedelta(days=i)).astimezone(IST).date() for i in range(2, 22)]
    return [counts.get(d, 0) for d in reversed(days)]


def _filings_stage(r: _Run, s: Session, eq: list[WatchItem], session_date: date) -> None:
    try:
        parsed, raws = r.x.filings(eq)
        r.raw(s, raws)
    except Exception as exc:  # noqa: BLE001
        r.errors.append(f"filings: {exc}")
        r.counts["filings"] = {"error": str(exc)}
        return
    r.results.append(checks.dq11_filing_match(parsed.total, len(parsed.rows), parsed.unmatched_near))
    by_t: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.rows:
        by_t[row["ticker"]].append(row)
    c = {"in": parsed.total, "matched": len(parsed.rows), "inserted": 0, "quarantined": 0}
    start = _window_start(session_date)
    for ticker, rows in by_t.items():
        res10, keep = checks.dq10_timestamps(ticker, rows, r.now, start)
        for it in rows:
            if str(it.get("url")) in res10.bad_keys:
                load.quarantine(s, r.id, "filings", str(it.get("url")), "DQ-10", "bad timestamp", it)
        c["quarantined"] += len(res10.bad_keys)
        c["inserted"] += repo.insert_filings(s, keep, r.id)
        r.results.append(res10)
    r.counts["filings"] = c


# --- features --------------------------------------------------------------------------------


def _features_stage(r: _Run, s: Session, eq: list[WatchItem], idx: list[WatchItem],
                    session_date: date, backfill: bool) -> None:
    start = None if backfill else session_date - timedelta(days=FEATURE_LOOKBACK_DAYS)
    write_from = None if backfill else session_date - timedelta(days=FEATURE_WRITE_DAYS)
    vix: dict[date, float] = {}
    for w in idx:
        if w.symbol == "INDIAVIX":
            vix = {b["day"]: b["close"] for b in load.bars_for(s, w.symbol, start, session_date)}
    c = {"inserted": 0, "updated": 0, "ex_dates": {}}
    for w in eq:
        full = w.symbol in r.fresh  # newly monitored: compute features over its whole history
        bars = load.bars_for(s, w.symbol, None if full else start, session_date)
        actions = _actions(s, w.symbol)
        ex = {d for d in checks.find_jumps(bars) if _near_action(d, actions)}
        rows = features.compute(bars, vix, ex, w.symbol)
        if write_from and not full:
            rows = [x for x in rows if x["day"] >= write_from]
        ins, upd = load.upsert_features(s, rows)
        c["inserted"] += ins
        c["updated"] += upd
        if ex:
            c["ex_dates"][w.symbol] = sorted(d.isoformat() for d in ex)
    c["vix_days"] = len(vix)
    r.counts["features"] = c


def forecast_eligibility(s: Session, tickers: list[str]) -> dict[str, int]:
    """Clean (non-empty) returns per ticker; under MIN_CLEAN_SESSIONS means no forecasting."""
    q = (select(FeatureDaily.ticker, func.count()).where(FeatureDaily.log_ret.is_not(None),
                                                        FeatureDaily.ticker.in_(tickers))
         .group_by(FeatureDaily.ticker))
    got = dict(s.execute(q).all())
    return {t: got.get(t, 0) for t in tickers}


# --- forecasting (stage 5) -------------------------------------------------------------------


def _forecast_stage(r: _Run, tickers: list[str], session_date: date) -> None:
    """Tomorrow's volatility forecasts per eligible ticker; Fridays also re-pick champions."""
    import time as _time

    from app.forecast import service

    t0 = _time.monotonic()
    out: dict[str, Any] = {}
    for t in tickers:
        try:
            with session_scope() as s:
                out[t] = service.daily_step(s, t, session_date)
        except Exception as exc:  # noqa: BLE001 - one ticker never fails the run
            log.exception("forecast failed for %s", t)
            r.errors.append(f"forecast {t}: {exc}")
            out[t] = {"error": str(exc)}
    r.counts["forecast"] = {"tickers": out, "seconds": round(_time.monotonic() - t0, 1)}


# --- embeddings (Phase 7) --------------------------------------------------------------------


def _embed_stage(r: _Run) -> None:
    """Embed newly stored news and filings for the chat agent. A failure is recorded in the
    counts only: it degrades chat to keyword search and never changes the ETL status."""
    from app.embed import embed_missing

    try:
        with session_scope() as s:
            r.counts["embedded"] = embed_missing(s)
    except Exception as exc:  # noqa: BLE001
        log.exception("embedding stage failed")
        r.counts["embedded"] = {"error": f"{type(exc).__name__}: {exc}"[:300]}


# --- orchestration ---------------------------------------------------------------------------


def run_etl(
    run_type: str,
    session_date: date,
    *,
    mode: str,
    extractor: Extractor,
    since: date | None = None,
    now: datetime | None = None,
    run_id: str | None = None,
) -> EtlOutcome:
    """Run the pipeline for one session. Never raises for a source or ticker failure."""
    if run_type not in ("pre_market", "post_close", "backfill"):
        raise ValueError(f"unknown run_type {run_type!r}")
    now = now or utcnow()
    etl_run_id = f"etl-{session_date.isoformat()}-{run_type}-{uuid.uuid4().hex[:8]}"
    with session_scope() as s:
        s.add(EtlRun(etl_run_id=etl_run_id, run_id=run_id, run_type=run_type,
                     session_date=session_date, mode=mode, started_at=now, status="running",
                     counts={}))
    if run_type != "backfill" and not is_trading_day(session_date):
        return _finish(etl_run_id, "skipped_holiday", {"reason": holiday_name(session_date)}, [], [])

    r = _Run(etl_run_id, extractor, now)
    with session_scope() as s:
        _seed(s, mode, etl_run_id)
        eq, idx = _watch(s, demo=(mode == "demo"))
        if run_type == "post_close":
            r.fresh = short_history(s, [w.symbol for w in eq])
    r.counts["tickers"] = len(eq)
    if r.fresh:
        r.counts["history_filled"] = sorted(r.fresh)
    # Filings load first so DQ-7 can see today's split/bonus/demerger announcements.
    with session_scope() as s:
        _filings_stage(r, s, eq, session_date)
    if run_type in ("pre_market", "post_close"):
        with session_scope() as s:
            _news_stage(r, s, eq, session_date)
    prices_ok = True
    if run_type in ("post_close", "backfill"):
        with session_scope() as s:
            prices_ok = _prices_stage(r, s, eq, idx, run_type, session_date, since)
    if prices_ok and run_type in ("post_close", "backfill"):
        with session_scope() as s:
            _features_stage(r, s, eq, idx, session_date, backfill=(run_type == "backfill"))
            elig = forecast_eligibility(s, [w.symbol for w in eq])
        r.counts["forecast_eligible"] = sorted(t for t, n in elig.items()
                                               if n >= features.MIN_CLEAN_SESSIONS)
        r.counts["clean_sessions"] = elig
    if prices_ok and run_type == "post_close":
        _forecast_stage(r, r.counts["forecast_eligible"], session_date)
    if run_type in ("pre_market", "post_close"):
        _embed_stage(r)
    with session_scope() as s:
        r.counts["raw_purged"] = load.purge_raw(s, now)

    blocking = any(c.blocks for c in r.results)
    status = "failed" if not prices_ok else ("partial" if (blocking or r.errors) else "ok")
    return _finish(etl_run_id, status, r.counts, r.results, r.errors)


def _finish(etl_run_id: str, status: str, counts: dict[str, Any],
            results: list[checks.CheckResult], errors: list[str]) -> EtlOutcome:
    with session_scope() as s:
        load.save_dq(s, etl_run_id, results)
        run = s.get(EtlRun, etl_run_id)
        run.status, run.finished_at = status, utcnow()
        run.counts = {**counts, "dq": dq_summary(results)}
        run.error = "; ".join(errors)[:4000] or None
    return EtlOutcome(etl_run_id, status, counts, results)


def dq_summary(results: list[checks.CheckResult]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "failed": 0})
    for c in results:
        out[c.check_id]["passed" if c.passed else "failed"] += 1
    return dict(sorted(out.items(), key=lambda kv: int(kv[0].split("-")[1])))
