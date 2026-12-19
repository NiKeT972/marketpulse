"use client";
import { useEffect, useState } from "react";
import RangeGauge from "./RangeGauge";
import { sessionDate, num } from "@/lib/format";
import type { StockStat } from "@/lib/market";

interface Market { source: string; fetchedAt: string; stocks: StockStat[]; missing: string[] }

let cache: Promise<Market | null> | null = null;
function load(): Promise<Market | null> {
  cache ??= fetch("/api/market").then((r) => (r.ok ? r.json() : null)).catch(() => null);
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

/** All 15 real stocks: last close, the day's move on its range gauge, and tomorrow's range. */
export function MarketGrid() {
  const m = useMarket();
  if (m === false) return <p className="card text-sm text-ink-2">Live prices from Yahoo Finance are unavailable right now. Try again in a few minutes.</p>;
  const stocks = m ? m.stocks : [];
  return (
    <>
      <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {(m ? stocks : Array.from({ length: 6 }, (_, i) => i)).map((s) => typeof s === "number" ? (
          <li key={s} className="card h-48 animate-pulse" aria-busy="true" />
        ) : (
          <li key={s.symbol} className="card lift">
            <div className="flex items-baseline justify-between gap-2">
              <span className="ticker text-xl">{s.symbol}</span>
              <span className="tabular-nums">₹{num(s.close, 2)}</span>
            </div>
            <div className="flex items-baseline justify-between gap-2 text-sm text-mute">
              <span className="truncate">{s.name}</span>
              <span>{sessionDate(s.day)}</span>
            </div>
            <div className="mt-3"><Spark closes={s.closes} up={s.closes[s.closes.length - 1] >= s.closes[0]} /></div>
            <RangeGauge shock={shock(s)} className="mt-2" />
            <div className="mt-3 flex items-center justify-between gap-2 text-xs text-mute">
              <Verdict s={s} />
              <span className="tabular-nums">Next: ₹{num(s.next.lower, 0)} to ₹{num(s.next.upper, 0)}</span>
            </div>
          </li>
        ))}
      </ul>
      {m && (
        <p className="mt-5 text-xs text-mute">
          Prices: Yahoo Finance, end of day, fetched {new Date(m.fetchedAt).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })} IST.
          Range: MarketPulse&apos;s EWMA forecast (λ = 0.94), ±2σ, computed only from earlier days. Line: last 60 sessions.
          {m.missing.length > 0 && ` Not available right now: ${m.missing.join(", ")}.`} Statistics, not advice.
        </p>
      )}
    </>
  );
}
