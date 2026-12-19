"""Evaluation scripts (DESIGN §11). Every number is computed in code from stored data.

- Analysts: each labelled headline (filing) goes to the news (filings) analyst on its own, once
  with the rules baseline and once with the LLM chain; direction / event-type accuracy and impact
  macro-F1 against the human label, with confusion matrices.
- Critic model choice: on the dev set, each item's LLM findings are reviewed by each candidate
  critic model; severity vs the labelled impact decides (macro-F1, then fewer tokens).
- Alerts (event study): share of high/medium alerts followed within 2 sessions by an unusual move
  (|z| >= 2, z = log return / std of the previous 60 returns), and the share of |z| >= 3 moves that
  had an alert (miss rate); quant-only alerts are the baseline. Needs 10 trading days of runs.
- Operations: run success rate, median run time, tokens and LLM calls per run, expired approvals.
- Forecasting: the latest rolling backtest per model (from backtest_results).

`build_report` returns one JSON-able dict (stored in eval_reports for the Metrics page);
`render_markdown` turns it into docs/EVALUATION.md.
"""

from __future__ import annotations

import logging
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from typing import Any, get_args

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.analysts import run_filings_analyst, run_news_analyst
from app.agents.critic import llm_review, rules_verdict
from app.agents.schemas import Bundle, FilingInput, Finding, Impact, NewsInput, Signal
from app.calendar import IST
from app.config import NOT_ADVICE_FOOTER
from app.db.models import (BacktestResult, FeatureDaily, Filing, Label, NewsItem, Run, VerdictRow,
                           Watchlist)
from app.llm import LLMClient
from app.timeutil import utcnow

log = logging.getLogger(__name__)

IMPACTS: list[str] = list(get_args(Impact))
SIGNALS: list[str] = list(get_args(Signal))
MIN_EVENT_DAYS = 10
Z_HIT, Z_MISS, Z_WINDOW = 2.0, 3.0, 60
ANALYSED = ("done", "paused", "expired")


# --- metrics ---------------------------------------------------------------------------------


def accuracy(y_true: Sequence[str], y_pred: Sequence[str]) -> float | None:
    if not y_true:
        return None
    return round(sum(a == b for a, b in zip(y_true, y_pred, strict=True)) / len(y_true), 4)


def macro_f1(y_true: Sequence[str], y_pred: Sequence[str], classes: Sequence[str]) -> float | None:
    """Unweighted mean F1 over the classes that occur in the labels or the predictions."""
    if not y_true:
        return None
    present = [c for c in classes if c in set(y_true) | set(y_pred)]
    f1s = []
    for c in present:
        tp = sum(t == c and p == c for t, p in zip(y_true, y_pred, strict=True))
        fp = sum(t != c and p == c for t, p in zip(y_true, y_pred, strict=True))
        fn = sum(t == c and p != c for t, p in zip(y_true, y_pred, strict=True))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return round(sum(f1s) / len(f1s), 4) if f1s else None


def confusion(y_true: Sequence[str], y_pred: Sequence[str], classes: Sequence[str]) -> dict:
    """{true: {pred: count}} over `classes`."""
    m = {t: {p: 0 for p in classes} for t in classes}
    for t, p in zip(y_true, y_pred, strict=True):
        if t in m and p in m[t]:
            m[t][p] += 1
    return m


# --- analysts --------------------------------------------------------------------------------


def _labelled(s: Session, item_type: str, split: str | None) -> list[tuple[Label, Any, str]]:
    """(label, item, company name) for each label of a type whose item still exists."""
    q = select(Label).where(Label.item_type == item_type)
    if split:
        q = q.where(Label.split == split)
    out = []
    for lab in s.scalars(q.order_by(Label.labelled_at)):
        item = (s.get(NewsItem, lab.item_id) if item_type == "news"
                else s.get(Filing, int(lab.item_id)) if lab.item_id.isdigit() else None)
        if item is None:
            continue
        w = s.get(Watchlist, item.ticker)
        out.append((lab, item, w.name if w else item.ticker))
    return out


