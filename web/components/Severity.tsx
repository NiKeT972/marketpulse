import type { Severity } from "@/lib/types";

const STYLE: Record<string, string> = {
  high: "bg-red-50 text-sev-high ring-red-200",
  medium: "bg-amber-50 text-sev-medium ring-amber-200",
  low: "bg-slate-50 text-sev-low ring-slate-200",
  none: "bg-slate-50 text-slate-400 ring-slate-200",
  error: "bg-fuchsia-50 text-fuchsia-800 ring-fuchsia-200",
};

export function SeverityBadge({ s }: { s: Severity | string }) {
  return <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-semibold uppercase ring-1 ${STYLE[s] ?? STYLE.none}`}>{s}</span>;
}

export function StatusBadge({ s }: { s: string }) {
  const tone = s === "done" || s === "ok" ? "bg-emerald-50 text-emerald-800 ring-emerald-200"
    : s === "paused" ? "bg-blue-50 text-navy-700 ring-blue-200"
    : s === "failed" || s === "error" ? "bg-red-50 text-sev-high ring-red-200"
    : "bg-slate-50 text-slate-600 ring-slate-200";
  return <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium ring-1 ${tone}`}>{s.replace(/_/g, " ")}</span>;
}
