import { NextResponse } from "next/server";
import { OFFLINE, parseMetrics } from "@/lib/pipeline";
import { PUBLIC_API } from "@/lib/sites";

// The real pipeline's status for the public front page: totals from the API's public /metrics
// (no tickers, headlines or verdicts; DESIGN §9.4). Cached for 10 minutes and refreshed in the
// background, so the up-to-50 s wait for the free Render service to wake never blocks a visitor.
//
// Keep the last good numbers: when a background refresh cannot reach the API, the handler throws,
// and Next.js keeps serving the previous successful response instead of replacing it with
// "unavailable". Only the build itself (no previous response yet) falls back to OFFLINE.
export const revalidate = 600;

const BUILDING = process.env.NEXT_PHASE === "phase-production-build";

export async function GET() {
  let body = OFFLINE;
  try {
    const res = await fetch(`${PUBLIC_API}/metrics?days=30`, { next: { revalidate: 600 }, signal: AbortSignal.timeout(50000) });
    if (!res.ok) throw new Error(`metrics: HTTP ${res.status}`);
    body = parseMetrics(await res.json());
  } catch (e) {
    if (!BUILDING) throw e; // keep serving the last good response
  }
  return NextResponse.json(body, {
    headers: { "Cache-Control": "public, max-age=0, must-revalidate", "CDN-Cache-Control": "public, s-maxage=600, stale-while-revalidate=1800" },
  });
}