def single_bundle(item: Any, name: str) -> Bundle:
    """A bundle holding just one headline or one filing (how each labelled item is scored)."""
    day = item.published_at.astimezone(IST).date().isoformat()
    if isinstance(item, NewsItem):
        return Bundle(ticker=item.ticker, name=name, session_date=day, news=[NewsInput(
            id=f"news:{item.url_hash[:16]}", title=item.title, summary=item.summary,
            source=item.source, tier=item.tier, published_at=item.published_at.isoformat())])
    return Bundle(ticker=item.ticker, name=name, session_date=day, filings=[FilingInput(
        id=f"filing:{item.id}", subject=item.subject, details=item.details,
        event_hint=item.event_hint, published_at=item.published_at.isoformat())])


def _analyse(item_type: str, bundle: Bundle, chain: Sequence[LLMClient],
             usage: list[dict[str, Any]]) -> Finding:
    run = run_news_analyst if item_type == "news" else run_filings_analyst
    return run(bundle, chain, usage=usage)


def analyst_eval(s: Session, item_type: str, split: str | None,
                 chain: Sequence[LLMClient] = (),
                 cache: dict[str, Finding] | None = None) -> dict[str, Any]:
    """Rules vs LLM on labelled items of one type. With no chain, only the rules baseline.
    LLM findings are stored in `cache` (by label item id) so the critic comparison reuses them."""
    rows = _labelled(s, item_type, split)
    result: dict[str, Any] = {"n": len(rows), "split": split or "all"}
    systems: list[tuple[str, Sequence[LLMClient]]] = [("rules", ())] + ([("llm", chain)] if chain else [])
    for name, ch in systems:
        usage: list[dict[str, Any]] = []
        preds: list[Finding] = [_analyse(item_type, single_bundle(it, nm), ch, usage)
                                for _, it, nm in rows]
        if name == "llm" and cache is not None:
            cache.update({f"{item_type}:{lab.item_id}": f for (lab, _, _), f in zip(rows, preds)})
        truth_sig = [lab.true_signal or "neutral" for lab, _, _ in rows]
        truth_imp = [lab.impact or "none" for lab, _, _ in rows]
        sig = [p.signal for p in preds]
        imp = [p.impact for p in preds]
        r: dict[str, Any] = {
            "direction_accuracy": accuracy(truth_sig, sig),
            "impact_macro_f1": macro_f1(truth_imp, imp, IMPACTS),
            "impact_accuracy": accuracy(truth_imp, imp),
            "impact_confusion": confusion(truth_imp, imp, IMPACTS),
            "methods": dict(Counter(p.method for p in preds)),
            "models": dict(Counter(p.model for p in preds if p.model)),
            "tokens": sum(u["tokens_in"] + u["tokens_out"] for u in usage),
            "failed_calls": sum(1 for u in usage if not u.get("ok")),
        }
        if item_type == "filing":
            truth_ev = [lab.event_type or "other" for lab, _, _ in rows]
            r["event_type_accuracy"] = accuracy(truth_ev, [p.event_type or "other" for p in preds])
        result[name] = r
    if "llm" in result and result["rules"]["impact_macro_f1"] is not None:
        result["llm_minus_rules_f1"] = round(
            (result["llm"]["impact_macro_f1"] or 0) - result["rules"]["impact_macro_f1"], 4)
    return result


