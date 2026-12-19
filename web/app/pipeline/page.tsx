"use client";
import { StatusBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { durationSec, istDateTime, runLabel, sessionDate } from "@/lib/format";
import type { DqRow, Pipeline } from "@/lib/types";

function count(c: Record<string, unknown>, key: string, field: string): string {
  const v = (c[key] as Record<string, unknown> | undefined)?.[field];
  return typeof v === "number" ? String(v) : "—";
}

function DqGrid({ rows }: { rows: DqRow[] }) {
  if (!rows.length) return <p className="muted">No checks recorded yet.</p>;
  const checks = [...new Set(rows.map((r) => r.check_id))].sort((a, b) => Number(a.slice(3)) - Number(b.slice(3)));
  const tickers = [...new Set(rows.map((r) => r.ticker))].sort();
  const cell = new Map<string, DqRow[]>();
  for (const r of rows) {
    const k = `${r.ticker}|${r.check_id}`;
    cell.set(k, [...(cell.get(k) ?? []), r]);
  }
  return (
    <div className="overflow-x-auto">
      <table className="text-xs">
        <thead>
          <tr><th className="px-1 py-1 text-left font-medium text-mute">Check</th>{checks.map((c) => <th key={c} className="px-1 py-1 font-medium text-mute">{c.replace("DQ-", "")}</th>)}</tr>
        </thead>
        <tbody>
          {tickers.map((t) => (
            <tr key={t}>
              <td className="ticker pr-3 text-sm">{t === "*" ? "Market" : t}</td>
              {checks.map((c) => {
                const rs = cell.get(`${t}|${c}`);
                if (!rs) return <td key={c} className="p-0.5"><div className="h-5 w-5 rounded-sm bg-sunk" title="not run" /></td>;
                const failed = rs.filter((r) => !r.passed);
                const tone = !failed.length ? "bg-ok/70" : failed.some((r) => r.level === "error") ? "bg-sev-high" : "bg-sev-medium";
                const tip = failed.length ? `${c} ${t}: ${failed.map((f) => `${f.level} ${JSON.stringify(f.detail)}`).join("; ")}` : `${c} ${t}: passed`;
                return <td key={c} className="p-0.5"><div className={`h-5 w-5 rounded-sm ${tone}`} title={tip} /></td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-mute">
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-ok/70 align-middle" />Passed</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-sev-medium align-middle" />Warning</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-sev-high align-middle" />Error</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm bg-sunk align-middle" />Not run</span>
        <span>Hover a square for details. The 12 checks are listed in docs/DESIGN.md §4A.</span>
      </p>
    </div>
  );
}

export default function PipelinePage() {
  const res = useApi<Pipeline>("/pipeline?limit=10");
  return (
    <div className="space-y-8">
      <div>
        <h1>Pipeline</h1>
        <p className="mt-1 text-sm text-ink-2">How fresh the data is, and whether it passed the quality checks before any analyst saw it.</p>
      </div>
      <Status res={res}>
        {(p) => (
          <>
            <section className="card">
              <h2>Freshness</h2>
              <dl className="mt-2 grid grid-cols-[9.5rem_1fr] gap-x-4 gap-y-1 text-sm">
                <dt className="text-mute">Last ETL finished</dt><dd>{istDateTime(p.freshness.last_etl_finished_at)} {p.freshness.last_etl_status && <StatusBadge s={p.freshness.last_etl_status} />}</dd>
                <dt className="text-mute">Last news stored</dt><dd>{istDateTime(p.freshness.last_news_seen_at)}</dd>
                <dt className="text-mute">Last filing stored</dt><dd>{istDateTime(p.freshness.last_filing_seen_at)}</dd>
              </dl>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-mute">
                {Object.entries(p.freshness.last_price_day).sort().map(([t, d]) => <span key={t}><span className="font-medium">{t}</span> {sessionDate(d)}</span>)}
              </div>
            </section>
            <section className="card">
              <h2>Data-quality checks (latest ETL run)</h2>
              <div className="mt-2"><DqGrid rows={p.latest_dq} /></div>
            </section>
            <section className="card overflow-x-auto">
              <h2>ETL runs</h2>
              <table className="table mt-2 min-w-[680px]">
                <thead><tr><th>Session</th><th>Type</th><th>Status</th><th>Started</th><th>Took</th><th>Price rows new</th><th>News new</th><th>Filings new</th></tr></thead>
                <tbody>
                  {p.etl_runs.map((e) => (
                    <tr key={e.etl_run_id}>
                      <td>{sessionDate(e.session_date)}</td><td>{runLabel(e.run_type)}</td>
                      <td><StatusBadge s={e.status} />{e.error && <div className="text-xs text-sev-high">{e.error}</div>}</td>
                      <td className="whitespace-nowrap">{istDateTime(e.started_at)}</td><td>{durationSec(e.started_at, e.finished_at)}</td>
                      <td>{count(e.counts, "prices", "inserted")}</td><td>{count(e.counts, "news", "inserted")}</td><td>{count(e.counts, "filings", "inserted")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </>
        )}
      </Status>
    </div>
  );
}
