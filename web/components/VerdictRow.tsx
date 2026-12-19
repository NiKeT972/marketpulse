import Link from "next/link";
import EvidenceLink from "./Evidence";
import RangeGauge from "./RangeGauge";
import { SeverityBadge } from "./Severity";
import { agentName, dropTicker, parseRationale, shockFor } from "@/lib/insight";
import { pct } from "@/lib/format";
import type { Evidence, Finding, Verdict } from "@/lib/types";

const APPROVAL: Record<string, string> = {
  pending: "Waiting for approval", approved: "Approved", rejected: "Rejected", expired: "Approval expired",
};

/**
 * One stock in a run: severity, today's move on the range gauge, the headline, and on expanding,
 * why (one line per analyst) and the evidence behind it.
 */
export default function VerdictRow({ v, findings, evidence, open = false }: {
  v: Verdict; findings: Finding[]; evidence: Record<string, Evidence>; open?: boolean;
}) {
  const shock = shockFor(findings, v.ticker);
  const reasons = parseRationale(v.rationale);
  const quiet = v.severity === "none";
  return (
    <details open={open} className="group border-b border-rule-soft last:border-b-0">
      <summary className="grid grid-cols-[1fr_auto] items-center gap-x-6 gap-y-2 rounded-xl px-3 py-5 transition-colors
        hover:bg-ground/60 sm:grid-cols-[9rem_minmax(10rem,16rem)_1fr_auto] sm:px-4">
        <span className="flex items-center gap-2">
          <svg viewBox="0 0 12 12" className="h-3 w-3 shrink-0 text-faint transition-transform group-open:rotate-90" aria-hidden="true">
            <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className={`ticker text-lg ${quiet ? "text-mute" : "text-ink"}`}>{v.ticker}</span>
        </span>
        <span className="justify-self-end sm:order-last"><SeverityBadge s={v.severity} /></span>
        <RangeGauge shock={shock} className="col-span-2 sm:col-span-1" />
        <span className={`col-span-2 text-[0.95rem] sm:col-span-1 ${quiet ? "text-mute" : "text-ink"}`}>
          {dropTicker(v.headline, v.ticker)}
          {v.already_alerted && <span className="ml-2 text-xs text-faint">already alerted</span>}
        </span>
      </summary>

      <div className="mx-2 mb-5 grid gap-8 rounded-xl bg-ground/70 p-5 sm:mx-4 sm:ml-10 sm:grid-cols-2 sm:p-6" style={{ boxShadow: "inset 0 1px 3px rgb(22 32 28 / 0.08)" }}>
        <div>
          <h3 className="mb-3">Why</h3>
          <ul className="space-y-2.5 text-sm">
            {reasons.map((r, i) => (
              <li key={i} className="grid grid-cols-[4.5rem_1fr] gap-2">
                <span className="text-mute">{agentName(r.agent)}</span>
                <span>{r.text}{r.method && <span className="ml-1.5 text-xs text-faint">({r.method})</span>}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-mute">
            Confidence {pct(v.confidence, 0)}. Verdict by {v.method === "llm" ? v.model ?? "a language model" : "rules"}.
            {APPROVAL[v.approval] && <> {APPROVAL[v.approval]}{v.decided_by ? ` by ${v.decided_by}` : ""}.</>}
          </p>
        </div>
        <div>
          <h3 className="mb-3">Evidence</h3>
          {v.evidence_ids.length ? (
            <ul className="space-y-3">
              {v.evidence_ids.map((id) => <li key={id}><EvidenceLink id={id} ev={evidence[id]} /></li>)}
            </ul>
          ) : <p className="muted">No items cited.</p>}
          <Link href={`/stocks/${encodeURIComponent(v.ticker)}`} className="mt-3 inline-block text-sm">Open {v.ticker}</Link>
        </div>
      </div>
    </details>
  );
}
