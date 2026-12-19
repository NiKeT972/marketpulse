import type { Evidence } from "@/lib/types";

const KIND: Record<string, string> = { news: "News", filing: "NSE filing", quant: "Price", other: "Item" };

/** One cited evidence id, resolved to a link where the API knows the source. */
export default function EvidenceLink({ id, ev }: { id: string; ev?: Evidence }) {
  if (!ev) return <span className="text-xs text-faint">{id}</span>;
  const label = ev.title || id;
  const safe = ev.url && /^https?:\/\//.test(ev.url) ? ev.url : null;
  return (
    <span className="block text-sm leading-snug">
      {safe ? <a href={safe} target="_blank" rel="noopener noreferrer nofollow">{label}</a> : <span>{label}</span>}
      <span className="mt-0.5 block text-xs text-faint">{KIND[ev.kind] ?? ev.kind}{ev.source ? `, ${ev.source}` : ""}</span>
    </span>
  );
}
