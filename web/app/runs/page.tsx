"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { SeverityBadge, StatusBadge } from "@/components/Severity";
import { Status, Notice } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { durationSec, istDateTime, num, runLabel, sessionDate } from "@/lib/format";
import type { RunSummary, Severity } from "@/lib/types";

type Filter = "all" | "alerts" | "problems";
const PROBLEM = new Set(["failed", "error", "missed_late", "expired"]);

export default function Runs() {
  const router = useRouter();
  const res = useApi<RunSummary[]>("/runs?limit=50");
  const [type, setType] = useState<"all" | "pre_market" | "post_close">("all");
  const [show, setShow] = useState<Filter>("all");
  const keep = (r: RunSummary) =>
    (type === "all" || r.run_type === type) &&
    (show === "all" || (show === "alerts" ? !!(r.severity_counts?.high || r.severity_counts?.medium) : PROBLEM.has(r.status)));

  return (
    <div className="space-y-5">
      <div>
        <h1>Runs</h1>
        <p className="mt-1 text-sm text-ink-2">Every pipeline run, newest first. Two a day on trading days: 07:37 and 16:47 IST.</p>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter runs">
        {([["all", "All runs"], ["post_close", "Post-close"], ["pre_market", "Pre-market"]] as const).map(([k, l]) => (
          <button key={k} className={`chip ${type === k ? "chip-on" : ""}`} aria-pressed={type === k} onClick={() => setType(k)}>{l}</button>
        ))}
        <span className="mx-1 w-px self-stretch bg-rule" aria-hidden="true" />
        {([["all", "Any result"], ["alerts", "With alerts"], ["problems", "Problems"]] as const).map(([k, l]) => (
          <button key={k} className={`chip ${show === k ? "chip-on" : ""}`} aria-pressed={show === k} onClick={() => setShow(k)}>{l}</button>
        ))}
      </div>
      <Status res={res}>
        {(all) => {
          const rs = all.filter(keep);
          if (!all.length) return <Notice>No runs yet. The first scheduled run appears here.</Notice>;
          if (!rs.length) return <Notice>No runs match these filters.</Notice>;
          return (
            <div className="card overflow-x-auto p-0 sm:p-0">
              <table className="table min-w-[680px]">
                <thead><tr><th className="pl-5">Session</th><th>Run</th><th>Result</th><th>Alerts</th><th>Started</th><th>Took</th><th className="pr-5 text-right">Model calls</th></tr></thead>
                <tbody>
                  {rs.map((r) => (
                    <tr key={r.run_id} className="cursor-pointer" onClick={() => router.push(`/runs/${r.run_id}`)}>
                      <td className="whitespace-nowrap pl-5"><Link href={`/runs/${r.run_id}`} onClick={(e) => e.stopPropagation()}>{sessionDate(r.session_date)}</Link></td>
                      <td>{runLabel(r.run_type)}{r.trigger !== "schedule" && <span className="text-xs text-faint"> ({r.trigger})</span>}</td>
                      <td><StatusBadge s={r.status} /></td>
                      <td className="whitespace-nowrap">
                        <span className="flex gap-1.5">
                          {(["high", "medium"] as Severity[]).filter((s) => r.severity_counts?.[s]).map((s) => (
                            <span key={s} className="inline-flex items-center gap-1"><SeverityBadge s={s} /><span className="text-xs text-mute">×{r.severity_counts![s]}</span></span>
                          ))}
                          {!r.severity_counts?.high && !r.severity_counts?.medium && <span className="text-xs text-faint">none</span>}
                        </span>
                      </td>
                      <td className="whitespace-nowrap text-mute">{istDateTime(r.started_at)}</td>
                      <td className="text-mute">{durationSec(r.started_at, r.finished_at)}</td>
                      <td className="pr-5 text-right text-mute">{num(r.llm_calls)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }}
      </Status>
    </div>
  );
}
