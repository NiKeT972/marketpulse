"use client";
import Link from "next/link";
import { SeverityBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { sessionDate } from "@/lib/format";
import type { Alert, WatchItem } from "@/lib/types";

export default function Stocks() {
  const wl = useApi<WatchItem[]>("/watchlist");
  const alerts = useApi<Alert[]>("/alerts?severity=high,medium&limit=200");
  const last = new Map<string, Alert>();
  for (const a of alerts.data ?? []) if (!last.has(a.ticker)) last.set(a.ticker, a);
  return (
    <div className="space-y-4">
      <h1>Stocks</h1>
      <Status res={wl}>
        {(items) => (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {items.filter((w) => w.kind !== "index").map((w) => {
              const a = last.get(w.symbol);
              return (
                <Link key={w.symbol} href={`/stocks/${w.symbol}`} className="card block no-underline hover:border-navy-700/40">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-navy-900">{w.symbol}</span>
                    {!w.active && <span className="text-xs text-slate-400">paused</span>}
                  </div>
                  <div className="text-sm text-slate-600">{w.name}</div>
                  <div className="mt-2 text-xs text-slate-500">
                    {a ? <span className="flex items-center gap-1.5"><SeverityBadge s={a.severity} /> {sessionDate(a.session_date)}</span> : "No medium or high alerts"}
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </Status>
    </div>
  );
}
