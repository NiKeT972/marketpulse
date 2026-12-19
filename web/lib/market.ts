// Real NSE prices from Yahoo Finance, turned into the same "expected range" the backend uses.
// Everything here is computed in code (CLAUDE.md rule 3) and uses no look-ahead (rule 9):
// the range a day is judged against comes only from returns before that day.

export const REAL_WATCHLIST: { symbol: string; name: string }[] = [
  { symbol: "RELIANCE", name: "Reliance Industries" }, { symbol: "TCS", name: "Tata Consultancy Services" },
  { symbol: "HDFCBANK", name: "HDFC Bank" }, { symbol: "INFY", name: "Infosys" },
  { symbol: "ICICIBANK", name: "ICICI Bank" }, { symbol: "SBIN", name: "State Bank of India" },
  { symbol: "BHARTIARTL", name: "Bharti Airtel" }, { symbol: "ITC", name: "ITC" },
  { symbol: "LT", name: "Larsen & Toubro" }, { symbol: "SUNPHARMA", name: "Sun Pharmaceutical" },
  { symbol: "MARUTI", name: "Maruti Suzuki" }, { symbol: "NTPC", name: "NTPC" },
  { symbol: "TMPV", name: "Tata Motors Passenger Vehicles" }, { symbol: "ETERNAL", name: "Eternal (Zomato)" },
  { symbol: "ADANIENT", name: "Adani Enterprises" },
];

export const LAMBDA = 0.94; // RiskMetrics EWMA, as in the backend
const SEED = 20; // returns used to seed the variance

export interface StockStat {
  symbol: string;
  name: string;
  day: string;          // ISO date of the last close (IST)
  close: number;
  movePct: number;      // last day's simple return, %
  sigmaPct: number;     // EWMA forecast of a typical day for that day, from earlier returns only, %
  ratio: number;        // |move| / sigma
  next: { sigmaPct: number; lower: number; upper: number }; // ±2σ range for the next session
  closes: number[];     // the last 60 closes, for the sparkline
}

/** One-step-ahead EWMA σ (in %) for each day: sigma[i] uses log returns before day i only. */
export function ewmaSigmas(logRetPct: number[], lambda = LAMBDA): number[] {
  if (logRetPct.length <= SEED) return [];
  const seed = logRetPct.slice(0, SEED);
  let v = seed.reduce((a, r) => a + r * r, 0) / SEED;
  const out: number[] = [];
  for (let i = SEED; i < logRetPct.length; i++) {
    out.push(Math.sqrt(v));               // forecast for day i, before seeing it
    v = lambda * v + (1 - lambda) * logRetPct[i] ** 2;
  }
  out.push(Math.sqrt(v));                 // forecast for the next, unseen day
  return out;
}

/** Stats for one stock from its daily closes (oldest first) and their dates. Null if too little data. */
export function analyse(symbol: string, name: string, closes: number[], days: string[]): StockStat | null {
  const pts = closes.map((c, i) => [c, days[i]] as const).filter(([c]) => Number.isFinite(c) && c > 0);
  if (pts.length < SEED + 3) return null;
  const c = pts.map(([v]) => v);
  const lr = c.slice(1).map((v, i) => 100 * Math.log(v / c[i]));
  const sig = ewmaSigmas(lr);
  const sigmaLast = sig[sig.length - 2];  // forecast for the last day, from earlier days only
  const sigmaNext = sig[sig.length - 1];
  const last = c[c.length - 1];
  const movePct = 100 * (last / c[c.length - 2] - 1);
  const z = Math.abs(lr[lr.length - 1]) / sigmaLast;
  const band = (s: number) => Math.exp((2 * s) / 100);
  return {
    symbol, name, day: pts[pts.length - 1][1], close: round(last, 2),
    movePct: round(movePct, 2), sigmaPct: round(sigmaLast, 2), ratio: round(z, 1),
    next: { sigmaPct: round(sigmaNext, 2), lower: round(last / band(sigmaNext), 2), upper: round(last * band(sigmaNext), 2) },
    closes: c.slice(-60).map((v) => round(v, 2)),
  };
}

function round(v: number, d: number) {
  const f = 10 ** d;
  return Math.round(v * f) / f;
}

/** A Yahoo Finance v8 chart response → closes and IST dates (oldest first). */
export function parseYahooChart(json: unknown): { closes: number[]; days: string[] } | null {
  const r = (json as { chart?: { result?: Array<{ timestamp?: number[]; indicators?: { quote?: Array<{ close?: (number | null)[] }> } }> } })
    ?.chart?.result?.[0];
  const ts = r?.timestamp;
  const cl = r?.indicators?.quote?.[0]?.close;
  if (!ts || !cl || ts.length !== cl.length) return null;
  const fmt = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });
  const closes: number[] = [];
  const days: string[] = [];
  ts.forEach((t, i) => {
    const v = cl[i];
    if (typeof v === "number" && Number.isFinite(v)) { closes.push(v); days.push(fmt.format(new Date(t * 1000))); }
  });
  return { closes, days };
}
