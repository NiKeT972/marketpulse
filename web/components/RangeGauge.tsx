import { gaugePosition, type Shock } from "@/lib/insight";

const SPAN = 5; // the track covers ±5 typical moves
const BAND = 2; // raised band: the expected range, ±2σ (the same band as the stock chart)

function tone(ratio: number) {
  return ratio >= 3.5 ? "var(--color-sev-high)" : ratio >= 2.5 ? "var(--color-sev-medium)" : "var(--color-ink-2)";
}

/**
 * Today's move against the stock's expected daily range, drawn like an instrument: a sunken track,
 * a raised band (±2σ of the champion volatility forecast) and a dot that travels from zero to where
 * the close landed. Outside the band the dot takes the alert colour.
 */
export default function RangeGauge({ shock, className = "", size = "md" }: {
  shock: Shock | null; className?: string; size?: "md" | "lg";
}) {
  if (!shock) {
    return <div className={`flex h-8 items-center text-xs text-faint ${className}`}>No price move assessed</div>;
  }
  const x = gaugePosition(shock, SPAN) * 100;
  const band = (BAND / SPAN) * 50;
  const c = tone(shock.ratio);
  const dot = size === "lg" ? "h-5 w-5" : "h-4 w-4";
  const label = `${shock.movePct < 0 ? "Fell" : "Rose"} ${Math.abs(shock.movePct)}%, ${shock.ratio} times a typical day ` +
    `(${shock.model} forecast ${shock.sigmaPct}%)`;
  return (
    <div className={`flex items-center gap-4 ${className}`} role="img" aria-label={label}>
      <div className={`relative min-w-0 flex-1 ${size === "lg" ? "h-10" : "h-8"}`} aria-hidden="true">
        {/* sunken track */}
        <div className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-sunk"
          style={{ boxShadow: "inset 0 1px 2px rgb(22 32 28 / 0.18)" }} />
        {/* raised expected-range band */}
        <div className="absolute top-1/2 h-3 -translate-y-1/2 rounded-md bg-band"
          style={{ left: `${50 - band}%`, width: `${2 * band}%`, boxShadow: "0 1px 0 rgb(255 255 255 / 0.8) inset, 0 1px 2px rgb(22 32 28 / 0.12)" }} />
        <div className="absolute top-1 bottom-1 left-1/2 w-px bg-faint/70" />
        {/* the move, drawn from zero */}
        <div className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full"
          style={{
            left: `${Math.min(50, x)}%`, width: `${Math.abs(x - 50)}%`, background: c,
            transformOrigin: x < 50 ? "right" : "left", animation: "grow 0.9s cubic-bezier(0.2,0.8,0.2,1) both",
          }} />
        <div className={`absolute top-1/2 ${dot} -translate-x-1/2 -translate-y-1/2 animate-travel rounded-full`}
          style={{
            left: `${x}%`,
            background: `radial-gradient(circle at 35% 30%, rgb(255 255 255 / 0.55), transparent 45%), ${c}`,
            boxShadow: `0 0 0 3px var(--color-surface), 0 3px 8px -1px ${c}`,
          }} />
      </div>
      <span className={`shrink-0 text-right font-medium tabular-nums ${size === "lg" ? "w-16 text-base" : "w-14 text-sm"}`} style={{ color: c }}>
        {shock.movePct > 0 ? "+" : "−"}{Math.abs(shock.movePct).toFixed(1)}%
      </span>
    </div>
  );
}
