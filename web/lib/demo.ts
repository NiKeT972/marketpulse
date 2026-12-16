// Demo mode: the public demo site reads static JSON written by `python -m app.cli export-demo`
// (fictional companies only) instead of calling the API. This maps an API path to that file.

/** Marker for /me: in the demo everyone is an anonymous reader. */
export const DEMO_ME = "demo:me";

export function demoFile(path: string): string | null {
  const [p] = path.split("?");
  const clean = p.replace(/^\/+|\/+$/g, "");
  if (clean === "me") return DEMO_ME;
  if (["health", "runs", "alerts", "pipeline", "metrics", "watchlist"].includes(clean)) return `/demo/${clean}.json`;
  const run = clean.match(/^runs\/([\w-]+)$/);
  if (run) return `/demo/runs/${run[1]}.json`;
  const stock = clean.match(/^stocks\/([A-Za-z0-9]+)$/);
  if (stock) return `/demo/stocks/${stock[1].toUpperCase()}.json`;
  return null;
}

/** Applies the /alerts query filters to the full demo list (the API does this server-side). */
export function filterAlerts<T extends { severity: string; ticker: string }>(rows: T[], path: string): T[] {
  const q = new URLSearchParams(path.split("?")[1] ?? "");
  const sev = q.get("severity")?.split(",");
  const ticker = q.get("ticker")?.toUpperCase();
  return rows.filter((r) => (!sev || sev.includes(r.severity)) && (!ticker || r.ticker === ticker));
}
