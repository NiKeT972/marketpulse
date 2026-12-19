import { NextResponse } from "next/server";
import { analyse, parseYahooChart, NIFTY50, type Listing, type StockStat } from "@/lib/market";

// Real end-of-day prices for the NIFTY 50, fetched server-side from Yahoo Finance and cached for
// 30 minutes. Only prices and computed ranges are returned: no AI verdicts or alerts on real stocks
// leave the private dashboard (DESIGN §9.4).
export const revalidate = 1800;

const HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"];

async function fetchOne(symbol: string): Promise<{ closes: number[]; days: string[] } | null> {
  for (const host of HOSTS) {
    try {
      const res = await fetch(`${host}/v8/finance/chart/${encodeURIComponent(symbol)}.NS?range=6mo&interval=1d`, {
        headers: { "User-Agent": "Mozilla/5.0 (MarketPulse educational project)", Accept: "application/json" },
        next: { revalidate: 1800 },
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) continue;
      const parsed = parseYahooChart(await res.json());
      if (parsed) return parsed;
    } catch {
      // try the next host; one stock failing never fails the page (CLAUDE.md rule 8)
    }
  }
  return null;
}

// Which stocks the private pipeline monitors (symbols only, from the API's public /monitored).
// The Render free tier can be asleep, so this waits a little and otherwise keeps the default 15.
const API = (process.env.MARKETPULSE_API_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL
  ?? "https://marketpulse-api-liie.onrender.com").replace(/\/+$/, "");

async function monitoredSymbols(): Promise<Set<string> | null> {
  try {
    const res = await fetch(`${API}/monitored`, { next: { revalidate: 1800 }, signal: AbortSignal.timeout(15000) });
    if (!res.ok) return null;
    const body = (await res.json()) as { symbols?: unknown };
    return Array.isArray(body.symbols) ? new Set(body.symbols.filter((x): x is string => typeof x === "string")) : null;
  } catch {
    return null;
  }
}

const BATCH = 10; // be gentle with Yahoo: ten requests at a time, not fifty

async function statFor(w: Listing, monitored: Set<string> | null): Promise<StockStat | null> {
  const d = await fetchOne(w.symbol);
  const s = d ? analyse(w.symbol, w.name, d.closes, d.days) : null;
  return s ? { ...s, sector: w.sector, ai: monitored ? monitored.has(w.symbol) : Boolean(w.ai) } : null;
}

export async function GET() {
  const monitored = await monitoredSymbols();
  const results: (StockStat | null)[] = [];
  for (let i = 0; i < NIFTY50.length; i += BATCH) {
    results.push(...(await Promise.all(NIFTY50.slice(i, i + BATCH).map((w) => statFor(w, monitored)))));
  }
  const stocks = results.filter((s): s is StockStat => s !== null).sort((a, b) => b.ratio - a.ratio);
  const missing = NIFTY50.map((w) => w.symbol).filter((s) => !stocks.some((x) => x.symbol === s));
  return NextResponse.json(
    { source: "Yahoo Finance", fetchedAt: new Date().toISOString(), stocks, missing, monitoredLive: monitored !== null },
    { headers: { "Cache-Control": "public, max-age=0, must-revalidate", "CDN-Cache-Control": "public, s-maxage=1800, stale-while-revalidate=3600" } },
  );
}
