"use client";
import Link from "next/link";
import { useState } from "react";
import { Notice } from "@/components/Status";
import { api, ApiError, DEMO } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { sessionDate } from "@/lib/format";
import { citationHref, splitCitations } from "@/lib/chat";
import type { ChatReply, Citation } from "@/lib/types";

const EXAMPLES = ["Why was LT flagged on 16 Dec?", "What happened with Infosys this week?", "Which filings did NTPC publish recently?"];

/** The answer as React elements: inline [id] citations become numbered links (never raw HTML). */
function AnswerText({ text, citations }: { text: string; citations: Citation[] }) {
  return (
    <p className="whitespace-pre-line text-ink">
      {splitCitations(text, citations.map((c) => c.id)).map((p, i) =>
        "n" in p ? <sup key={i} className="ml-0.5 text-pine">[{p.n}]</sup> : <span key={i}>{p.text}</span>)}
    </p>
  );
}

export default function Ask() {
  const { signedIn, ready } = useMe();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState<ChatReply | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const ask = async (question: string) => {
    if (!question.trim()) return;
    setBusy(true); setErr(null); setReply(null);
    try {
      setReply(await api.post<ChatReply>("/chat", { question }));
    } catch (e) {
      setErr(e instanceof ApiError ? (e.status === 401 ? "Please sign in to ask." : e.message) : "Could not get an answer");
    } finally { setBusy(false); }
  };

  if (DEMO) return (
    <div className="space-y-8">
      <h1>Ask</h1>
      <Notice>The chat agent answers from stored news, filings and verdicts, with citations. It needs a signed-in reader, so it is off in this read-only demo.</Notice>
    </div>
  );

  return (
    <div className="space-y-8">
      <h1>Ask</h1>
      <p className="muted">
        Questions about what MarketPulse flagged and why. Answers come only from stored news, NSE filings and verdicts, with links to each.
        It never says whether to buy or sell.
      </p>
      {ready && !signedIn && <Notice>Please <Link href="/login" className="underline">sign in</Link> to ask.</Notice>}
      <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <textarea value={q} onChange={(e) => setQ(e.target.value)} maxLength={500} rows={2}
          placeholder="e.g. Why was LT flagged on 16 Dec?" aria-label="Your question"
          className="w-full rounded-lg border border-rule bg-surface px-3 py-2.5 focus:border-pine focus:outline-none text-sm" />
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-primary" disabled={busy || !q.trim()}>{busy ? "Thinking…" : "Ask"}</button>
          {EXAMPLES.map((x) => (
            <button key={x} type="button" className="rounded-full border border-rule px-3 py-1 text-xs text-mute hover:bg-ground"
              onClick={() => { setQ(x); ask(x); }} disabled={busy}>{x}</button>
          ))}
        </div>
        {busy && <p className="muted">Searching stored items… the first question after a quiet spell can take up to a minute.</p>}
      </form>
      {err && <Notice>{err}</Notice>}
      {reply && (
        <section className="card space-y-3">
          <AnswerText text={reply.answer} citations={reply.citations} />
          {reply.citations.length > 0 && (
            <ol className="space-y-1 text-sm">
              {reply.citations.map((c, i) => {
                const href = citationHref(c);
                const label = `${c.ticker} · ${sessionDate(c.date)} · ${c.title}`;
                return (
                  <li key={c.id} className="flex gap-2">
                    <span className="text-pine">[{i + 1}]</span>
                    <span className="text-xs text-mute">{c.kind}</span>
                    {href ? (href.startsWith("/") ? <Link href={href} className="underline">{label}</Link>
                      : <a href={href} target="_blank" rel="noopener noreferrer" className="underline">{label}</a>)
                      : <span>{label}</span>}
                  </li>
                );
              })}
            </ol>
          )}
          <p className="muted">
            {reply.method === "llm" ? `Answered by ${reply.model}` : reply.method === "rules" ? "Listed by rules (no model answer)" : reply.refused ? "Fixed reply" : "No stored items"}
            {reply.tickers.length > 0 && ` · ${reply.tickers.join(", ")}`} · {reply.notice}
          </p>
        </section>
      )}
    </div>
  );
}
