"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import Approvals from "@/components/Approvals";
import Brief from "@/components/Brief";
import EvidenceLink from "@/components/Evidence";
import { SeverityBadge, StatusBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi, useMe } from "@/lib/hooks";
import { durationSec, istDateTime, num, pct, runLabel, sessionDate } from "@/lib/format";
import type { RunDetail } from "@/lib/types";

function Method({ method, model }: { method: string; model: string | null }) {
  return <span className="text-xs text-slate-500">{method}{model ? ` · ${model}` : ""}</span>;
}

function Detail({ d, isOwner, reload }: { d: RunDetail; isOwner: boolean; reload: () => void }) {
  const perModel = Object.entries(d.token_usage?.per_model ?? {});
  const fallbacks = d.token_usage?.fallbacks ?? [];
  const pending = d.verdicts.filter((v) => v.approval === "pending");
  return (
    <div className="space-y-4">
      <div>
        <Link href="/runs" className="text-sm">← Runs</Link>
        <h1 className="mt-1">{runLabel(d.run_type)} · {sessionDate(d.session_date)}</h1>
        <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-slate-600">
          <StatusBadge s={d.status} /><span>started {istDateTime(d.started_at)}</span>
          <span>took {durationSec(d.started_at, d.finished_at)}</span><span>{d.trigger}</span>
          <code className="text-xs">{d.run_id}</code>
        </div>
        {d.error && <p className="mt-2 text-sm text-sev-high">{d.error}</p>}
      </div>
      {d.status === "paused" && <Approvals runId={d.run_id} pending={pending} isOwner={isOwner} onDone={reload} />}

      <section className="card">
        <h2>Verdicts</h2>
        <div className="mt-2 divide-y divide-slate-100">
          {d.verdicts.map((v) => (
            <div key={v.ticker} className="py-3">
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge s={v.severity} />
                <Link href={`/stocks/${v.ticker}`} className="font-semibold">{v.ticker}</Link>
                <span className="text-sm">{v.headline}</span>
              </div>
              <p className="mt-1 text-sm text-slate-600">{v.rationale}</p>
              <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-slate-500">
                <span>direction {v.direction}</span><span>confidence {pct(v.confidence, 0)}</span>
                {v.already_alerted && <span>already alerted</span>}
                {v.approval !== "n/a" && <span>approval {v.approval}{v.decided_by ? ` by ${v.decided_by}` : ""}</span>}
                <Method method={v.method} model={v.model} />
              </div>
              {v.evidence_ids.length > 0 && (
                <ul className="mt-1 space-y-0.5">
                  {v.evidence_ids.map((id) => <li key={id}><EvidenceLink id={id} ev={d.evidence[id]} /></li>)}
                </ul>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="card overflow-x-auto">
        <h2>Findings</h2>
        <p className="muted">What each analyst reported before the critic. Numbers come from code; language models only read text.</p>
        <table className="table mt-2 min-w-[640px]">
          <thead><tr><th>Ticker</th><th>Agent</th><th>Signal</th><th>Impact</th><th>Summary</th><th>How</th></tr></thead>
          <tbody>
            {d.findings.map((f, i) => (
              <tr key={i}>
                <td>{f.ticker}</td><td>{f.agent}</td><td>{f.signal}</td><td>{f.impact}</td>
                <td>{f.summary}</td><td><Method method={f.method} model={f.model} />{f.attempt > 1 && <span className="text-xs"> · attempt {f.attempt}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="card">
          <h2>Tokens</h2>
          <p className="muted">{num(d.llm_calls)} LLM calls · {num(d.tokens_in)} in · {num(d.tokens_out)} out</p>
          {perModel.length > 0 ? (
            <table className="table mt-2">
              <thead><tr><th>Model</th><th className="text-right">Calls</th><th className="text-right">Failed</th><th className="text-right">Tokens</th></tr></thead>
              <tbody>
                {perModel.map(([m, u]) => (
                  <tr key={m}><td className="break-all">{m}</td><td className="text-right">{u.calls}</td><td className="text-right">{u.failed}</td><td className="text-right">{num(u.tokens_in + u.tokens_out)}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <p className="muted mt-2">No language-model calls in this run (rules only).</p>}
          {fallbacks.length > 0 && <p className="mt-2 text-sm text-sev-medium">{fallbacks.length} fallback(s) used.</p>}
        </section>
        <section className="card">
          <h2>Brief</h2>
          {d.brief_md ? <Brief md={d.brief_md} /> : <p className="muted">Written once the run finishes{d.status === "paused" ? " (after approval)" : ""}.</p>}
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