def critic_comparison(s: Session, analyst_chain: Sequence[LLMClient],
                      candidates: dict[str, Sequence[LLMClient]], split: str = "dev",
                      cache: dict[str, Finding] | None = None) -> dict:
    """Each candidate critic reviews the same LLM findings for every dev item; the one whose
    severity best matches the labelled impact wins (macro-F1, ties -> fewer tokens).

    The comparison is only valid if every finding came from the LLM and every critic call
    succeeded; otherwise `winner` is None and `inconclusive` says why (a budget or rate limit
    would otherwise make both candidates fall back to the same rules answer and tie)."""
    rows = _labelled(s, "news", split) + _labelled(s, "filing", split)
    cases = []
    for lab, it, nm in rows:
        bundle = single_bundle(it, nm)
        kind = "news" if isinstance(it, NewsItem) else "filing"
        finding = (cache or {}).get(f"{kind}:{lab.item_id}") or _analyse(kind, bundle, analyst_chain, [])
        cases.append((lab.impact or "none", bundle, finding))
    out: dict[str, Any] = {"n": len(cases), "split": split, "models": {}}
    truth = [c[0] for c in cases]
    for name, chain in candidates.items():
        usage: list[dict[str, Any]] = []
        sev = []
        for _, bundle, f in cases:
            base = rules_verdict(bundle, [f])
            v, _ = llm_review(bundle, [f], base, chain, allow_revision=False, usage=usage)
            sev.append(v.severity if v.severity in IMPACTS else "none")
        out["models"][name] = {
            "severity_macro_f1": macro_f1(truth, sev, IMPACTS),
            "severity_accuracy": accuracy(truth, sev),
            "llm_reviews": sum(1 for u in usage if u.get("ok")),
            "failed_calls": sum(1 for u in usage if not u.get("ok")),
            "tokens": sum(u["tokens_in"] + u["tokens_out"] for u in usage),
        }
    ranked = sorted(out["models"].items(),
                    key=lambda kv: (-(kv[1]["severity_macro_f1"] or 0), kv[1]["tokens"]))
    rules_findings = sum(1 for _, _, f in cases if f.method != "llm")
    failed = {m: v["failed_calls"] for m, v in out["models"].items() if v["failed_calls"]}
    reasons = ([f"{rules_findings} of {len(cases)} findings fell back to rules"] if rules_findings else []) + [
        f"{m}: {n} failed calls" for m, n in failed.items()]
    out["inconclusive"] = "; ".join(reasons) or None
    out["winner"] = ranked[0][0] if ranked and cases and not reasons else None
    return out


# --- event study -----------------------------------------------------------------------------


def _zscores(s: Session, tickers: list[str]) -> dict[str, dict[date, float]]:
    """z = log return / std of the previous 60 returns (data up to the day before; no
    look-ahead). Ex-dates are skipped."""
    out: dict[str, dict[date, float]] = {}
    for t in tickers:
        rows = s.execute(select(FeatureDaily.day, FeatureDaily.log_ret, FeatureDaily.is_ex_date)
                         .where(FeatureDaily.ticker == t).order_by(FeatureDaily.day)).all()
        hist: list[float] = []
        z: dict[date, float] = {}
        for day, r, ex in rows:
            if r is None or ex:
                continue
            if len(hist) >= 20:
                sd = statistics.pstdev(hist[-Z_WINDOW:])
                if sd > 0:
                    z[day] = r / sd
            hist.append(r)
        out[t] = z
    return out


