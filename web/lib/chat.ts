import type { Citation } from "./types";

/** Where a citation leads: the source article (http/https only), or the run page for a verdict. */
export function citationHref(c: Citation): string | null {
  if (c.kind === "verdict") {
    const runId = c.id.split(":")[1];
    return runId ? `/runs/${encodeURIComponent(runId)}` : null;
  }
  return c.url && /^https?:\/\//.test(c.url) ? c.url : null;
}

/** Split an answer into text and numbered citation markers ([news:…] -> 1, 2, …). */
export function splitCitations(text: string, ids: string[]): Array<{ text: string } | { n: number }> {
  const index = new Map(ids.map((id, i) => [id, i + 1]));
  return text.split(/(\[(?:news|filing|verdict):[^\]\s]+\])/g).filter(Boolean).map((p) => {
    const m = p.match(/^\[(.+)\]$/);
    const n = m ? index.get(m[1]) : undefined;
    return n ? { n } : { text: p };
  });
}
