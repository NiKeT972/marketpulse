"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import PriceChart from "@/components/PriceChart";
import { SeverityBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { istDateTime, num, runLabel, sessionDate } from "@/lib/format";
import type { Alert, StockView } from "@/lib/types";

function safe(url: string): string | null {
  return /^https?:\/\//.test(url) ? url : null;
}

function View({ v, history }: { v: StockView; history: Alert[] }) {
  const last = v.prices.at(-1);
  const prev = v.prices.at(-2);
  const nb = v.next_band;
  return (
    <div className="space-y-4">
      <div>
        <Link href="/stocks" className="text-sm">← Stocks</Link>
        <h1 className="mt-1">{v.ticker} <span className="font-normal text-slate-500">{v.name}</span></h1>
        {last && prev && (
          <p className="text-sm text-slate-600">
            Close {num(last.close, 2)} on {sessionDate(last.day)} ({last.close >= prev.close ? "+" : ""}{num(((last.close / prev.close) - 1) * 100, 2)}%)
          </p>
        )}
      </div>
      <section className="card">
        <h2>Price and expected range</h2>
        <PriceChart v={v} />
        {nb && (
          <p className="mt-2 text-sm text-slate-600">
            Next session ({sessionDate(nb.day)}): typical daily move ±{num(nb.sigma_pct, 2)}%; a close outside{" "}
            {num(nb.lower, 2)} to {num(nb.upper, 2)} would be unusual ({nb.model.toUpperCase()}, {nb.source}). This is a statistical range, not a forecast of direction.
          </p>
        )}
      </section>
      <div className="grid gap-4 md:grid-cols-2">
        <section className="card">
          <h2>Past verdicts</h2>
          {history.length === 0 ? <p className="muted mt-1">None yet.</p> : (
            <ul className="mt-2 divide-y divide-slate-100">
              {history.map((a) => (
                <li key={`${a.run_id}`} className="py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge s={a.severity} />
                    <Link href={`/runs/${a.run_id}`}>{sessionDate(a.session_date)} · {runLabel(a.run_type)}</Link>
                  </div>
                  <p className="mt-0.5 text-slate-700">{a.headline}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="card space-y-3">
          <div>
            <h2>News</h2>
            {v.news.length === 0 ? <p className="muted">None stored.</p> : (
              <ul className="mt-1 space-y-1.5 text-sm">
                {v.news.map((n) => (
                  <li key={n.url_hash}>
                    {safe(n.url) ? <a href={safe(n.url)!} target="_blank" rel="noopener noreferrer nofollow">{n.title}</a> : n.title}
                    <div className="text-xs text-slate-400">{n.source} · {istDateTime(n.published_at)}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h2>Exchange filings</h2>
            {v.filings.length === 0 ? <p className="muted">None stored.</p> : (
              <ul className="mt-1 space-y-1.5 text-sm">
                {v.filings.map((f) => (
                  <li key={f.id}>
                    {safe(f.url) ? <a href={safe(f.url)!} target="_blank" rel="noopener noreferrer nofollow">{f.subject}</a> : f.subject}
                    <div className="text-xs text-slate-400">{istDateTime(f.published_at)}{f.event_hint ? ` · ${f.event_hint}` : ""}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

export default function StockPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const t = encodeURIComponent(ticker.toUpperCase());
  const res = useApi<StockView>(`/stocks/${t}?days=180`);
  const hist = useApi<Alert[]>(`/alerts?ticker=${t}&limit=30`);
  return <Status res={res}>{(v) => <View v={v} history={(hist.data ?? []).filter((a) => a.severity !== "none")} />}</Status>;
}
