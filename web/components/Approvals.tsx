"use client";
import { useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import type { Verdict } from "@/lib/types";
import { SeverityBadge } from "./Severity";

/**
 * Approve or reject the high alerts a paused run is waiting on. Only the owner sees the buttons;
 * the API checks the role again and records who decided.
 */
export default function Approvals({ runId, pending, isOwner, onDone }: {
  runId: string; pending: Verdict[]; isOwner: boolean; onDone: () => void;
}) {
  const [choice, setChoice] = useState<Record<string, "approve" | "reject">>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (!pending.length) return null;
  const all = pending.every((v) => choice[v.ticker]);
  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.post<{ status: string }>(`/runs/${runId}/decision`, { decisions: choice });
      setMsg(`Sent. The run is now ${r.status}.`);
      onDone();
    } catch (e) {
      setMsg(e instanceof ApiError ? `Not sent: ${e.message}` : "Not sent.");
    } finally { setBusy(false); }
  };
  return (
    <section className="card border-navy-700/30">
      <h2>Waiting for approval</h2>
      <p className="muted mb-3">High alerts are emailed only after the owner approves them. Unanswered alerts expire at the end of the window.</p>
      <div className="space-y-3">
        {pending.map((v) => (
          <div key={v.ticker} className="rounded-md border border-slate-200 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <SeverityBadge s={v.severity} />
              <Link href={`/stocks/${v.ticker}`} className="font-semibold">{v.ticker}</Link>
              <span className="text-sm">{v.headline}</span>
            </div>
            <p className="mt-1 text-sm text-slate-600">{v.rationale}</p>
            {isOwner && (
              <div className="mt-2 flex gap-2">
                {(["approve", "reject"] as const).map((c) => (
                  <button key={c} disabled={busy}
                    className={choice[v.ticker] === c ? "btn-primary min-w-24" : "btn-ghost min-w-24"}
                    onClick={() => setChoice((s) => ({ ...s, [v.ticker]: c }))}>
                    {c === "approve" ? "Approve" : "Reject"}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
      {isOwner ? (
        <div className="mt-3 flex items-center gap-3">
          <button className="btn-primary" disabled={!all || busy} onClick={submit}>{busy ? "Sending…" : "Submit decisions"}</button>
          {msg && <span className="text-sm">{msg}</span>}
        </div>
      ) : <p className="muted mt-3">Only the owner can decide.</p>}
    </section>
  );
}