def event_study(s: Session, mode: str) -> dict[str, Any]:
    """Did medium/high alerts precede unusual moves, and how many big moves had no alert?"""
    rows = s.execute(
        select(VerdictRow.ticker, Run.session_date, VerdictRow.severity, VerdictRow.evidence_ids)
        .join(Run, Run.run_id == VerdictRow.run_id)
        .where(Run.mode == mode, Run.run_type == "post_close", Run.status.in_(ANALYSED),
               Run.session_date.is_not(None))).all()
    days = sorted({r.session_date for r in rows})
    res: dict[str, Any] = {"trading_days": len(days), "needed": MIN_EVENT_DAYS,
                           "status": "ok" if len(days) >= MIN_EVENT_DAYS else "pending"}
    if not rows:
        return res
    alerts: dict[tuple[str, date], tuple[str, bool]] = {}
    for t, d, sev, ev in rows:
        if sev in ("medium", "high"):
            quant_only = bool(ev) and all(e.startswith("bar:") for e in ev)
            alerts[(t, d)] = (sev, quant_only)
    z = _zscores(s, sorted({r.ticker for r in rows}))
    all_days = sorted({d for zt in z.values() for d in zt})

    def after(d: date, n: int) -> list[date]:
        return [x for x in all_days if x > d][:n]

    def hit(t: str, d: date) -> bool | None:
        nxt = after(d, 2)
        if len(nxt) < 1:
            return None  # too recent to judge
        return any(abs(z[t].get(x, 0.0)) >= Z_HIT for x in nxt)

    groups: dict[str, list[bool]] = defaultdict(list)
    for (t, d), (sev, quant_only) in alerts.items():
        h = hit(t, d)
        if h is None:
            continue
        groups["all"].append(h)
        groups[sev].append(h)
        groups["quant_only" if quant_only else "with_text"].append(h)
    res["alerts"] = {k: {"n": len(v), "hit_rate": round(sum(v) / len(v), 4) if v else None}
                     for k, v in groups.items()}
    covered = set(days)
    big = [(t, d) for t, zt in z.items() for d, v in zt.items() if abs(v) >= Z_MISS and d in covered]
    missed = [(t, d) for t, d in big if (t, d) not in alerts]
    res["big_moves"] = {"n": len(big), "missed": len(missed),
                        "miss_rate": round(len(missed) / len(big), 4) if big else None}
    return res


# --- operations and forecasting --------------------------------------------------------------


def ops(s: Session, mode: str, days: int = 30) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    runs = list(s.scalars(select(Run).where(Run.mode == mode, Run.started_at >= since)))
    counted = [r for r in runs if r.status not in ("skipped_holiday", "too_early", "already_done")]
    ok = [r for r in counted if r.status in ANALYSED]
    started = [r for r in counted if r.status != "missed_late"]  # GitHub started it in its window
    secs = [(r.finished_at - r.started_at).total_seconds() for r in ok
            if r.finished_at and r.status == "done"]
    llm = [r for r in runs if r.llm_calls]
    expired = s.scalar(select(func.count()).select_from(VerdictRow).join(Run)
                       .where(Run.mode == mode, Run.started_at >= since,
                              VerdictRow.approval == "expired")) or 0
    return {
        "window_days": days, "runs": len(runs),
        "by_status": dict(Counter(r.status for r in runs)),
        "success_rate": round(len(ok) / len(counted), 4) if counted else None,
        "success_rate_started": round(len(ok) / len(started), 4) if started else None,
        "median_run_seconds": round(statistics.median(secs)) if secs else None,
        "tokens_per_run": round(statistics.mean(r.tokens_in + r.tokens_out for r in llm)) if llm else None,
        "llm_calls_per_run": round(statistics.mean(r.llm_calls for r in llm), 1) if llm else None,
        "approvals_expired": expired,
    }


def forecasting(s: Session, mode: str) -> dict[str, Any]:
    """Mean QLIKE, VaR breach rate and Kupiec rejections per model at the latest window."""
    w = s.scalar(select(func.max(BacktestResult.window_end)))
    if w is None:
        return {"window_end": None, "models": {}}
    rows = list(s.scalars(select(BacktestResult).join(Watchlist, Watchlist.symbol == BacktestResult.ticker)
                          .where(BacktestResult.window_end == w, Watchlist.is_demo.is_(mode == "demo"))))
    by: dict[str, list[BacktestResult]] = defaultdict(list)
    for r in rows:
        by[r.model].append(r)
    best = Counter(min((r for r in rows if r.ticker == t and r.qlike is not None),
                       key=lambda r: r.qlike).model for t in {r.ticker for r in rows}
                   if any(r.ticker == t and r.qlike is not None for r in rows))

    def mean(xs: list[float | None]) -> float | None:
        xs = [x for x in xs if x is not None]
        return round(statistics.mean(xs), 4) if xs else None

    return {"window_end": w.isoformat(), "tickers": len({r.ticker for r in rows}), "models": {
        m: {"mean_qlike": mean([r.qlike for r in rs]), "mean_var95_breach": mean([r.var95_breach_rate for r in rs]),
            "kupiec_rejections": sum(1 for r in rs if r.kupiec_p is not None and r.kupiec_p < 0.05),
            "best_on": best.get(m, 0), "champion_on": sum(1 for r in rs if r.is_champion)}
        for m, rs in sorted(by.items())}}


