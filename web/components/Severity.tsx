import type { Severity } from "@/lib/types";

const LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low", none: "Quiet", error: "Error" };
const TONE: Record<string, string> = {
  high: "bg-sev-high-wash text-sev-high",
  medium: "bg-sev-medium-wash text-sev-medium",
  low: "bg-sunk text-ink-2",
  none: "bg-transparent text-faint",
  error: "bg-fuchsia-50 text-fuchsia-800",
};
const DOT: Record<string, string> = {
  high: "bg-sev-high", medium: "bg-sev-medium", low: "bg-mute", none: "bg-rule", error: "bg-fuchsia-700",
};

export function SeverityBadge({ s }: { s: Severity | string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ${TONE[s] ?? TONE.none}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${DOT[s] ?? DOT.none}`} aria-hidden="true" />
      {LABEL[s] ?? s}
    </span>
  );
}

const STATUS: Record<string, [string, string]> = {
  done: ["Done", "text-ok"],
  ok: ["OK", "text-ok"],
  paused: ["Waiting for approval", "text-pine"],
  failed: ["Failed", "text-sev-high"],
  error: ["Error", "text-sev-high"],
  missed_late: ["Started late", "text-sev-medium"],
  skipped_holiday: ["Market closed", "text-mute"],
  too_early: ["Too early", "text-mute"],
  already_done: ["Already done", "text-mute"],
  expired: ["Approval expired", "text-sev-medium"],
  running: ["Running", "text-pine"],
};

export function StatusBadge({ s }: { s: string }) {
  const [label, tone] = STATUS[s] ?? [s.replace(/_/g, " "), "text-mute"];
  return <span className={`inline-flex items-center text-xs font-medium ${tone}`}>{label}</span>;
}
