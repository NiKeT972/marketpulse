// Parses the reporter's markdown brief (a small fixed subset) into blocks rendered as React
// elements, so no HTML from the database is ever injected into the page.

export type Inline = { text: string; bold?: boolean; italic?: boolean };
export type Block =
  | { kind: "h1" | "h2" | "p"; parts: Inline[] }
  | { kind: "list"; items: Inline[][] }
  | { kind: "rule" };

export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  const re = /\*\*(.+?)\*\*|(?<![\w])_(.+?)_(?![\w])/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    const i = m.index ?? 0;
    if (i > last) out.push({ text: text.slice(last, i) });
    if (m[1] !== undefined) out.push({ text: m[1], bold: true });
    else out.push({ text: m[2], italic: true });
    last = i + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

export function parseBrief(md: string): Block[] {
  const blocks: Block[] = [];
  let list: Inline[][] | null = null;
  const flush = () => {
    if (list) blocks.push({ kind: "list", items: list });
    list = null;
  };
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    if (line.startsWith("- ")) {
      (list ??= []).push(inline(line.slice(2)));
      continue;
    }
    flush();
    if (!line) continue;
    if (line.startsWith("## ")) blocks.push({ kind: "h2", parts: inline(line.slice(3)) });
    else if (line.startsWith("# ")) blocks.push({ kind: "h1", parts: inline(line.slice(2)) });
    else if (line === "---") blocks.push({ kind: "rule" });
    else blocks.push({ kind: "p", parts: inline(line) });
  }
  flush();
  return blocks;
}