# --- report ----------------------------------------------------------------------------------


def build_report(s: Session, mode: str, *, analyst_chain: Sequence[LLMClient] = (),
                 critic_candidates: dict[str, Sequence[LLMClient]] | None = None,
                 split: str | None = "test", progress: Callable[[str], None] | None = None) -> dict:
    """The whole evaluation as one dict. LLM parts run only when chains are given."""
    say = progress or (lambda _m: None)
    from app.labels import stats as label_stats

    rep: dict[str, Any] = {"generated_at": utcnow().isoformat(), "mode": mode,
                           "labels": label_stats(s)}
    say("analysts")
    cache: dict[str, Finding] = {}
    rep["news_analyst"] = analyst_eval(s, "news", split, analyst_chain, cache)
    rep["filings_analyst"] = analyst_eval(s, "filing", split, analyst_chain, cache)
    if critic_candidates:
        say("critic comparison")
        rep["critic_choice"] = critic_comparison(s, analyst_chain, critic_candidates, cache=cache)
    say("event study")
    rep["event_study"] = event_study(s, mode)
    rep["operations"] = ops(s, mode)
    rep["forecasting"] = forecasting(s, mode)
    return rep


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.1f}%"


def _num(x: float | None, d: int = 3) -> str:
    return "–" if x is None else f"{x:.{d}f}"


