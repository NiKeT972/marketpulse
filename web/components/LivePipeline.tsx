"use client";
import { useEffect, useState } from "react";
import { sessionDate } from "@/lib/format";
import type { PipelineStatus } from "@/lib/pipeline";

/** Proof that the real pipeline runs: last run and 30-day totals, with no stock names or verdicts. */
export default function LivePipeline() {
  const [s, setS] = useState<PipelineStatus | null>(null);
  useEffect(() => {
    fetch("/api/pipeline-status", { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null))
      .then((x) => setS(x ?? { live: false, lastRun: null, runs30d: null, successRate: null }))
      .catch(() => setS({ live: false, lastRun: null, runs30d: null, successRate: null }));
  }, []);
  const lr = s?.lastRun;
  const stats: [string, string][] = lr ? [
    ["Last run", `${lr.runType === "pre_market" ? "Pre-market" : "Post-close"}, ${lr.sessionDate ? sessionDate(lr.sessionDate) : "—"}`],
    ["Stocks analysed", String(lr.stocksAnalysed)],
    ["Flagged for review", String(lr.flagged)],
    ["Runs in 30 days", s?.runs30d != null ? String(s.runs30d) : "—"],
    ["Completed", s?.successRate != null ? `${Math.round(s.successRate * 100)}%` : "—"],
  ] : [];
  return (
    <section aria-labelledby="live-pipeline" className="card-raised">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="live-pipeline" className="font-cond text-2xl font-semibold tracking-tight">The real pipeline, running</h2>
        <span className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ${
          s?.live && lr ? "bg-pine-wash text-pine" : "bg-sunk text-ink-2"}`}>
          <span className={`h-2 w-2 rounded-full ${s?.live && lr ? "bg-ok animate-pulse" : "bg-mute"}`} aria-hidden="true" />
          {s === null ? "Checking…" : s.live && lr ? "Live" : "Status unavailable"}
        </span>
      </div>
      <p className="mt-2 max-w-3xl text-sm text-ink-2">
        MarketPulse runs on real NSE stocks twice every trading day. Its alerts stay private, so only totals are shown here.
      </p>
      {s === null ? (
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-5" aria-busy="true">
          {Array.from({ length: 5 }, (_, i) => <div key={i} className="h-16 animate-pulse rounded-xl bg-sunk" />)}
        </div>
      ) : lr ? (
        <dl className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
          {stats.map(([k, v]) => (
            <div key={k} className="rounded-xl border border-rule bg-surface px-4 py-3">
              <dt className="text-xs text-mute">{k}</dt>
              <dd className="mt-1 font-medium tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-4 text-sm text-mute">The pipeline&apos;s server is asleep right now (free tier). Totals appear here once it answers.</p>
      )}
    </section>
  );
}
