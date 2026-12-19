"use client";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { num, pct, sessionDate } from "@/lib/format";
import type { AnalystEval, EvalReport, Metrics } from "@/lib/types";

function AnalystTable({ title, a }: { title: string; a: AnalystEval }) {
  const cols = (["rules", "llm"] as const).filter((c) => a[c]);
  const rows: Array<[string, (x: NonNullable<AnalystEval["rules"]>) => string]> = [
    ["Direction accuracy", (x) => pct(x.direction_accuracy)],
    ["Impact macro-F1", (x) => num(x.impact_macro_f1, 3)],
    ["Impact accuracy", (x) => pct(x.impact_accuracy)],
  ];
  if (title.startsWith("Filings")) rows.push(["Event-type accuracy", (x) => pct(x.event_type_accuracy ?? null)]);
  return (
    <div className="overflow-x-auto">
      <h3 className="text-sm font-semibold text-navy-900">{title} <span className="muted">({a.n} labelled, {a.split} set)</span></h3>
      {a.n === 0 ? <p className="muted">No labels yet.</p> : (
        <table className="table mt-1 min-w-[360px]">
          <thead><tr><th>Metric</th>{cols.map((c) => <th key={c} className="text-right">{c === "llm" ? "LLM" : "Rules"}</th>)}</tr></thead>
          <tbody>{rows.map(([label, f]) => (
            <tr key={label}><td>{label}</td>{cols.map((c) => <td key={c} className="text-right">{f(a[c]!)}</td>)}</tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

function Evaluation({ e }: { e: EvalReport | null }) {
  if (!e) return (
    <section className="card">
      <h2>Analyst accuracy</h2>
      <p className="muted">Measured against the owner&apos;s labels from the Label page once the evaluation has run.</p>
    </section>
  );
  const es = e.event_study;
  return (
    <section className="card space-y-4">
      <div>
        <h2>Evaluation</h2>
        <p className="muted">Against {e.labels.total} human labels, as of {sessionDate(e.created_at.slice(0, 10))}. Every number is computed in code.</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <AnalystTable title="News analyst" a={e.news_analyst} />
        <AnalystTable title="Filings analyst" a={e.filings_analyst} />
      </div>
      {e.critic_choice && (
        <div>
          <h3 className="text-sm font-semibold text-navy-900">Critic model (dev set, {e.critic_choice.n} items)</h3>
          <p className="text-sm">Chosen: <b>{e.critic_choice.inconclusive ? "inconclusive" : e.critic_choice.winner ?? "pending"}</b>{e.critic_choice.inconclusive ? ` (${e.critic_choice.inconclusive})` : ""}. {Object.entries(e.critic_choice.models).map(([m, v]) => `${m}: F1 ${num(v.severity_macro_f1, 3)}, ${num(v.tokens)} tokens`).join(" · ")}</p>
        </div>
      )}
      <div>
        <h3 className="text-sm font-semibold text-navy-900">Alerts: event study</h3>
        {es.status !== "ok" && <p className="muted">Needs {es.needed} trading days of runs; {es.trading_days} so far.</p>}
        {es.alerts && (
          <p className="text-sm">
            {Object.entries(es.alerts).map(([k, v]) => `${k}: ${pct(v.hit_rate)} of ${v.n} followed by an unusual move`).join(" · ")}
            {es.big_moves && ` · big moves without an alert: ${pct(es.big_moves.miss_rate)} of ${es.big_moves.n}`}
          </p>
        )}
      </div>
    </section>
  );
}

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
            <Evaluation e={m.evaluation} />
          </>
        )}
      </Status>
    </div>
  );
}
