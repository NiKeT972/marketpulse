"use client";
import Link from "next/link";
import Brief from "@/components/Brief";
import Approvals from "@/components/Approvals";
import { SeverityBadge, StatusBadge } from "@/components/Severity";
import { Status, Notice } from "@/components/Status";
import { useApi, useMe } from "@/lib/hooks";
import { hoursSince, istDateTime, runLabel, sessionDate } from "@/lib/format";
import type { Health, RunDetail, RunSummary, Severity } from "@/lib/types";

const ORDER: Severity[] = ["high", "medium", "low", "none", "error"];

function Heartbeat({ h }: { h: Health }) {
  return (
    <section className="card">
      <h2>Heartbeat</h2>
      <ul className="mt-2 space-y-1 text-sm">
        {(["pre_market", "post_close"] as const).map((t) => {
          const at = h.last_success[t];
          const age = hoursSince(at);
          // Each run type fires once per trading day; more than ~3 days without one means something is wrong.
          const stale = age === null || (h.mode === "live" && age > 80);
          return (
            <li key={t} className="flex items-center justify-between gap-2">
              <span>{runLabel(t)}</span>
              <span className={stale ? "font-medium text-sev-high" : "text-slate-600"}>{at ? istDateTime(at) : "never"}</span>
            </li>
          );
        })}
      </ul>
      <p className="muted mt-2">Last successful run of each type. API {h.status} · v{h.version} · {h.mode}</p>
    </section>
  );
}

function Counts({ r }: { r: RunSummary }) {
  return (
    <div className="flex flex-wrap gap-3">
      {ORDER.filter((s) => r.severity_counts?.[s]).map((s) => (
        <span key={s} className="flex items-center gap-1.5 text-sm"><SeverityBadge s={s} /> {r.severity_counts![s]}</span>
      ))}
    </div>
  );
}

export default function Today() {
  const { me } = useMe();
  const runs = useApi<RunSummary[]>("/runs?limit=20");
  const health = useApi<Health>("/health");
  const list = runs.data ?? [];
  const paused = list.find((r) => r.status === "paused");
  const briefRun = list.find((r) => r.status === "done");
  const pausedDetail = useApi<RunDetail>(paused ? `/runs/${paused.run_id}` : null);
  const briefDetail = useApi<RunDetail>(briefRun ? `/runs/${briefRun.run_id}` : null);
  const latest = list[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <h1>Today</h1>
        {latest && <span className="muted">Latest session {sessionDate(latest.session_date)}</span>}
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <div className="space-y-4 md:col-span-2">
          {paused && pausedDetail.data && (
            <Approvals runId={paused.run_id} isOwner={me?.role === "owner"}
              pending={pausedDetail.data.verdicts.filter((v) => v.approval === "pending")}
              onDone={() => { runs.reload(); pausedDetail.reload(); }} />
          )}
          <Status res={runs}>
            {(rs) => rs.length === 0 ? <Notice>No runs yet. The first scheduled run fills this page.</Notice> : (
              <section className="card space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2>Latest run</h2>
                  <Link href={`/runs/${rs[0].run_id}`} className="text-sm">{runLabel(rs[0].run_type)} · {sessionDate(rs[0].session_date)}</Link>
                </div>
                <div className="flex flex-wrap items-center gap-3"><StatusBadge s={rs[0].status} /><Counts r={rs[0]} /></div>
                {rs[0].error && <p className="text-sm text-sev-high">{rs[0].error}</p>}
              </section>
            )}
          </Status>
          {briefRun && (
            <section className="card">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2>Brief</h2>
                <span className="muted">{runLabel(briefRun.run_type)} · finished {istDateTime(briefRun.finished_at)}</span>
              </div>
              <Status res={briefDetail}>
                {(d) => d.brief_md ? <Brief md={d.brief_md} /> : <p className="muted">This run has no brief.</p>}
              </Status>
            </section>
          )}
        </div>
        <div className="space-y-4">
          <Status res={health}>{(h) => <Heartbeat h={h} />}</Status>
          <section className="card text-sm">
            <h2>What this is</h2>
            <p className="mt-1 text-slate-600">
              Twice each trading day, MarketPulse reads prices, news and exchange filings for its watchlist,
              forecasts each stock&apos;s normal range of movement and flags what looks unusual. High alerts wait
              for a person to approve them before anyone is emailed.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
