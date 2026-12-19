"use client";
import Link from "next/link";
import { SeverityBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { runLabel, sessionDate } from "@/lib/format";
import type { Alert, WatchItem } from "@/lib/types";

export default function Stocks() {
  const wl = useApi<WatchItem[]>("/watchlist");
  const alerts = useApi<Alert[]>("/alerts?severity=high,medium&limit=200");
  const last = new Map<string, Alert>();
  for (const a of alerts.data ?? []) if (!last.has(a.ticker)) last.set(a.ticker, a);
  return (
    <div className="space-y-5">
      <div>
        <h1>Stocks</h1>
        <p className="mt-1 text-sm text-ink-2">The watchlist, with each stock&apos;s most recent medium or high alert.</p>
      </div>
      <Status res={wl}>
        {(items) => {
          const stocks = items.filter((w) => w.kind !== "index")
            .sort((a, b) => Number(!!last.get(b.symbol)) - Number(!!last.get(a.symbol)) || a.symbol.localeCompare(b.symbol));
          return (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {stocks.map((w) => {
                const a = last.get(w.symbol);
                return (
                  <li key={w.symbol}>
                    <Link href={`/stocks/${w.symbol}`}
                      className="card flex h-full flex-col text-ink no-underline transition-colors hover:border-ink-2/40 hover:no-underline">
                      <span className="flex items-baseline justify-between gap-2">
                        <span className="ticker text-xl">{w.symbol}</span>
                        {!w.active && <span className="text-xs text-faint">Paused</span>}
                      </span>
                      <span className="text-sm text-mute">{w.name}</span>
                      <span className="mt-4 border-t border-rule-soft pt-3 text-sm">
                        {a ? (
                          <>
                            <span className="flex items-center gap-2">
                              <SeverityBadge s={a.severity} />
                              <span className="text-xs text-mute">{runLabel(a.run_type)}, {sessionDate(a.session_date)}</span>
                            </span>
                            <span className="mt-1.5 line-clamp-2 block text-ink-2">{a.headline}</span>
                          </>
                        ) : <span className="text-faint">No medium or high alerts yet</span>}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          );
        }}
      </Status>
    </div>
  );
}
