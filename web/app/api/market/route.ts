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

const BATCH = 10; // be gentle with Yahoo: ten requests at a time, not fifty

async function statFor(w: Listing): Promise<StockStat | null> {
  const d = await fetchOne(w.symbol);
  const s = d ? analyse(w.symbol, w.name, d.closes, d.days) : null;
  return s ? { ...s, sector: w.sector, ai: Boolean(w.ai) } : null;
}

export async function GET() {
  const results: (StockStat | null)[] = [];
  for (let i = 0; i < NIFTY50.length; i += BATCH) {
    results.push(...(await Promise.all(NIFTY50.slice(i, i + BATCH).map(statFor))));
  }
  const stocks = results.filter((s): s is StockStat => s !== null).sort((a, b) => b.ratio - a.ratio);
  const missing = NIFTY50.map((w) => w.symbol).filter((s) => !stocks.some((x) => x.symbol === s));
  return NextResponse.json(
    { source: "Yahoo Finance", fetchedAt: new Date().toISOString(), stocks, missing },
    { headers: { "Cache-Control": "public, max-age=0, must-revalidate", "CDN-Cache-Control": "public, s-maxage=1800, stale-while-revalidate=3600" } },
  );
}
