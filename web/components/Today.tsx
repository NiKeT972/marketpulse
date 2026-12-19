"use client";
import Link from "next/link";
import Brief from "@/components/Brief";
import Approvals from "@/components/Approvals";
import VerdictRow from "@/components/VerdictRow";
import { StatusBadge } from "@/components/Severity";
import { Status, Notice } from "@/components/Status";
import { useApi, useMe } from "@/lib/hooks";
import { hoursSince, istDateTime, runLabel, sessionDate } from "@/lib/format";
import type { Health, RunDetail, RunSummary, Severity } from "@/lib/types";

const RANK: Record<string, number> = { high: 0, medium: 1, error: 2, low: 3, none: 4 };
const CLOSES: Record<string, string> = { pre_market: "09:10 IST", post_close: "20:00 IST" };

function Heartbeat({ h }: { h: Health }) {
  return (
    <div className="flex flex-wrap gap-2 text-xs">
      {(["pre_market", "post_close"] as const).map((t) => {
        const at = h.last_success[t];
        const age = hoursSince(at);
        // Each run type fires once per trading day; more than ~3 days without one means something is wrong.
        const stale = age === null || (h.mode === "live" && age > 80);
        return (
          <span key={t} title="Last successful run of this type"
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
              stale ? "border-sev-high/30 bg-sev-high-wash text-sev-high" : "border-rule bg-surface text-ink-2"}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${stale ? "bg-sev-high" : "bg-ok"}`} aria-hidden="true" />
            {runLabel(t)} {at ? istDateTime(at) : "never ran"}
          </span>
        );
      })}
    </div>
  );
}

function countLine(v: { severity: Severity }[]): string {
  const n = (s: Severity) => v.filter((x) => x.severity === s).length;
  const parts = [["high", n("high")], ["medium", n("medium")], ["low", n("low")], ["quiet", n("none")]] as const;
  return parts.filter(([, c]) => c).map(([l, c]) => `${c} ${l}`).join(", ");
}

function Board({ d }: { d: RunDetail }) {
  const rows = [...d.verdicts].sort((a, b) => (RANK[a.severity] ?? 9) - (RANK[b.severity] ?? 9) || a.ticker.localeCompare(b.ticker));
  return (
    <section className="card-raised p-0 sm:p-0">
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-1 px-5 pt-6 sm:px-7 sm:pt-7">
        <div>
          <h2>What moved</h2>
          <p className="muted">{countLine(d.verdicts) || "No stocks analysed"}. Open a stock to see why.</p>
        </div>
        <p className="flex items-center gap-2 text-xs text-mute">
          <span className="inline-block h-2.5 w-6 rounded-sm bg-band" aria-hidden="true" /> expected range
          <span className="ml-2 inline-block h-2.5 w-2.5 rounded-full bg-ink-2" aria-hidden="true" /> today&apos;s close
        </p>
      </div>
      <div className="mt-3 px-2 pb-3 sm:px-3">
        {rows.length
          ? rows.map((v) => <VerdictRow key={v.ticker} v={v} findings={d.findings} evidence={d.evidence} />)
          : <p className="muted px-2 py-4">This run produced no verdicts{d.error ? `: ${d.error}` : "."}</p>}
      </div>
    </section>
  );
}

export default function Today() {
  const { me } = useMe();
  const runs = useApi<RunSummary[]>("/runs?limit=20");
  const health = useApi<Health>("/health");
  const list = runs.data ?? [];
  const latest = list.find((r) => ["done", "paused"].includes(r.status)) ?? list[0];
  const paused = list.find((r) => r.status === "paused");
  const briefRun = list.find((r) => r.status === "done");
  const latestDetail = useApi<RunDetail>(latest ? `/runs/${latest.run_id}` : null);
  const pausedDetail = useApi<RunDetail>(paused && paused.run_id !== latest?.run_id ? `/runs/${paused.run_id}` : null);
  const pausedData = paused && paused.run_id === latest?.run_id ? latestDetail.data : pausedDetail.data;
  const briefDetail = useApi<RunDetail>(briefRun ? `/runs/${briefRun.run_id}` : null);

  return (
    <div className="space-y-8 sm:space-y-10">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Today</h1>
          {latest && (
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
              <span>{runLabel(latest.run_type)} run for {sessionDate(latest.session_date)}</span>
              <span className="rounded-full bg-surface px-2 py-0.5 shadow-[inset_0_0_0_1px_var(--color-rule)]"><StatusBadge s={latest.status} /></span>
              <Link href={`/runs/${latest.run_id}`}>Run details</Link>
            </p>
          )}
        </div>
        {health.data && <Heartbeat h={health.data} />}
      </div>

      {paused && pausedData && (
        <Approvals runId={paused.run_id} isOwner={me?.role === "owner"} closesAt={CLOSES[paused.run_type]}
          pending={pausedData.verdicts.filter((v) => v.approval === "pending")}
          onDone={() => { runs.reload(); latestDetail.reload(); pausedDetail.reload(); }} />
      )}

      <Status res={runs}>
        {(rs) => rs.length === 0
          ? <Notice>No runs yet. The first scheduled run (07:37 or 16:47 IST on a trading day) fills this page.</Notice>
          : <Status res={latestDetail}>{(d) => <Board d={d} />}</Status>}
      </Status>

      <div className="grid items-start gap-8 lg:grid-cols-[1fr_22rem]">
        {briefRun ? (
          <details className="card group" open={false}>
            <summary className="flex items-center justify-between gap-3">
              <span>
                <h2 className="inline">Latest brief</h2>
                <span className="ml-2 text-sm text-mute">{runLabel(briefRun.run_type)}, {sessionDate(briefRun.session_date)}</span>
              </span>
              <span className="text-sm text-pine group-open:hidden">Show</span>
              <span className="hidden text-sm text-pine group-open:inline">Hide</span>
            </summary>
            <div className="mt-4 border-t border-rule-soft pt-4">
              <Status res={briefDetail}>
                {(d) => d.brief_md ? <Brief md={d.brief_md} /> : <p className="muted">This run has no brief.</p>}
              </Status>
            </div>
          </details>
        ) : <div />}
        <aside className="px-1 text-sm text-ink-2">
          <h2>How this works</h2>
          <p className="mt-1">
            Twice each trading day MarketPulse reads prices, news and NSE filings, forecasts each stock&apos;s
            normal daily range and flags what falls outside it. High alerts wait for a person to approve
            them before anyone is emailed.
          </p>
        </aside>
      </div>
    </div>
  );
}
