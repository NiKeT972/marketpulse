"use client";
import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import { Notice } from "@/components/Status";
import { api, ApiError, DEMO } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { istDateTime } from "@/lib/format";
import type { LabelItem, LabelStats } from "@/lib/types";

const SIGNALS: Array<[string, string]> = [["positive", "p"], ["negative", "n"], ["neutral", "u"], ["mixed", "m"]];
const IMPACTS: Array<[string, string]> = [["none", "0"], ["low", "1"], ["medium", "2"], ["high", "3"]];
const RUBRIC: Array<[string, string]> = [
  ["none", "Not about the company's business, or pure noise (a list, a price recap, a repeat)."],
  ["low", "Routine news: small orders, ESOP allotments, conference calls, analyst chatter."],
  ["medium", "Material but expected: results in line, a sizeable order, a management change, a rating action."],
  ["high", "Could move the stock on its own: big surprise results, a regulator's penalty or ban, a large acquisition, fraud, default."],
];

interface NextReply { item: LabelItem | null; stats: LabelStats }

export default function Label() {
  const { me, ready } = useMe();
  const owner = me?.role === "owner" && !DEMO;
  const [type, setType] = useState<"news" | "filing">("news");
  const [data, setData] = useState<NextReply | null>(null);
  const [skip, setSkip] = useState<string[]>([]);
  const [signal, setSignal] = useState<string | null>(null);
  const [impact, setImpact] = useState<string | null>(null);
  const [event, setEvent] = useState<string>("other");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async (t: "news" | "filing", skipped: string[]) => {
    setBusy(true); setMsg(null);
    try {
      setData(await api.get<NextReply>(`/labels/next?item_type=${t}&skip=${encodeURIComponent(skipped.join(","))}`));
      setSignal(null); setImpact(null); setEvent("other");
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not load the next item");
    } finally { setBusy(false); }
  }, []);

  useEffect(() => { if (owner) load(type, []); }, [owner, type, load]);

  const save = useCallback(async () => {
    const item = data?.item;
    if (!item || !signal || !impact) return;
    setBusy(true); setMsg(null);
    try {
      await api.post("/labels", { item_type: item.item_type, item_id: item.item_id, true_signal: signal, impact,
        event_type: item.item_type === "filing" ? event : null });
      await load(type, skip);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Not saved");
      setBusy(false);
    }
  }, [data, signal, impact, event, load, type, skip]);

  const pass = useCallback(() => {
    const id = data?.item?.item_id;
    if (!id) return;
    const next = [...skip, id];
    setSkip(next);
    load(type, next);
  }, [data, skip, load, type]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!owner || busy || (e.target as HTMLElement)?.tagName === "SELECT") return;
      const s = SIGNALS.find(([, k]) => k === e.key);
      const i = IMPACTS.find(([, k]) => k === e.key);
      if (s) setSignal(s[0]);
      else if (i) setImpact(i[0]);
      else if (e.key === "Enter") save();
      else if (e.key === "s") pass();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [owner, busy, save, pass]);

  if (DEMO) return <div className="space-y-4"><h1>Label</h1><Notice>Labelling builds the evaluation set and is owner-only, so it is off in this demo.</Notice></div>;
  if (!ready) return <div className="space-y-4"><h1>Label</h1><Notice>Loading…</Notice></div>;
  if (!owner) return (
    <div className="space-y-4"><h1>Label</h1>
      <Notice>{me ? "Only the owner labels items." : <>Please <Link href="/login" className="underline">sign in</Link> as the owner.</>}</Notice>
    </div>
  );

  const st = data?.stats;
  const item = data?.item;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1>Label</h1>
        {st && <span className="muted">
          {st.total} labelled · dev set {st.dev_size - st.dev_needed}/{st.dev_size}
          {st.dev_needed === 0 && " (full; new labels go to the test set)"}
        </span>}
      </div>
      <div className="flex gap-2">
        {(["news", "filing"] as const).map((t) => (
          <button key={t} className={t === type ? "btn-primary py-1" : "btn-ghost py-1"} onClick={() => { setSkip([]); setType(t); }}>
            {t === "news" ? "Headlines" : "NSE filings"}
          </button>
        ))}
      </div>
      {msg && <Notice>{msg}</Notice>}
      {item === null && <Notice>Nothing left to label of this kind. New items arrive with each run.</Notice>}
      {item && (
        <section className="card space-y-4">
          <div>
            <div className="muted">{item.ticker} · {item.company} · {item.source} · {istDateTime(item.published_at)}</div>
            <p className="mt-1 text-lg font-medium text-navy-900">{item.title}</p>
            {item.body && item.body !== item.title && <p className="mt-1 text-sm text-slate-700">{item.body}</p>}
            {item.url && /^https?:\/\//.test(item.url) && <a href={item.url} target="_blank" rel="noopener noreferrer" className="text-xs underline">Open the source</a>}
          </div>
          <fieldset>
            <legend className="text-sm font-medium">Direction for the company</legend>
            <div className="mt-1 flex flex-wrap gap-2">
              {SIGNALS.map(([v, k]) => (
                <button key={v} className={signal === v ? "btn-primary py-1" : "btn-ghost py-1"} onClick={() => setSignal(v)} aria-pressed={signal === v}>
                  {v} <kbd className="text-xs opacity-70">{k}</kbd>
                </button>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="text-sm font-medium">Impact</legend>
            <div className="mt-1 flex flex-wrap gap-2">
              {IMPACTS.map(([v, k]) => (
                <button key={v} className={impact === v ? "btn-primary py-1" : "btn-ghost py-1"} onClick={() => setImpact(v)} aria-pressed={impact === v}>
                  {v} <kbd className="text-xs opacity-70">{k}</kbd>
                </button>
              ))}
            </div>
          </fieldset>
          {item.item_type === "filing" && st && (
            <label className="block text-sm">
              <span className="font-medium">Event type</span>
              <select value={event} onChange={(e) => setEvent(e.target.value)} className="ml-2 rounded-md border border-slate-300 px-2 py-1">
                {st.choices.event_type.map((x) => <option key={x} value={x}>{x.replace(/_/g, " ")}</option>)}
              </select>
            </label>
          )}
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy || !signal || !impact} onClick={save}>Save and next <kbd className="text-xs opacity-70">Enter</kbd></button>
            <button className="btn-ghost" disabled={busy} onClick={pass}>Skip <kbd className="text-xs opacity-70">s</kbd></button>
          </div>
        </section>
      )}
      <section className="card">
        <h2>Rubric</h2>
        <p className="muted">Judge only what the text says, as of when it was published. The model&apos;s answer is hidden on purpose.</p>
        <dl className="mt-2 grid gap-1 text-sm sm:grid-cols-[6rem_1fr]">
          {RUBRIC.map(([k, v]) => (<Fragment key={k}><dt className="font-medium">{k}</dt><dd className="text-slate-700">{v}</dd></Fragment>))}
        </dl>
      </section>
    </div>
  );
}
