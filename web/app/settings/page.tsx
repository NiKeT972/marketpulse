"use client";
import { useState } from "react";
import { Status, Notice } from "@/components/Status";
import { api, ApiError, DEMO } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import type { WatchItem } from "@/lib/types";

export default function Settings() {
  const { me } = useMe();
  const res = useApi<WatchItem[]>("/watchlist");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const owner = me?.role === "owner" && !DEMO;
  const toggle = async (w: WatchItem) => {
    setBusy(w.symbol); setMsg(null);
    try {
      await api.put("/watchlist", [{ symbol: w.symbol, active: !w.active }]);
      res.reload();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Not saved");
    } finally { setBusy(null); }
  };
  return (
    <div className="space-y-4">
      <h1>Settings</h1>
      {me && <Notice>Signed in as {me.email} ({me.role}).{!owner && " Only the owner can change the watchlist."}</Notice>}
      <section className="card overflow-x-auto">
        <h2>Watchlist</h2>
        <p className="muted">A paused stock is skipped by the next runs. Aliases are the names news must mention to count as about the company.</p>
        {msg && <p className="mt-2 text-sm text-sev-high">{msg}</p>}
        <Status res={res}>
          {(items) => (
            <table className="table mt-2 min-w-[560px]">
              <thead><tr><th>Symbol</th><th>Name</th><th>Aliases</th><th>Monitored</th></tr></thead>
              <tbody>
                {items.map((w) => (
                  <tr key={w.symbol}>
                    <td className="font-medium">{w.symbol}{w.kind === "index" && <span className="muted"> · index</span>}</td>
                    <td>{w.name}</td>
                    <td className="text-xs text-slate-600">{w.aliases.join(", ") || "—"}</td>
                    <td>
                      {owner && w.kind !== "index" ? (
                        <button className={w.active ? "btn-primary py-1" : "btn-ghost py-1"} disabled={busy === w.symbol} onClick={() => toggle(w)}
                          aria-pressed={w.active}>{w.active ? "On" : "Paused"}</button>
                      ) : <span className="text-sm">{w.active ? "On" : "Paused"}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Status>
      </section>
    </div>
  );
}
