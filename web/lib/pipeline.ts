// The live pipeline's public status, trimmed from the API's /metrics (totals only, no tickers).

export interface PipelineStatus {
  live: boolean;                 // false when the API could not be reached
  lastRun: { runType: string; sessionDate: string | null; startedAt: string | null; status: string;
             stocksAnalysed: number; flagged: number } | null;
  runs30d: number | null;
  completed30d: number | null;   // runs that finished their analysis (done, paused or expired)
}

export const OFFLINE: PipelineStatus = { live: false, lastRun: null, runs30d: null, completed30d: null };

const COMPLETED = ["done", "paused", "expired"];

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" ? v : null);

/** Picks the public totals out of a /metrics response; anything unexpected becomes null. */
export function parseMetrics(json: unknown): PipelineStatus {
  const m = (json ?? {}) as Record<string, unknown>;
  const runs = (m.runs ?? {}) as Record<string, unknown>;
  const lr = m.latest_run as Record<string, unknown> | null | undefined;
  return {
    live: true,
    lastRun: lr && typeof lr === "object" ? {
      runType: str(lr.run_type) ?? "post_close", sessionDate: str(lr.session_date), startedAt: str(lr.started_at),
      status: str(lr.status) ?? "done", stocksAnalysed: num(lr.stocks_analysed) ?? 0, flagged: num(lr.flagged) ?? 0,
    } : null,
    runs30d: num(runs.total),
    completed30d: runs.by_status && typeof runs.by_status === "object"
      ? COMPLETED.reduce((n, k) => n + (num((runs.by_status as Record<string, unknown>)[k]) ?? 0), 0) : null,
  };
}
