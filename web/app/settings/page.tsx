"use client";
import { useMemo, useState } from "react";
import { Status, Notice } from "@/components/Status";
import { api, ApiError, DEMO } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { MAX_MONITORED, sectorOf } from "@/lib/market";
import type { WatchItem } from "@/lib/types";

/** Owner picks which stocks the AI pipeline monitors: any NIFTY 50 stock, at most MAX_MONITORED at once. */
export default function Settings() {
  const { me } = useMe();
  const res = useApi<WatchItem[]>("/watchlist");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [q, setQ] = useState("");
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
    <div className="space-y-8">
      <div>
        <h1>Settings</h1>
        <p className="mt-1 text-sm text-ink-2">Choose which stocks the AI pipeline monitors, up to {MAX_MONITORED} at a time.</p>
      </div>
      {me && <Notice>Signed in as {me.email} ({me.role}).{!owner && " Only the owner can change which stocks are monitored."}</Notice>}
      {msg && <p className="card text-sm text-sev-high" role="alert">{msg}</p>}
      <Status res={res}>
        {(items) => <Picker items={items} owner={owner} busy={busy} q={q} setQ={setQ} toggle={toggle} />}
      </Status>
    </div>
  );
}

function Picker({ items, owner, busy, q, setQ, toggle }: {
  items: WatchItem[]; owner: boolean; busy: string | null; q: string;
  setQ: (v: string) => void; toggle: (w: WatchItem) => void;
}) {
  const stocks = items.filter((w) => w.kind !== "index");
  const on = stocks.filter((w) => w.active);
  const full = on.length >= MAX_MONITORED;
  const off = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return stocks.filter((w) => !w.active && (!needle || w.symbol.toLowerCase().includes(needle)
      || w.name.toLowerCase().includes(needle) || (sectorOf(w.symbol) ?? "").toLowerCase().includes(needle)));
  }, [stocks, q]);
  return (
    <>
      <section className="card-raised">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <h2>Monitored</h2>
          <span className="text-sm font-medium tabular-nums">{on.length} of {MAX_MONITORED}</span>
        </div>
        <div className="mt-3 h-2 rounded-full bg-sunk" aria-hidden="true">
          <div className={`h-2 rounded-full ${full ? "bg-sev-medium" : "bg-pine"}`}
            style={{ width: `${Math.min(100, (on.length / MAX_MONITORED) * 100)}%` }} />
        </div>
        <p className="mt-3 text-sm text-ink-2">
          Each run reads the news and filings for these stocks and forecasts their range. A stock you add gets its
          price history (since 2019) at the next post-close run, around 16:47 IST.
        </p>
        <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {on.map((w) => (
            <li key={w.symbol} className="flex items-center justify-between gap-3 rounded-xl border border-rule bg-surface px-4 py-3">
              <span className="min-w-0">
                <span className="ticker block">{w.symbol}</span>
                <span className="block truncate text-xs text-mute">{w.name}{sectorOf(w.symbol) && ` · ${sectorOf(w.symbol)}`}</span>
              </span>
              {owner && (
                <button className="btn-ghost shrink-0 py-1 text-sm" disabled={busy === w.symbol} onClick={() => toggle(w)}
                  aria-label={`Stop monitoring ${w.symbol}`}>Remove</button>
              )}
            </li>
          ))}
          {on.length === 0 && <li className="text-sm text-mute">No stocks are monitored. Add some below.</li>}
        </ul>
      </section>

      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2>Add from the NIFTY 50</h2>
          <label className="sm:w-72">
            <span className="sr-only">Search stocks to add</span>
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, symbol or sector"
              className="w-full rounded-xl border border-rule bg-surface px-3 py-2 text-sm outline-none focus:border-pine-bright focus:ring-2 focus:ring-band" />
          </label>
        </div>
        {owner && full && (
          <p className="mt-3 text-sm text-sev-medium">All {MAX_MONITORED} places are taken. Remove a stock above to add another.</p>
        )}
        <ul className="mt-4 divide-y divide-rule-soft">
          {off.map((w) => (
            <li key={w.symbol} className="flex items-center justify-between gap-3 py-2.5">
              <span className="min-w-0">
                <span className="ticker">{w.symbol}</span>{" "}
                <span className="text-sm text-mute">{w.name}</span>
                {sectorOf(w.symbol) && <span className="ml-2 text-xs text-faint">{sectorOf(w.symbol)}</span>}
              </span>
              {owner && (
                <button className="btn-primary shrink-0 py-1 text-sm" disabled={full || busy === w.symbol} onClick={() => toggle(w)}
                  title={full ? `At most ${MAX_MONITORED}: remove one first` : undefined} aria-label={`Monitor ${w.symbol}`}>Add</button>
              )}
            </li>
          ))}
          {off.length === 0 && <li className="py-3 text-sm text-mute">{q ? "No match." : "Every stock on the list is monitored."}</li>}
        </ul>
      </section>
    </>
  );
}
