// Shapes returned by the MarketPulse API (backend/app/api/views.py).

export type Severity = "high" | "medium" | "low" | "none" | "error";

export interface Health {
  status: string;
  version: string;
  mode: "demo" | "live";
  last_success: Record<string, string | null>;
  notice: string;
}

export interface RunSummary {
  run_id: string;
  run_type: string;
  session_date: string | null;
  trigger: string;
  mode: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  revisions: number;
  tokens_in: number;
  tokens_out: number;
  llm_calls: number;
  error: string | null;
  graph_version: string;
  severity_counts?: Partial<Record<Severity, number>>;
  pending?: string[];
}

export interface Finding {
  run_id: string;
  ticker: string;
  agent: string;
  signal: string;
  impact: string;
  confidence: number;
  summary: string;
  event_type: string | null;
  evidence_ids: string[];
  attempt: number;
  method: string;
  model: string | null;
  created_at: string;
}

export interface Verdict {
  run_id: string;
  ticker: string;
  severity: Severity;
  direction: string;
  confidence: number;
  headline: string;
  rationale: string;
  event_type: string | null;
  evidence_ids: string[];
  already_alerted: boolean;
  approval: string;
  decided_by: string | null;
  decided_at: string | null;
  method: string;
  model: string | null;
  created_at: string;
}

export interface Alert extends Verdict {
  session_date: string | null;
  run_type: string;
}

export interface Evidence {
  kind: "news" | "filing" | "quant" | "other";
  title: string;
  url: string | null;
  source?: string;
  tier?: number;
  published_at?: string;
}

export interface ModelUsage {
  calls: number;
  failed: number;
  tokens_in: number;
  tokens_out: number;
}

export interface RunDetail extends RunSummary {
  brief_md: string | null;
  token_usage: { per_model?: Record<string, ModelUsage>; fallbacks?: unknown[] } | null;
  findings: Finding[];
  verdicts: Verdict[];
  evidence: Record<string, Evidence>;
  etl_run_id: string | null;
}

export interface WatchItem {
  symbol: string;
  name: string;
  yf_symbol: string | null;
  aliases: string[];
  must_match: string[];
  active: boolean;
  is_demo: boolean;
  kind: string;
}

export interface Bar { day: string; open: number; high: number; low: number; close: number; volume: number }
export interface BandPoint { day: string; model: string; source: string; sigma_pct: number; lower: number; upper: number }

export interface NewsRow { url_hash: string; title: string; url: string; source: string; tier: number; published_at: string }
export interface FilingRow { id: number; subject: string; url: string; published_at: string; event_hint: string | null }

export interface StockView {
  ticker: string;
  name: string;
  kind: string;
  prices: Bar[];
  band: BandPoint[];
  next_band: BandPoint | null;
  band_sigmas: number;
  champion: { model: string; display: string };
  markers: Alert[];
  news: NewsRow[];
  filings: FilingRow[];
}

export interface EtlRun {
  etl_run_id: string;
  run_id: string | null;
  run_type: string;
  session_date: string | null;
  mode: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  counts: Record<string, unknown>;
  error: string | null;
}

export interface DqRow { etl_run_id: string; check_id: string; ticker: string; level: string; passed: boolean; detail: Record<string, unknown> }

export interface Pipeline {
  etl_runs: EtlRun[];
  latest_dq: DqRow[];
  freshness: {
    last_etl_finished_at: string | null;
    last_etl_status: string | null;
    last_price_day: Record<string, string>;
    last_news_seen_at: string | null;
    last_filing_seen_at: string | null;
  };
}

export interface BacktestRow {
  ticker: string;
  model: string;
  window_end: string;
  n: number;
  qlike: number | null;
  qlike_60: number | null;
  rmse_vol: number | null;
  var95_breach_rate: number | null;
  kupiec_p: number | null;
  dm_p: number | null;
  is_champion: boolean;
}

export interface Metrics {
  window_days: number;
  runs: { total: number; by_status: Record<string, number>; success_rate: number | null };
  tokens_per_run: number | null;
  llm_calls_per_run: number | null;
  backtest: { window_end: string | null; rows: BacktestRow[] };
  evaluation: EvalReport | null;
}

export interface Citation { id: string; kind: "news" | "filing" | "verdict"; ticker: string; date: string; title: string; url: string | null }

export interface ChatReply {
  answer: string;
  citations: Citation[];
  method: "llm" | "rules" | "refusal" | "none";
  model: string | null;
  refused: boolean;
  tickers: string[];
  dates: string[];
  notice: string;
}

export interface LabelItem {
  item_type: "news" | "filing";
  item_id: string;
  ticker: string;
  company: string;
  title: string;
  body: string | null;
  source: string;
  url: string | null;
  published_at: string;
}

export interface LabelStats {
  by_type: Record<string, { dev: number; test: number }>;
  total: number;
  dev_needed: number;
  dev_size: number;
  choices: { signal: string[]; impact: string[]; event_type: string[] };
}

export interface AnalystScores {
  direction_accuracy: number | null;
  impact_macro_f1: number | null;
  impact_accuracy: number | null;
  event_type_accuracy?: number | null;
  tokens: number;
}

export interface AnalystEval { n: number; split: string; rules?: AnalystScores; llm?: AnalystScores; llm_minus_rules_f1?: number }

export interface EvalReport {
  created_at: string;
  labels: LabelStats;
  news_analyst: AnalystEval;
  filings_analyst: AnalystEval;
  critic_choice?: { n: number; winner: string | null; inconclusive?: string | null; models: Record<string, { severity_macro_f1: number | null; severity_accuracy: number | null; tokens: number }> };
  event_study: {
    trading_days: number; needed: number; status: "ok" | "pending";
    alerts?: Record<string, { n: number; hit_rate: number | null }>;
    big_moves?: { n: number; missed: number; miss_rate: number | null };
  };
  operations: { success_rate: number | null; median_run_seconds: number | null; tokens_per_run: number | null; approvals_expired: number };
}

export interface Me { email: string; role: "owner" | "reader" }
