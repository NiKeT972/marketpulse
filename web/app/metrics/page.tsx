"use client";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { num, pct, sessionDate } from "@/lib/format";
import type { Metrics } from "@/lib/types";

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="card">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-navy-900">{value}</div>
      {note && <div className="muted">{note}</div>}
    </div>
  );
}

export default function MetricsPage() {
  const res = useApi<Metrics>("/metrics?days=30");
  return (
    <div className="space-y-4">
      <h1>Metrics</h1>
      <Status res={res}>
        {(m) => (
          <>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Tile label="Runs" value={num(m.runs.total)} note={`last ${m.window_days} days`} />
              <Tile label="Run success" value={pct(m.runs.success_rate)} note={Object.entries(m.runs.by_status).map(([k, v]) => `${v} ${k}`).join(" · ")} />
              <Tile label="Tokens per run" value={num(m.tokens_per_run)} />
              <Tile label="LLM calls per run" value={num(m.llm_calls_per_run, 1)} />
            </div>
            <section className="card overflow-x-auto">
              <h2>Volatility backtest</h2>
              <p className="muted">
                Rolling out-of-sample test of each model; lower QLIKE is better. The champion per stock draws the band on its chart.
                {m.backtest.window_end && ` Window ends ${sessionDate(m.backtest.window_end)}.`}
              </p>
              {m.backtest.rows.length === 0 ? <p className="muted mt-2">No backtest yet. It runs weekly once there is enough history.</p> : (
                <table className="table mt-2 min-w-[680px]">
                  <thead><tr><th>Ticker</th><th>Model</th><th className="text-right">QLIKE</th><th className="text-right">QLIKE 60d</th><th className="text-right">RMSE vol</th><th className="text-right">VaR95 breaches</th><th className="text-right">Kupiec p</th></tr></thead>
                  <tbody>
                    {m.backtest.rows.map((r) => (
                      <tr key={`${r.ticker}-${r.model}`} className={r.is_champion ? "bg-navy-50 font-medium" : ""}>
                        <td>{r.ticker}</td><td>{r.model}{r.is_champion && " ★"}</td>
                        <td className="text-right">{num(r.qlike, 3)}</td><td className="text-right">{num(r.qlike_60, 3)}</td>
                        <td className="text-right">{num(r.rmse_vol, 3)}</td><td className="text-right">{pct(r.var95_breach_rate)}</td>
                        <td className="text-right">{num(r.kupiec_p, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
            <section className="card">
              <h2>Analyst accuracy</h2>
              <p className="muted">Measured against human labels from the Label page, coming in the next phase.</p>
            </section>
          </>
        )}
      </Status>
    </div>
  );
}
