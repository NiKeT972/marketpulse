"use client";
import { useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { agentName, dropTicker, parseRationale } from "@/lib/insight";
import type { Verdict } from "@/lib/types";

/**
 * Approve or reject the high alerts a paused run is waiting on. Only the owner sees the buttons;
 * the API checks the role again and records who decided.
 */
export default function Approvals({ runId, pending, isOwner, onDone, closesAt }: {
  runId: string; pending: Verdict[]; isOwner: boolean; onDone: () => void; closesAt?: string;
}) {
  const [choice, setChoice] = useState<Record<string, "approve" | "reject">>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!pending.length) return null;
  const decided = pending.filter((v) => choice[v.ticker]).length;
  const all = decided === pending.length;
  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.post<{ status: string }>(`/runs/${runId}/decision`, { decisions: choice });
      const n = Object.values(choice).filter((c) => c === "approve").length;
      setMsg({ ok: true, text: n ? `Decisions sent. ${n} alert${n > 1 ? "s" : ""} will be emailed. Run ${r.status}.` : `Decisions sent. Run ${r.status}.` });
      onDone();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? `Not sent: ${e.message}. Try again.` : "Not sent. Check your connection and try again." });
    } finally { setBusy(false); }
  };
  return (
    <section className="overflow-hidden rounded-2xl border border-sev-high/20 bg-surface" style={{ boxShadow: "var(--shadow-3)" }}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-sev-high/15 px-5 py-4 sm:px-7" style={{ background: "linear-gradient(180deg, #fdf3f2, var(--color-sev-high-wash))" }}>
        <h2 className="text-sev-high">
          {pending.length === 1 ? "1 high alert needs your decision" : `${pending.length} high alerts need your decision`}
        </h2>
        <span className="text-xs text-ink-2">
          Approved alerts are emailed. Undecided ones expire{closesAt ? ` at ${closesAt}` : " at the end of the window"}.
        </span>
      </div>
      <ul className="divide-y divide-rule-soft">
        {pending.map((v) => {
          const c = choice[v.ticker];
          return (
            <li key={v.ticker} className="px-5 py-6 sm:px-7">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <Link href={`/stocks/${encodeURIComponent(v.ticker)}`} className="ticker text-2xl text-ink">{v.ticker}</Link>
                <span className="text-base">{dropTicker(v.headline, v.ticker)}</span>
              </div>
              <ul className="mt-3 space-y-1.5 text-sm text-ink-2">
                {parseRationale(v.rationale).map((r, i) => (
                  <li key={i}><span className="text-mute">{agentName(r.agent)}: </span>{r.text}</li>
                ))}
              </ul>
              {isOwner && (
                <div className="mt-5 grid grid-cols-2 gap-3 sm:flex">
                  <button disabled={busy} aria-pressed={c === "approve"}
                    className={c === "approve" ? "btn-primary sm:min-w-32" : "btn-ghost sm:min-w-32"}
                    onClick={() => setChoice((s) => ({ ...s, [v.ticker]: "approve" }))}>
                    {c === "approve" ? "✓ Approve" : "Approve"}
                  </button>
                  <button disabled={busy} aria-pressed={c === "reject"}
                    className={c === "reject" ? "btn-dark sm:min-w-32" : "btn-ghost sm:min-w-32"}
                    onClick={() => setChoice((s) => ({ ...s, [v.ticker]: "reject" }))}>
                    {c === "reject" ? "✓ Reject" : "Reject"}
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-3 border-t border-rule-soft bg-ground/60 px-5 py-4 sm:px-7">
        {isOwner ? (
          <>
            <button className="btn-primary w-full sm:w-auto" disabled={!all || busy} onClick={submit}>
              {busy ? "Sending…" : all ? "Send decisions" : `Decide all ${pending.length} to send (${decided} done)`}
            </button>
            {msg && <span role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-sev-high"}`}>{msg.text}</span>}
          </>
        ) : <p className="muted">Only the owner can approve or reject.</p>}
      </div>
    </section>
  );
}
