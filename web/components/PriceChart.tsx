"use client";
import { useState } from "react";
import { bandPath, linePath, scale } from "@/lib/chart";
import { sessionDate, num } from "@/lib/format";
import type { StockView } from "@/lib/types";

const W = 760, H = 280, PAD = { l: 52, r: 12, t: 12, b: 24 };
const SEV_COLOR: Record<string, string> = { high: "var(--color-sev-high)", medium: "var(--color-sev-medium)" };

/**
 * Daily closes with the volatility band (±2σ around the previous close, from the champion model or a
 * computed EWMA where none is stored) and markers on days with a medium or high alert.
 * Hover or drag a finger across it to read any day.
 */
export default function PriceChart({ v }: { v: StockView }) {
  const [hover, setHover] = useState<number | null>(null);
  const prices = v.prices;
  if (prices.length < 2) return <p className="muted">Not enough price history yet.</p>;
  const idx = new Map(prices.map((p, i) => [p.day, i]));
  const bandByDay = new Map(v.band.map((b) => [b.day, b]));
  const band = v.band.filter((b) => idx.has(b.day)).map((b) => ({ x: idx.get(b.day)!, lo: b.lower, hi: b.upper }));
  const ys = [...prices.map((p) => p.close), ...band.flatMap((b) => [b.lo, b.hi])];
  const lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi - lo) * 0.05 || 1;
  const sx = scale([0, prices.length - 1], [PAD.l, W - PAD.r]);
  const sy = scale([lo - pad, hi + pad], [H - PAD.b, PAD.t]);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo - pad + f * (hi - lo + 2 * pad));
  const xTicks = [0, Math.floor((prices.length - 1) / 2), prices.length - 1];
  const markers = v.markers.filter((m) => m.session_date && idx.has(m.session_date));
  const h = hover !== null ? prices[hover] : null;
  const hb = h ? bandByDay.get(h.day) : undefined;
  const outside = h && hb ? h.close < hb.lower || h.close > hb.upper : false;

  const pick = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((x - PAD.l) / (W - PAD.l - PAD.r)) * (prices.length - 1));
    setHover(Math.max(0, Math.min(prices.length - 1, i)));
  };

  return (
    <figure>
      <div className="mb-2 flex min-h-10 flex-wrap items-baseline gap-x-4 gap-y-0.5 text-sm" aria-live="polite">
        {h ? (
          <>
            <span className="font-medium">{sessionDate(h.day)}</span>
            <span>Close <span className="tabular-nums">{num(h.close, 2)}</span></span>
            {hb && <span className="text-mute">Expected {num(hb.lower, 2)} to {num(hb.upper, 2)}</span>}
            {outside && <span className="font-medium text-sev-medium">Outside the range</span>}
          </>
        ) : <span className="text-mute">Point at the chart to read a day.</span>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full touch-pan-y select-none" role="img"
        aria-label={`${v.ticker} daily close for ${prices.length} sessions with a ±${v.band_sigmas}σ volatility band`}
        onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={sy(t)} y2={sy(t)} stroke="var(--color-rule-soft)" />
            <text x={PAD.l - 6} y={sy(t) + 4} textAnchor="end" fontSize="11" fill="var(--color-mute)">{num(t)}</text>
          </g>
        ))}
        {xTicks.map((i) => (
          <text key={i} x={sx(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === prices.length - 1 ? "end" : "middle"} fontSize="11" fill="var(--color-mute)">
            {sessionDate(prices[i].day)}
          </text>
        ))}
        <path d={bandPath(band, sx, sy)} fill="var(--color-band)" />
        <path d={linePath(prices.map((p, i) => ({ x: i, y: p.close })), sx, sy)} fill="none" stroke="var(--color-ink)" strokeWidth="1.6" strokeLinejoin="round" />
        {markers.map((m) => {
          const i = idx.get(m.session_date!)!;
          return (
            <circle key={`${m.run_id}-${m.ticker}`} cx={sx(i)} cy={sy(prices[i].close)} r="5"
              fill={SEV_COLOR[m.severity] ?? "var(--color-mute)"} stroke="white" strokeWidth="1.5">
              <title>{`${sessionDate(m.session_date)}, ${m.severity}: ${m.headline}`}</title>
            </circle>
          );
        })}
        {h && hover !== null && (
          <g pointerEvents="none">
            <line x1={sx(hover)} x2={sx(hover)} y1={PAD.t} y2={H - PAD.b} stroke="var(--color-ink-2)" strokeDasharray="3 3" />
            <circle cx={sx(hover)} cy={sy(h.close)} r="4" fill="var(--color-surface)" stroke="var(--color-ink)" strokeWidth="1.8" />
          </g>
        )}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-mute">
        <span><span className="mr-1.5 inline-block h-0.5 w-4 bg-ink align-middle" />Close</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-4 rounded-sm bg-band align-middle" />Expected range, ±{v.band_sigmas}σ ({v.champion.display})</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full bg-sev-high align-middle" />High alert</span>
        <span><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full bg-sev-medium align-middle" />Medium alert</span>
      </figcaption>
    </figure>
  );
}
