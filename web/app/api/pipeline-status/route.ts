import { NextResponse } from "next/server";
import { OFFLINE, parseMetrics } from "@/lib/pipeline";
import { PUBLIC_API } from "@/lib/sites";

// The real pipeline's status for the public front page: totals from the API's public /metrics
// (no tickers, headlines or verdicts; DESIGN §9.4). Cached for 10 minutes and refreshed in the
// background, so the up-to-50 s wait for the free Render service to wake never blocks a visitor.
// If it still fails, the panel says "unavailable" rather than breaking the page.
export const revalidate = 600;

export async function GET() {
  let body = OFFLINE;
  try {
    const res = await fetch(`${PUBLIC_API}/metrics?days=30`, { next: { revalidate: 600 }, signal: AbortSignal.timeout(50000) });
    if (res.ok) body = parseMetrics(await res.json());
  } catch {
    // keep OFFLINE
  }
  return NextResponse.json(body, {
    headers: { "Cache-Control": "public, max-age=0, must-revalidate", "CDN-Cache-Control": "public, s-maxage=600, stale-while-revalidate=1800" },
  });
}