def render_markdown(rep: dict[str, Any]) -> str:
    """docs/EVALUATION.md from a report dict."""
    ist = datetime.fromisoformat(rep["generated_at"]).astimezone(IST)
    lab = rep["labels"]
    out = [f"# MarketPulse evaluation ({ist:%d %b %Y, %H:%M} IST)", "",
           "Every number below is computed in code from stored data (DESIGN §11). "
           "Labels are the owner's, made blind to the model on the Label page.", "",
           f"Labels: {lab['total']} in total ({lab['by_type']['news']['dev'] + lab['by_type']['news']['test']} "
           f"headlines, {lab['by_type']['filing']['dev'] + lab['by_type']['filing']['test']} filings); "
           f"dev set {lab['dev_size'] - lab['dev_needed']}/{lab['dev_size']}.", ""]
    for key, title in (("news_analyst", "News analyst"), ("filings_analyst", "Filings analyst")):
        a = rep[key]
        out += [f"## {title} ({a['split']} split, {a['n']} items)", ""]
        if not a["n"]:
            out += ["Pending: no labels in this split yet.", ""]
            continue
        cols = ["rules"] + (["llm"] if "llm" in a else [])
        out += ["| Metric | " + " | ".join(c.upper() if c == "llm" else "Rules" for c in cols) + " |",
                "| --- | " + " | ".join("---:" for _ in cols) + " |"]
        metrics = [("Direction accuracy", "direction_accuracy", _pct),
                   ("Impact macro-F1", "impact_macro_f1", _num),
                   ("Impact accuracy", "impact_accuracy", _pct)]
        if key == "filings_analyst":
            metrics.append(("Event-type accuracy", "event_type_accuracy", _pct))
        metrics.append(("Tokens", "tokens", lambda x: f"{x:,}"))
        for label, k, fmt in metrics:
            out.append(f"| {label} | " + " | ".join(fmt(a[c].get(k)) for c in cols) + " |")
        if "llm" in a:
            out += ["", f"LLM models used: {a['llm']['models'] or 'none'}; methods: {a['llm']['methods']}."]
        out += ["", "Impact confusion (rows = label, columns = " + cols[-1] + "):", "",
                "| label \\ pred | " + " | ".join(IMPACTS) + " |", "| --- |" + " ---: |" * len(IMPACTS)]
        cm = a[cols[-1]]["impact_confusion"]
        out += [f"| {t} | " + " | ".join(str(cm[t][p]) for p in IMPACTS) + " |" for t in IMPACTS]
        out.append("")
    if "critic_choice" in rep:
        c = rep["critic_choice"]
        out += [f"## Critic model choice (dev set, {c['n']} items)", "",
                "| Model | Severity macro-F1 | Severity accuracy | Tokens | Failed calls |",
                "| --- | ---: | ---: | ---: | ---: |"]
        out += [f"| {m} | {_num(v['severity_macro_f1'])} | {_pct(v['severity_accuracy'])} | "
                f"{v['tokens']:,} | {v['failed_calls']} |" for m, v in c["models"].items()]
        if c.get("inconclusive"):
            out += ["", f"Decision: **inconclusive** ({c['inconclusive']}); re-run the evaluation.", ""]
        else:
            out += ["", f"Decision: **{c['winner'] or 'pending (no dev labels)'}** (highest macro-F1, "
                    "ties go to fewer tokens).", ""]
    e = rep["event_study"]
    out += ["## Alerts: event study", ""]
    if e["status"] != "ok":
        out += [f"Pending: {e['trading_days']} of {e['needed']} trading days of post-close runs so far.", ""]
    if e.get("alerts"):
        out += ["| Alerts | n | Followed by an unusual move (\\|z\\| ≥ 2, 2 sessions) |", "| --- | ---: | ---: |"]
        out += [f"| {k} | {v['n']} | {_pct(v['hit_rate'])} |" for k, v in sorted(e["alerts"].items())]
        b = e["big_moves"]
        out += ["", f"Big moves (\\|z\\| ≥ 3) on analysed sessions: {b['n']}; without an alert: "
                f"{b['missed']} (miss rate {_pct(b['miss_rate'])}).", ""]
    o = rep["operations"]
    out += [f"## Operations (last {o['window_days']} days)", "",
            f"- Runs: {o['runs']} ({', '.join(f'{v} {k}' for k, v in sorted(o['by_status'].items()))})",
            f"- Success rate: {_pct(o['success_rate'])} of all runs; "
            f"{_pct(o.get('success_rate_started'))} of runs GitHub started inside their window "
            "(`missed_late` = the scheduler started it too late); median run time: "
            f"{o['median_run_seconds'] if o['median_run_seconds'] is not None else '–'} s",
            f"- Tokens per run: {o['tokens_per_run'] or '–'}; LLM calls per run: {o['llm_calls_per_run'] or '–'}",
            f"- Approvals expired: {o['approvals_expired']}", ""]
    f = rep["forecasting"]
    out += [f"## Volatility forecasts (window ending {f['window_end'] or '–'}, {f.get('tickers', 0)} tickers)", ""]
    if f["models"]:
        out += ["| Model | Mean QLIKE | Mean VaR95 breach | Kupiec rejections | Best on | Champion on |",
                "| --- | ---: | ---: | ---: | ---: | ---: |"]
        out += [f"| {m} | {_num(v['mean_qlike'])} | {_pct(v['mean_var95_breach'])} | {v['kupiec_rejections']} | "
                f"{v['best_on']} | {v['champion_on']} |" for m, v in f["models"].items()]
        out.append("")
    out += ["---", NOT_ADVICE_FOOTER, ""]
    return "\n".join(out)
