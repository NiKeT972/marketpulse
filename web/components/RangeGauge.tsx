import { gaugePosition, type Shock } from "@/lib/insight";

const SPAN = 5; // the track covers ±5 typical moves
const BAND = 2; // shaded: the expected range, ±2σ (the same band as the stock chart)

function tone(ratio: number) {
  return ratio >= 3.5 ? "var(--color-sev-high)" : ratio >= 2.5 ? "var(--color-sev-medium)" : "var(--color-ink-2)";
}

/**
 * Today's move against the stock's expected daily range. The shaded band is ±2σ of the champion
 * volatility forecast; the dot is where the close landed, and it takes the alert colour outside it.
 */
export default function RangeGauge({ shock, className = "" }: { shock: Shock | null; className?: string }) {
  if (!shock) {
    return <div className={`flex h-7 items-center text-xs text-faint ${className}`}>No price move assessed</div>;
  }
  const x = gaugePosition(shock, SPAN) * 100;
  const band = (BAND / SPAN) * 50;
  const from = Math.min(50, x);
  const c = tone(shock.ratio);
  const label = `${shock.movePct < 0 ? "Fell" : "Rose"} ${Math.abs(shock.movePct)}%, ${shock.ratio} times a typical day ` +
    `(${shock.model} forecast ${shock.sigmaPct}%)`;
  return (
    <div className={`flex items-center gap-3 ${className}`} role="img" aria-label={label}>
      <div className="relative h-7 min-w-0 flex-1" aria-hidden="true">
        <div className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-rule" />
        <div className="absolute top-1/2 h-2.5 -translate-y-1/2 rounded-sm bg-band"
          style={{ left: `${50 - band}%`, width: `${2 * band}%` }} />
        <div className="absolute top-1.5 bottom-1.5 left-1/2 w-px bg-faint" />
        <div className="absolute top-1/2 h-0.5 -translate-y-1/2" style={{ left: `${from}%`, width: `${Math.abs(x - 50)}%`, background: c }} />
        <div className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface"
          style={{ left: `${x}%`, background: c }} />
        {shock.ratio > SPAN && (
          <span className="absolute -top-0.5 text-[10px] font-medium" style={{ [x > 50 ? "right" : "left"]: 0, color: c }}>
            {x > 50 ? "›" : "‹"}
          </span>
        )}
      </div>
      <span className="w-14 shrink-0 text-right text-sm font-medium tabular-nums" style={{ color: c }}>
        {shock.movePct > 0 ? "+" : "−"}{Math.abs(shock.movePct).toFixed(1)}%
      </span>
    </div>
  );
}
