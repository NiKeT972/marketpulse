"use client";
import Link from "next/link";
import { SeverityBadge, StatusBadge } from "@/components/Severity";
import { Status, Notice } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { durationSec, istDateTime, num, runLabel, sessionDate } from "@/lib/format";
import type { RunSummary, Severity } from "@/lib/types";

export default function Runs() {
  const res = useApi<RunSummary[]>("/runs?limit=50");
  return (
    <div className="space-y-4">
      <h1>Runs</h1>
      <Status res={res}>
        {(rs) => rs.length === 0 ? <Notice>No runs yet.</Notice> : (
          <div className="card overflow-x-auto p-0">
            <table className="table min-w-[640px]">
              <thead><tr><th>Session</th><th>Run</th><th>Status</th><th>Alerts</th><th>Started</th><th>Took</th><th className="text-right">LLM calls</th></tr></thead>
              <tbody>
                {rs.map((r) => (
                  <tr key={r.run_id}>
                    <td className="whitespace-nowrap"><Link href={`/runs/${r.run_id}`}>{sessionDate(r.session_date)}</Link></td>
                    <td>{runLabel(r.run_type)}{r.trigger !== "schedule" && <span className="muted"> · {r.trigger}</span>}</td>
                    <td><StatusBadge s={r.status} /></td>
                    <td className="space-x-1 whitespace-nowrap">
                      {(["high", "medium"] as Severity[]).filter((s) => r.severity_counts?.[s]).map((s) => (
                        <span key={s}><SeverityBadge s={s} /> {r.severity_counts![s]}</span>
                      ))}
                    </td>
                    <td className="whitespace-nowrap">{istDateTime(r.started_at)}</td>
                    <td>{durationSec(r.started_at, r.finished_at)}</td>
                    <td className="text-right">{num(r.llm_calls)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Status>
    </div>
  );
}
