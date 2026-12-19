// Structure recovered from the text the backend writes in code (never from an LLM).
// The quant analyst's summary is a fixed template (backend/app/agents/quant.py):
//   "BHARATFIN fell 7.7%, 4.7× its EWMA forecast of 1.7%."
// and a verdict's rationale joins one segment per analyst: "[news/rules] … [quant/code] …".

import type { Finding } from "./types";

export interface Shock {
  /** Signed daily move in percent (negative = fell). */
  movePct: number;
  /** The champion model's forecast of a typical daily move, in percent (1 σ). */
  sigmaPct: number;
  /** |move| / σ, as printed by the backend. */
  ratio: number;
  model: string;
}

const SHOCK = /\b(rose|fell)\s+([\d.]+)%,\s*([\d.]+)×\s+its\s+(.+?)\s+forecast of\s+([\d.]+)%/;

/** The move, σ and model from a quant summary, or null (ex-date, missing bar, pre-market). */
export function parseShock(summary: string | null | undefined): Shock | null {
  const m = summary ? SHOCK.exec(summary) : null;
  if (!m) return null;
  const move = Number(m[2]);
  const ratio = Number(m[3]);
  const sigma = Number(m[5]);
  if (![move, ratio, sigma].every(Number.isFinite)) return null;
  return { movePct: m[1] === "fell" ? -move : move, sigmaPct: sigma, ratio, model: m[4] };
}

/** The quant finding's shock for one ticker in a run, if any. */
export function shockFor(findings: Finding[], ticker: string): Shock | null {
  const q = findings.filter((f) => f.ticker === ticker && f.agent === "quant");
  return parseShock(q[q.length - 1]?.summary);
}

export interface Reason {
  agent: string;
  method: string;
  text: string;
}

const AGENT_NAMES: Record<string, string> = {
  news: "News", filings: "Filings", quant: "Price", critic: "Critic",
};

export function agentName(agent: string): string {
  return AGENT_NAMES[agent] ?? agent.charAt(0).toUpperCase() + agent.slice(1);
}

/** Split "[news/rules] a. [quant/code] b." into one reason per analyst; plain text stays one reason. */
export function parseRationale(rationale: string | null | undefined): Reason[] {
  const text = (rationale ?? "").trim();
  if (!text) return [];
  const parts = [...text.matchAll(/\[([a-z_]+)\/([^\]]+)\]\s*([^[]*)/g)];
  if (!parts.length) return [{ agent: "critic", method: "", text }];
  return parts.map((m) => ({ agent: m[1], method: m[2].trim(), text: m[3].trim() })).filter((r) => r.text);
}

/** Where a move lands on a gauge that spans ±`span` σ: 0 = left edge, 1 = right edge (clamped). */
export function gaugePosition(shock: Shock, span = 5): number {
  const z = (Math.sign(shock.movePct) || 1) * shock.ratio;
  return Math.min(1, Math.max(0, (z + span) / (2 * span)));
}

/** "BHARATFIN fell 7.7%…" shown next to the ticker reads better as "Fell 7.7%…". */
export function dropTicker(headline: string, ticker: string): string {
  const h = headline.trim();
  if (!h.toUpperCase().startsWith(ticker.toUpperCase() + " ")) return h;
  const rest = h.slice(ticker.length + 1);
  return rest.charAt(0).toUpperCase() + rest.slice(1);
}
