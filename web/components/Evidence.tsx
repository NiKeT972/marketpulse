import type { Evidence } from "@/lib/types";

/** One cited evidence id, resolved to a link where the API knows the source. */
export default function EvidenceLink({ id, ev }: { id: string; ev?: Evidence }) {
  if (!ev) return <code className="text-xs text-slate-500">{id}</code>;
  const label = ev.kind === "news" || ev.kind === "filing" ? ev.title : `${ev.title || id}`;
  const safe = ev.url && /^https?:\/\//.test(ev.url) ? ev.url : null;
  return (
    <span className="text-sm">
      <span className="mr-1 rounded bg-slate-100 px-1 text-[10px] uppercase text-slate-500">{ev.kind}</span>
      {safe ? <a href={safe} target="_blank" rel="noopener noreferrer nofollow">{label}</a> : label}
      {ev.source && <span className="text-xs text-slate-400"> · {ev.source}</span>}
    </span>
  );
}
