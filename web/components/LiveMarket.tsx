"use client";
import { useEffect, useMemo, useState } from "react";
import RangeGauge from "./RangeGauge";
import { sessionDate, num } from "@/lib/format";
import { filterStocks, NIFTY50, SECTORS, type StockStat } from "@/lib/market";

interface Market { source: string; fetchedAt: string; stocks: StockStat[]; missing: string[]; monitoredLive?: boolean }

// The query names the list's shape, so a copy cached before a list change (by the browser or an edge)
// is never reused; the server itself still caches for 30 minutes.
const MARKET_URL = `/api/market?list=nifty${NIFTY50.length}-v2`;

let cache: Promise<Market | null> | null = null;
function load(): Promise<Market | null> {
  cache ??= fetch(MARKET_URL, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  return cache;
}

/** Real stocks from Yahoo Finance; null while loading, false if it could not be fetched. */
function useMarket(): Market | null | false {
  const [m, setM] = useState<Market | null | false>(null);
  useEffect(() => { load().then((x) => setM(x && x.stocks.length ? x : false)); }, []);
  return m;
}

const shock = (s: StockStat) => ({ movePct: s.movePct, sigmaPct: s.sigmaPct, ratio: s.ratio, model: "EWMA" });

function Verdict({ s }: { s: StockStat }) {
  const out = s.ratio >= 2;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ${
      out ? "bg-sev-medium-wash text-sev-medium" : "bg-sunk text-ink-2"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${out ? "bg-sev-medium" : "bg-mute"}`} aria-hidden="true" />
      {out ? "Outside its usual range" : "Within its usual range"}
    </span>
  );
}

function Spark({ closes, up }: { closes: number[]; up: boolean }) {
  if (closes.length < 2) return null;
  const lo = Math.min(...closes), hi = Math.max(...closes), span = hi - lo || 1;
  const pts = closes.map((c, i) => `${(i / (closes.length - 1)) * 100},${30 - ((c - lo) / span) * 28 - 1}`).join(" ");
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-10 w-full" aria-hidden="true">
      <polyline points={pts} fill="none" stroke={up ? "var(--color-ok)" : "var(--color-sev-high)"} strokeWidth="1.5"
        vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}

/** The hero's 3D stack: the three real stocks that moved most against their usual range. */
export function HeroStack() {
  const m = useMarket();
  const top = m ? m.stocks.slice(0, 3) : [];
  return (
    <div className="relative mx-auto w-full max-w-xl" style={{ perspective: "1400px" }}>
      <div className="space-y-4 [--shift:6px] [--tilt:-8deg] sm:[--shift:18px] sm:[--tilt:-16deg]"
        style={{ transform: "rotateX(14deg) rotateY(var(--tilt)) rotateZ(2deg)", transformStyle: "preserve-3d" }}>
        {(m ? top : [0, 1, 2]).map((s, i) => (
          <div key={typeof s === "number" ? s : s.symbol} className="rounded-2xl border border-white/80 bg-surface p-5"
            style={{
              boxShadow: i === 0 ? "var(--shadow-3)" : "var(--shadow-2)",
              transform: `translateZ(${i === 0 ? 70 : 30 - i * 15}px) translateX(calc(var(--shift) * ${i}))`,
              animation: `rise 0.8s ${0.15 + i * 0.12}s cubic-bezier(0.2,0.8,0.2,1) both`,
            }}>
            {typeof s === "number" ? (
              <div className="space-y-3" aria-busy="true">
                <div className="h-4 w-1/3 animate-pulse rounded bg-sunk" />
                <div className="h-6 animate-pulse rounded bg-sunk" />
                <div className="h-3 w-2/3 animate-pulse rounded bg-sunk" />
              </div>
            ) : (
              <>
                <div className="flex items-baseline justify-between gap-3">
                  <span><span className="ticker text-xl">{s.symbol}</span> <span className="text-sm text-mute">{s.name}</span></span>
                  <Verdict s={s} />
                </div>
                <RangeGauge shock={shock(s)} className="mt-3" />
                <p className="mt-2 text-sm text-ink-2">
                  Closed at ₹{num(s.close, 2)} on {sessionDate(s.day)}: {s.ratio}× a typical day (±{s.sigmaPct}%).
                </p>
              </>
            )}
          </div>
        ))}
      </div>
      {m === false && <p className="mt-4 text-center text-sm text-mute">Live prices are unavailable right now.</p>}
      {m && <p className="mt-6 text-center text-xs text-mute">Live from Yahoo Finance. The three biggest moves against their usual range.</p>}
    </div>
  );
}

const FIRST = 12; // cards shown before "Show all"

function AiBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-band px-2 py-0.5 text-[0.7rem] font-medium text-pine-deep"
      title="One of the stocks (up to 15) the private MarketPulse pipeline monitors with AI analysts">
      AI-monitored
    </span>
  );
}

/** The NIFTY 50 board: last close, the day's move on its range gauge, and the next session's range. */
export function MarketGrid() {
  const m = useMarket();
  const [q, setQ] = useState("");
  const [sector, setSector] = useState<string | null>(null);
  const [aiOnly, setAiOnly] = useState(false);
  const [all, setAll] = useState(false);
  const stocks = useMemo(() => (m ? filterStocks(m.stocks, q, sector, aiOnly) : []), [m, q, sector, aiOnly]);
  if (m === false) return <p className="card text-sm text-ink-2">Live prices from Yahoo Finance are unavailable right now. Try again in a few minutes.</p>;
  const filtering = q.trim() !== "" || sector !== null || aiOnly;
  const shown = filtering || all ? stocks : stocks.slice(0, FIRST);
  const outside = m ? m.stocks.filter((s) => s.ratio >= 2).length : 0;
  const nAi = m ? m.stocks.filter((s) => s.ai).length : 0;
  return (
    <>
      <div className="card-raised mb-8 space-y-4 p-4 sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <label className="relative flex-1">
            <span className="sr-only">Search the NIFTY 50</span>
            <svg viewBox="0 0 20 20" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
              <path d="M13 13l4 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search, e.g. Infosys or HDFC"
              className="w-full rounded-xl border border-rule bg-surface py-2.5 pl-9 pr-3 text-sm shadow-[inset_0_1px_2px_rgb(22_32_28/0.08)] outline-none focus:border-pine-bright focus:ring-2 focus:ring-band" />
          </label>
          <button type="button" aria-pressed={aiOnly} onClick={() => setAiOnly((v) => !v)} className={`chip ${aiOnly ? "chip-on" : ""}`}>
            Only the AI-monitored{nAi ? ` (${nAi})` : ""}
          </button>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by sector">
          <button type="button" aria-pressed={sector === null} onClick={() => setSector(null)} className={`chip ${sector === null ? "chip-on" : ""}`}>All sectors</button>
          {SECTORS.map((s) => (
            <button key={s} type="button" aria-pressed={sector === s} onClick={() => setSector(sector === s ? null : s)}
              className={`chip ${sector === s ? "chip-on" : ""}`}>{s}</button>
          ))}
        </div>
        {m && (
          <p className="text-sm text-ink-2" aria-live="polite">
            {filtering ? `${stocks.length} of ${m.stocks.length} stocks match.` : `${m.stocks.length} stocks, biggest moves against their range first.`}
            {" "}{outside} moved outside their usual range on the last session.
          </p>
        )}
      </div>

      <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {(m ? shown : Array.from({ length: 6 }, (_, i) => i)).map((s) => typeof s === "number" ? (
          <li key={s} className="card h-48 animate-pulse" aria-busy="true" />
        ) : (
          <li key={s.symbol} className="card lift">
            <div className="flex items-baseline justify-between gap-2">
              <span className="flex items-baseline gap-2"><span className="ticker text-xl">{s.symbol}</span>{s.ai && <AiBadge />}</span>
              <span className="tabular-nums">₹{num(s.close, 2)}</span>
            </div>
            <div className="flex items-baseline justify-between gap-2 text-sm text-mute">
              <span className="truncate">{s.name}</span>
              <span className="shrink-0">{sessionDate(s.day)}</span>
            </div>
            {s.sector && <div className="mt-1 text-xs text-faint">{s.sector}</div>}
            <div className="mt-3"><Spark closes={s.closes} up={s.closes[s.closes.length - 1] >= s.closes[0]} /></div>
            <RangeGauge shock={shock(s)} className="mt-2" />
            <div className="mt-3 flex items-center justify-between gap-2 text-xs text-mute">
              <Verdict s={s} />
              <span className="tabular-nums">Next: ₹{num(s.next.lower, 0)} to ₹{num(s.next.upper, 0)}</span>
            </div>
          </li>
        ))}
      </ul>
      {m && stocks.length === 0 && (
        <p className="card text-center text-sm text-ink-2">No NIFTY 50 stock matches that. Try a shorter name or another sector.</p>
      )}
      {m && !filtering && !all && stocks.length > FIRST && (
        <div className="mt-8 text-center">
          <button type="button" className="btn-ghost px-6" onClick={() => setAll(true)}>Show all {stocks.length} stocks</button>
        </div>
      )}
      {m && (
        <p className="mt-6 text-xs text-mute">
          Prices: Yahoo Finance, end of day, fetched {new Date(m.fetchedAt).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })} IST.
          Range: MarketPulse&apos;s EWMA forecast (λ = 0.94), ±2σ, computed only from earlier days. Line: last 60 sessions.
          AI-monitored: the stocks (up to 15, chosen by the owner) whose news and filings the private pipeline reads{m.monitoredLive === false ? "; showing the default selection right now" : ""}; their AI verdicts stay private.
          {m.missing.length > 0 && ` Not available right now: ${m.missing.join(", ")}.`} Statistics, not advice.
        </p>
      )}
    </>
  );
}
