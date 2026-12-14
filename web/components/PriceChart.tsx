import { bandPath, linePath, scale } from "@/lib/chart";
import { sessionDate, num } from "@/lib/format";
import type { StockView } from "@/lib/types";

const W = 760, H = 280, PAD = { l: 52, r: 12, t: 12, b: 24 };
const SEV_COLOR: Record<string, string> = { high: "#b42318", medium: "#b54708" };

/**
 * Daily closes with the volatility band (±2σ around the previous close, from the champion model or a
 * computed EWMA where none is stored) and markers on days with a medium or high alert.
 */
export default function PriceChart({ v }: { v: StockView }) {
  const prices = v.prices;
  if (prices.length < 2) return <p className="muted">Not enough price history yet.</p>;
  const idx = new Map(prices.map((p, i) => [p.day, i]));
  const band = v.band.filter((b) => idx.has(b.day)).map((b) => ({ x: idx.get(b.day)!, lo: b.lower, hi: b.upper }));
  const ys = [...prices.map((p) => p.close), ...band.flatMap((b) => [b.lo, b.hi])];
  const lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi - lo) * 0.05 || 1;
  const sx = scale([0, prices.length - 1], [PAD.l, W - PAD.r]);
  const sy = scale([lo - pad, hi + pad], [H - PAD.b, PAD.t]);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo - pad + f * (hi - lo + 2 * pad));
  const xTicks = [0, Math.floor((prices.length - 1) / 2), prices.length - 1];
  const markers = v.markers.filter((m) => m.session_date && idx.has(m.session_date));
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img"
        aria-label={`${v.ticker} daily close for ${prices.length} sessions with a ±${v.band_sigmas}σ volatility band`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={sy(t)} y2={sy(t)} stroke="#e2e8f0" />
            <text x={PAD.l - 6} y={sy(t) + 4} textAnchor="end" fontSize="11" fill="#64748b">{num(t)}</text>
          </g>
        ))}
        {xTicks.map((i) => (
          <text key={i} x={sx(i)} y={H - 6} textAnchor={i === 0 ? "start" : i === prices.length - 1 ? "end" : "middle"} fontSize="11" fill="#64748b">
            {sessionDate(prices[i].day)}
          </text>
        ))}
        <path d={bandPath(band, sx, sy)} fill="#1b437f" fillOpacity="0.12" />
        <path d={linePath(prices.map((p, i) => ({ x: i, y: p.close })), sx, sy)} fill="none" stroke="#0b1e3f" strokeWidth="1.6" />
        {markers.map((m) => {
          const i = idx.get(m.session_date!)!;
          return (
            <circle key={`${m.run_id}-${m.ticker}`} cx={sx(i)} cy={sy(prices[i].close)} r="5"
              fill={SEV_COLOR[m.severity] ?? "#475467"} stroke="white" strokeWidth="1.5">
              <title>{`${sessionDate(m.session_date)} · ${m.severity}: ${m.headline}`}</title>
            </circle>
          );
        })}
      </svg>
      <figcaption className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
        <span><span className="mr-1 inline-block h-0.5 w-4 bg-navy-900 align-middle" />Close</span>
        <span><span className="mr-1 inline-block h-2.5 w-4 bg-navy-700/15 align-middle" />±{v.band_sigmas}σ expected range ({v.champion.display})</span>
        <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-sev-high align-middle" />High alert</span>
        <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-sev-medium align-middle" />Medium alert</span>
      </figcaption>
    </figure>
  );
}
