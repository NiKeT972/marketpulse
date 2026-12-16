import { parseBrief, type Inline } from "@/lib/brief";

function Parts({ parts }: { parts: Inline[] }) {
  return <>{parts.map((p, i) => p.bold ? <strong key={i}>{p.text}</strong> : p.italic ? <em key={i}>{p.text}</em> : <span key={i}>{p.text}</span>)}</>;
}

/** Renders the reporter's markdown as React elements: text from the database is never parsed as HTML. */
export default function Brief({ md }: { md: string }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {parseBrief(md).map((b, i) => {
        switch (b.kind) {
          case "h1": return <h2 key={i} className="text-lg"><Parts parts={b.parts} /></h2>;
          case "h2": return <h3 key={i} className="pt-2 font-semibold text-navy-900"><Parts parts={b.parts} /></h3>;
          case "rule": return <hr key={i} className="border-slate-200" />;
          case "list": return <ul key={i} className="list-disc space-y-1 pl-5">{b.items.map((it, j) => <li key={j}><Parts parts={it} /></li>)}</ul>;
          default: return <p key={i}><Parts parts={b.parts} /></p>;
        }
      })}
    </div>
  );
}
