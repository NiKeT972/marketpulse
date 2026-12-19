"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import Approvals from "@/components/Approvals";
import Brief from "@/components/Brief";
import VerdictRow from "@/components/VerdictRow";
import { StatusBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi, useMe } from "@/lib/hooks";
import { agentName } from "@/lib/insight";
import { durationSec, istDateTime, num, runLabel, sessionDate } from "@/lib/format";
import type { RunDetail } from "@/lib/types";

const RANK: Record<string, number> = { high: 0, medium: 1, error: 2, low: 3, none: 4 };
const CLOSES: Record<string, string> = { pre_market: "09:10 IST", post_close: "20:00 IST" };

function Fact({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-mute">{k}</dt>
      <dd className="mt-0.5 text-sm tabular-nums">{v}</dd>
    </div>
  );
}

function Detail({ d, isOwner, reload }: { d: RunDetail; isOwner: boolean; reload: () => void }) {
  const perModel = Object.entries(d.token_usage?.per_model ?? {});
  const fallbacks = d.token_usage?.fallbacks ?? [];
  const pending = d.verdicts.filter((v) => v.approval === "pending");
  const rows = [...d.verdicts].sort((a, b) => (RANK[a.severity] ?? 9) - (RANK[b.severity] ?? 9) || a.ticker.localeCompare(b.ticker));
  return (
    <div className="space-y-8 sm:space-y-10">
      <div>
        <Link href="/runs" className="text-sm">All runs</Link>
        <h1 className="mt-1">{runLabel(d.run_type)}, {sessionDate(d.session_date)}</h1>
        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-5">
          <Fact k="Status" v={<StatusBadge s={d.status} />} />
          <Fact k="Started" v={istDateTime(d.started_at)} />
          <Fact k="Took" v={durationSec(d.started_at, d.finished_at)} />
          <Fact k="Language-model calls" v={`${num(d.llm_calls)} (${num(d.tokens_in + d.tokens_out)} tokens)`} />
          <Fact k="Started by" v={d.trigger === "schedule" ? "Schedule" : d.trigger} />
        </dl>
        {d.error && <p className="mt-3 rounded-lg bg-sev-high-wash px-3 py-2 text-sm text-sev-high">{d.error}</p>}
      </div>

      {d.status === "paused" && (
        <Approvals runId={d.run_id} pending={pending} isOwner={isOwner} onDone={reload} closesAt={CLOSES[d.run_type]} />
      )}

      <section className="card-raised p-0 sm:p-0">
        <div className="px-5 pt-6 sm:px-7 sm:pt-7">
          <h2>Verdicts</h2>
          <p className="muted">The critic&apos;s call on each stock. Open one for the reasons and the evidence.</p>
        </div>
        <div className="mt-3 px-2 pb-3 sm:px-3">
          {rows.map((v, i) => (
            <VerdictRow key={v.ticker} v={v} findings={d.findings} evidence={d.evidence} open={i === 0 && v.severity === "high"} />
          ))}
        </div>
      </section>

      <details className="card group">
        <summary className="flex items-center justify-between gap-3">
          <span>
            <h2 className="inline">Analyst findings</h2>
            <span className="ml-2 text-sm text-mute">{d.findings.length} findings, before the critic</span>
          </span>
          <span className="text-sm text-pine group-open:hidden">Show</span>
          <span className="hidden text-sm text-pine group-open:inline">Hide</span>
        </summary>
        <p className="muted mt-3">Numbers come from code; language models only read the text.</p>
        <div className="mt-2 overflow-x-auto">
          <table className="table min-w-[640px]">
            <thead><tr><th>Stock</th><th>Analyst</th><th>Signal</th><th>Impact</th><th>Summary</th><th>Made by</th></tr></thead>
            <tbody>
              {d.findings.map((f, i) => (
                <tr key={i}>
                  <td className="ticker">{f.ticker}</td><td>{agentName(f.agent)}</td><td>{f.signal}</td><td>{f.impact}</td>
                  <td>{f.summary}</td>
                  <td className="text-xs text-mute">{f.method === "llm" ? f.model : f.method}{f.attempt > 1 && `, attempt ${f.attempt}`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card">
          <h2>Brief</h2>
          <div className="mt-3">
            {d.brief_md ? <Brief md={d.brief_md} />
              : <p className="muted">Written when the run finishes{d.status === "paused" ? ", after the approval decisions" : ""}.</p>}
          </div>
        </section>
        <section className="card">
          <h2>Language-model usage</h2>
          {perModel.length > 0 ? (
            <table className="table mt-3">
              <thead><tr><th>Model</th><th className="text-right">Calls</th><th className="text-right">Failed</th><th className="text-right">Tokens</th></tr></thead>
              <tbody>
                {perModel.map(([m, u]) => (
                  <tr key={m}>
                    <td className="break-all">{m}</td><td className="text-right">{u.calls}</td>
                    <td className={`text-right ${u.failed ? "text-sev-medium" : ""}`}>{u.failed}</td>
                    <td className="text-right">{num(u.tokens_in + u.tokens_out)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="muted mt-2">No language-model calls. Every verdict in this run came from rules.</p>}
          {fallbacks.length > 0 && (
            <p className="mt-3 text-sm text-sev-medium">{fallbacks.length} call{fallbacks.length > 1 ? "s" : ""} fell back to another model or rules.</p>
          )}
          <p className="mt-3 text-xs text-faint">Run id {d.run_id}</p>
        </section>
      </div>
    </div>
  );
}

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useMe();
  const res = useApi<RunDetail>(`/runs/${encodeURIComponent(id)}`);
  return <Status res={res}>{(d) => <Detail d={d} isOwner={me?.role === "owner"} reload={res.reload} />}</Status>;
}
