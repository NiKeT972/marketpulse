// Real NSE prices from Yahoo Finance, turned into the same "expected range" the backend uses.
// Everything here is computed in code (CLAUDE.md rule 3) and uses no look-ahead (rule 9):
// the range a day is judged against comes only from returns before that day.

// NIFTY 50 constituents (verified on Yahoo Finance, Dec 2026). `ai` marks the default 15 the private
// pipeline monitors; the owner can change the selection, and /api/market reads the live one.
export interface Listing { symbol: string; name: string; sector: string; ai?: boolean }

export const NIFTY50: Listing[] = [
  { symbol: "ADANIENT", name: "Adani Enterprises", sector: "Metals & mining", ai: true },
  { symbol: "ADANIPORTS", name: "Adani Ports & SEZ", sector: "Services" },
  { symbol: "APOLLOHOSP", name: "Apollo Hospitals", sector: "Healthcare" },
  { symbol: "ASIANPAINT", name: "Asian Paints", sector: "Consumer" },
  { symbol: "AXISBANK", name: "Axis Bank", sector: "Banks" },
  { symbol: "BAJAJ-AUTO", name: "Bajaj Auto", sector: "Auto" },
  { symbol: "BAJFINANCE", name: "Bajaj Finance", sector: "Financial services" },
  { symbol: "BAJAJFINSV", name: "Bajaj Finserv", sector: "Financial services" },
  { symbol: "BEL", name: "Bharat Electronics", sector: "Capital goods" },
  { symbol: "BHARTIARTL", name: "Bharti Airtel", sector: "Telecom", ai: true },
  { symbol: "CIPLA", name: "Cipla", sector: "Healthcare" },
  { symbol: "COALINDIA", name: "Coal India", sector: "Energy" },
  { symbol: "DRREDDY", name: "Dr. Reddy's Laboratories", sector: "Healthcare" },
  { symbol: "EICHERMOT", name: "Eicher Motors", sector: "Auto" },
  { symbol: "ETERNAL", name: "Eternal (Zomato)", sector: "Consumer services", ai: true },
  { symbol: "GRASIM", name: "Grasim Industries", sector: "Materials" },
  { symbol: "HCLTECH", name: "HCL Technologies", sector: "IT" },
  { symbol: "HDFCBANK", name: "HDFC Bank", sector: "Banks", ai: true },
  { symbol: "HDFCLIFE", name: "HDFC Life Insurance", sector: "Financial services" },
  { symbol: "HINDALCO", name: "Hindalco Industries", sector: "Metals & mining" },
  { symbol: "HINDUNILVR", name: "Hindustan Unilever", sector: "Consumer" },
  { symbol: "ICICIBANK", name: "ICICI Bank", sector: "Banks", ai: true },
  { symbol: "INDIGO", name: "InterGlobe Aviation (IndiGo)", sector: "Services" },
  { symbol: "INFY", name: "Infosys", sector: "IT", ai: true },
  { symbol: "ITC", name: "ITC", sector: "Consumer", ai: true },
  { symbol: "JIOFIN", name: "Jio Financial Services", sector: "Financial services" },
  { symbol: "JSWSTEEL", name: "JSW Steel", sector: "Metals & mining" },
  { symbol: "KOTAKBANK", name: "Kotak Mahindra Bank", sector: "Banks" },
  { symbol: "LT", name: "Larsen & Toubro", sector: "Capital goods", ai: true },
  { symbol: "M&M", name: "Mahindra & Mahindra", sector: "Auto" },
  { symbol: "MARUTI", name: "Maruti Suzuki", sector: "Auto", ai: true },
  { symbol: "MAXHEALTH", name: "Max Healthcare", sector: "Healthcare" },
  { symbol: "NESTLEIND", name: "Nestle India", sector: "Consumer" },
  { symbol: "NTPC", name: "NTPC", sector: "Energy", ai: true },
  { symbol: "ONGC", name: "Oil & Natural Gas Corp", sector: "Energy" },
  { symbol: "POWERGRID", name: "Power Grid Corp", sector: "Energy" },
  { symbol: "RELIANCE", name: "Reliance Industries", sector: "Energy", ai: true },
  { symbol: "SBILIFE", name: "SBI Life Insurance", sector: "Financial services" },
  { symbol: "SBIN", name: "State Bank of India", sector: "Banks", ai: true },
  { symbol: "SHRIRAMFIN", name: "Shriram Finance", sector: "Financial services" },
  { symbol: "SUNPHARMA", name: "Sun Pharmaceutical", sector: "Healthcare", ai: true },
  { symbol: "TATACONSUM", name: "Tata Consumer Products", sector: "Consumer" },
  { symbol: "TMPV", name: "Tata Motors Passenger Vehicles", sector: "Auto", ai: true },
  { symbol: "TATASTEEL", name: "Tata Steel", sector: "Metals & mining" },
  { symbol: "TCS", name: "Tata Consultancy Services", sector: "IT", ai: true },
  { symbol: "TECHM", name: "Tech Mahindra", sector: "IT" },
  { symbol: "TITAN", name: "Titan Company", sector: "Consumer" },
  { symbol: "TRENT", name: "Trent", sector: "Consumer" },
  { symbol: "ULTRACEMCO", name: "UltraTech Cement", sector: "Materials" },
  { symbol: "WIPRO", name: "Wipro", sector: "IT" },
];

/** The 15 stocks the AI pipeline monitors (backend watchlist). */
export const REAL_WATCHLIST: Listing[] = NIFTY50.filter((s) => s.ai);

/** Sectors in display order: the most common first. */
export const SECTORS: string[] = [...new Set(NIFTY50.map((s) => s.sector))]
  .sort((a, b) => NIFTY50.filter((s) => s.sector === b).length - NIFTY50.filter((s) => s.sector === a).length || a.localeCompare(b));

export const LAMBDA = 0.94; // RiskMetrics EWMA, as in the backend
const SEED = 20; // returns used to seed the variance

export interface StockStat {
  symbol: string;
  name: string;
  sector?: string;
  ai?: boolean;         // one of the 15 stocks the AI pipeline monitors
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

/** Filters the board: free text matches symbol or name; sector and "AI-monitored" narrow it further. */
export function filterStocks(stocks: StockStat[], q: string, sector: string | null, aiOnly: boolean): StockStat[] {
  const needle = q.trim().toLowerCase();
  return stocks.filter((s) =>
    (!needle || s.symbol.toLowerCase().includes(needle) || s.name.toLowerCase().includes(needle)) &&
    (!sector || s.sector === sector) && (!aiOnly || s.ai));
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

/** The AI pipeline monitors at most this many stocks at once (backend MAX_ACTIVE). */
export const MAX_MONITORED = 15;

/** Sector of a NIFTY 50 symbol, if known. */
export function sectorOf(symbol: string): string | undefined {
  return NIFTY50.find((s) => s.symbol === symbol)?.sector;
}
