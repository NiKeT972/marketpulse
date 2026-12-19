"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import PriceChart from "@/components/PriceChart";
import { SeverityBadge } from "@/components/Severity";
import { Status } from "@/components/Status";
import { useApi } from "@/lib/hooks";
import { dropTicker } from "@/lib/insight";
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
    <div className="space-y-8">
      <div>
        <Link href="/stocks" className="text-sm">All stocks</Link>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
          <h1 className="ticker text-[2.25rem]">{v.ticker}</h1>
          <span className="text-ink-2">{v.name}</span>
        </div>
        {last && prev && (
          <p className="mt-1 text-sm text-ink-2">
            Closed at <span className="font-medium tabular-nums text-ink">{num(last.close, 2)}</span> on {sessionDate(last.day)},{" "}
            <span className={`font-medium tabular-nums ${last.close >= prev.close ? "text-ok" : "text-sev-high"}`}>
              {last.close >= prev.close ? "+" : "−"}{num(Math.abs((last.close / prev.close - 1) * 100), 2)}%
            </span>{" "}on the day.
          </p>
        )}
      </div>
      <section className="card">
        <h2>Price and expected range</h2>
        <PriceChart v={v} />
        {nb && (
          <div className="mt-4 grid gap-3 rounded-lg bg-ground p-3 text-sm sm:grid-cols-[auto_1fr] sm:items-center sm:gap-6">
            <div>
              <div className="text-xs text-mute">Next session, {sessionDate(nb.day)}</div>
              <div className="font-medium tabular-nums">{num(nb.lower, 2)} to {num(nb.upper, 2)}</div>
            </div>
            <p className="text-ink-2">
              A typical day moves about ±{num(nb.sigma_pct, 2)}% ({nb.model.toUpperCase()}). A close outside this range would be
              flagged as unusual. It is a statistical range, not a forecast of direction.
            </p>
          </div>
        )}
      </section>
      <div className="grid items-start gap-6 md:grid-cols-2">
        <section className="card">
          <h2>Past verdicts</h2>
          {history.length === 0 ? <p className="muted mt-1">None yet.</p> : (
            <ul className="mt-2 divide-y divide-rule-soft">
              {history.map((a) => (
                <li key={`${a.run_id}`} className="py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge s={a.severity} />
                    <Link href={`/runs/${a.run_id}`}>{runLabel(a.run_type)}, {sessionDate(a.session_date)}</Link>
                  </div>
                  <p className="mt-0.5 text-ink-2">{dropTicker(a.headline, v.ticker)}</p>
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
                    <div className="text-xs text-faint">{n.source}, {istDateTime(n.published_at)}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h2>NSE filings</h2>
            {v.filings.length === 0 ? <p className="muted">None stored.</p> : (
              <ul className="mt-1 space-y-1.5 text-sm">
                {v.filings.map((f) => (
                  <li key={f.id}>
                    {safe(f.url) ? <a href={safe(f.url)!} target="_blank" rel="noopener noreferrer nofollow">{f.subject}</a> : f.subject}
                    <div className="text-xs text-faint">{istDateTime(f.published_at)}{f.event_hint ? `, ${f.event_hint.replace(/_/g, " ")}` : ""}</div>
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
  const t = encodeURIComponent(decodeURIComponent(ticker).toUpperCase()); // M&M arrives encoded
  const res = useApi<StockView>(`/stocks/${t}?days=180`);
  const hist = useApi<Alert[]>(`/alerts?ticker=${t}&limit=30`);
  return <Status res={res}>{(v) => <View v={v} history={(hist.data ?? []).filter((a) => a.severity !== "none")} />}</Status>;
}
