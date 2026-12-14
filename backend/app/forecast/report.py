"""The backtest table (model x ticker) for the CLI and docs/EVALUATION.md."""

from __future__ import annotations

from datetime import date

import numpy as np

from app.config import NOT_ADVICE_FOOTER
from app.forecast.models import DISPLAY, MODEL_NAMES


def _f(v: float | None, nd: int = 3) -> str:
    return "–" if v is None or not np.isfinite(v) else f"{v:.{nd}f}"


def markdown(results: dict[str, tuple[str, dict[str, dict]]], oos: int, seconds: float) -> str:
    """`results` maps ticker -> (champion, {model: scores})."""
    tickers = sorted(results)
    models = [m for m in MODEL_NAMES if any(m in results[t][1] for t in tickers)]
    out = [f"# Volatility forecast evaluation ({date.today().isoformat()})", "",
           f"Rolling one-step-ahead backtest over the last {oos} sessions per ticker "
           f"({len(tickers)} tickers, {seconds:.0f} s). Variances of daily log returns in % squared. "
           "Lower QLIKE is better; the best model per ticker is in **bold**; † marks the champion "
           "(lowest QLIKE over the trailing 60 sessions).", "",
           "## QLIKE against Parkinson variance (headline)", "",
           "| Ticker | " + " | ".join(DISPLAY[m] for m in models) + " |",
           "| --- | " + " | ".join("---:" for _ in models) + " |"]
    for t in tickers:
        champ, sc = results[t]
        vals = {m: sc[m]["qlike"] for m in models if m in sc and sc[m]["qlike"] is not None}
        best = min(vals, key=vals.get) if vals else None
        cells = []
        for m in models:
            c = _f(vals.get(m))
            c = f"**{c}**" if m == best else c
            cells.append(c + (" †" if m == champ else ""))
        out.append(f"| {t} | " + " | ".join(cells) + " |")

    out += ["", "## Summary across tickers", "",
            "| Model | Mean QLIKE (Parkinson) | Mean QLIKE (r²) | Mean RMSE vol | Mean VaR95 breach "
            "| Kupiec rejects (p<0.05) | Beats EWMA (DM p<0.05) | Best QLIKE | Champion |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for m in models:
        rows = [results[t][1][m] for t in tickers if m in results[t][1]]

        def mean(k: str, rows: list[dict] = rows) -> float | None:
            v = [r[k] for r in rows if r.get(k) is not None]
            return float(np.mean(v)) if v else None

        rejects = sum(1 for r in rows if r["kupiec_p"] is not None and r["kupiec_p"] < 0.05)
        beats = sum(1 for r in rows if r["dm_p"] is not None and r["dm_p"] < 0.05
                    and r["dm_stat_vs_ewma"] < 0)
        best = sum(1 for t in tickers
                   if min((results[t][1][x]["qlike"], x) for x in results[t][1]
                          if results[t][1][x]["qlike"] is not None)[1] == m)
        champs = sum(1 for t in tickers if results[t][0] == m)
        br = mean("var95_breach_rate")
        out.append(f"| {DISPLAY[m]} | {_f(mean('qlike'))} | {_f(mean('qlike_sq'))} | "
                   f"{_f(mean('rmse_vol'))} | {_f(br * 100 if br is not None else None, 1)}% | "
                   f"{rejects}/{len(rows)} | {'–' if m == 'ewma' else f'{beats}/{len(rows)}'} | "
                   f"{best} | {champs} |")
    out += ["", "VaR95 breaches should be near 5%; Kupiec's test rejects a model whose breach rate is "
            "inconsistent with 5%. Diebold–Mariano compares daily QLIKE losses with EWMA on the same "
            "days.", "", "---", NOT_ADVICE_FOOTER, ""]
    return "\n".join(out)
