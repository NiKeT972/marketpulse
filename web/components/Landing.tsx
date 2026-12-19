import Link from "next/link";
import RangeGauge from "./RangeGauge";
import { SeverityBadge } from "./Severity";
import type { Shock } from "@/lib/insight";

const REPO = "https://github.com/NiKeT972/marketpulse";

/* The four fictional demo companies, as the demo's 3 Dec post-close run saw them. */
const STACK: { t: string; name: string; s: Shock | null; sev: string; line: string }[] = [
  { t: "BHARATFIN", name: "Bharat Finance", s: { movePct: -7.7, sigmaPct: 1.7, ratio: 4.7, model: "EWMA" }, sev: "high", line: "Fell 7.7%, 4.7× a typical day. Regulator penalty in the news." },
  { t: "ACMEINFRA", name: "Acme Infrastructure", s: { movePct: 3.7, sigmaPct: 1.2, ratio: 3.1, model: "EWMA" }, sev: "medium", line: "Rose 3.7% on a ₹1,850 crore order win." },
  { t: "VAYUMOTORS", name: "Vayu Motors", s: { movePct: 0.4, sigmaPct: 1.5, ratio: 0.3, model: "EWMA" }, sev: "none", line: "Inside its normal range." },
];

const STEPS = [
  ["Load and check", "Prices, NSE filings and news land in Postgres. Twelve data-quality checks run before anything reads them."],
  ["Forecast the range", "Five volatility models are backtested per stock. The best recent one sets tomorrow's normal range."],
  ["Read the story", "Language-model analysts read the new headlines and filings. A critic agent reviews them against the price move."],
  ["Ask a person", "A high alert pauses the workflow. The owner approves it from a phone; the run resumes from its checkpoint."],
  ["Send the brief", "An email where every claim links to the headline, filing or price bar behind it."],
] as const;

function Bar({ label, rules, llm, fmt }: { label: string; rules: number; llm: number; fmt: (n: number) => string }) {
  return (
    <div>
      <div className="mb-2 text-sm font-medium">{label}</div>
      {([["Keyword rules", rules, "bg-faint/50"], ["AI analyst", llm, "bg-pine"]] as const).map(([k, v, c]) => (
        <div key={k} className="mb-2 grid grid-cols-[7rem_1fr_3.5rem] items-center gap-3 text-sm">
          <span className="text-mute">{k}</span>
          <span className="h-3 rounded-full bg-sunk" style={{ boxShadow: "inset 0 1px 2px rgb(22 32 28 / 0.15)" }}>
            <span className={`block h-3 rounded-full ${c}`} style={{ width: `${v * 100}%`, animation: "grow 1s cubic-bezier(0.2,0.8,0.2,1) both", transformOrigin: "left" }} />
          </span>
          <span className="text-right font-medium tabular-nums">{fmt(v)}</span>
        </div>
      ))}
    </div>
  );
}

export default function Landing() {
  return (
    <div className="space-y-24 sm:space-y-32">
      {/* Hero */}
      <section className="grid items-center gap-12 pt-4 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
        <div className="animate-rise">
          <h1 className="text-[2.6rem] leading-[1.05] sm:text-[3.4rem]">
            Know which stocks moved more than they should, and why.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-2">
            MarketPulse watches 15 NSE stocks twice every trading day. It forecasts each stock&apos;s normal daily
            range, flags moves outside it, has AI analysts read the news and filings behind them, and asks a
            person before any high alert goes out.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/today" className="btn-primary px-6 text-base">Open the live demo</Link>
            <a href={REPO} className="btn-ghost px-6 text-base" target="_blank" rel="noopener noreferrer">View the code</a>
          </div>
          <p className="mt-5 text-sm text-mute">Educational project. Not investment advice. The demo uses four fictional companies.</p>
        </div>

        <div className="relative mx-auto w-full max-w-xl" style={{ perspective: "1400px" }} aria-label="Example: three stocks on the range gauge">
          <div className="space-y-4 [--shift:6px] [--tilt:-8deg] sm:[--shift:18px] sm:[--tilt:-16deg]"
            style={{ transform: "rotateX(14deg) rotateY(var(--tilt)) rotateZ(2deg)", transformStyle: "preserve-3d" }}>
            {STACK.map((r, i) => (
              <div key={r.t} className="rounded-2xl border border-white/80 bg-surface p-5"
                style={{
                  boxShadow: i === 0 ? "var(--shadow-3)" : "var(--shadow-2)",
                  transform: `translateZ(${i === 0 ? 70 : 30 - i * 15}px) translateX(calc(var(--shift) * ${i}))`,
                  animation: `rise 0.8s ${0.15 + i * 0.12}s cubic-bezier(0.2,0.8,0.2,1) both`,
                }}>
                <div className="flex items-baseline justify-between gap-3">
                  <span><span className="ticker text-xl">{r.t}</span> <span className="text-sm text-mute">{r.name}</span></span>
                  <SeverityBadge s={r.sev} />
                </div>
                <RangeGauge shock={r.s} className="mt-3" />
                <p className="mt-2 text-sm text-ink-2">{r.line}</p>
                {i === 0 && (
                  <div className="mt-4 grid grid-cols-2 gap-2">
                    <span className="btn-primary pointer-events-none">Approve</span>
                    <span className="btn-ghost pointer-events-none">Reject</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How a run works: a real sequence, so it is numbered. */}
      <section>
        <h2 className="font-cond text-3xl font-semibold tracking-tight">What happens at 16:47 every trading day</h2>
        <p className="mt-3 max-w-2xl text-ink-2">A LangGraph workflow of specialised agents, run on GitHub Actions, with every step stored in Postgres.</p>
        <ol className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
          {STEPS.map(([title, body], i) => (
            <li key={title} className="card lift relative">
              <span className="ticker flex h-9 w-9 items-center justify-center rounded-xl bg-ink text-white"
                style={{ boxShadow: "0 6px 14px -4px rgb(22 32 28 / 0.45)" }}>{i + 1}</span>
              <h3 className="mt-5 text-base">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-ink-2">{body}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* Results */}
      <section className="grid gap-8 lg:grid-cols-[1fr_1.1fr] lg:gap-12">
        <div>
          <h2 className="font-cond text-3xl font-semibold tracking-tight">Measured against people, not vibes</h2>
          <p className="mt-3 text-ink-2">
            The owner labels headlines blind on the Label page. The AI analyst is scored against those labels and
            against a keyword-rules baseline. Small sample so far (35 headlines), and the numbers update as labelling continues.
          </p>
          <div className="card-raised mt-8 space-y-6">
            <Bar label="Direction right (good or bad news)" rules={0.6} llm={0.771} fmt={(n) => `${(n * 100).toFixed(0)}%`} />
            <Bar label="Impact score (macro-F1)" rules={0.241} llm={0.47} fmt={(n) => n.toFixed(2)} />
          </div>
        </div>
        <div className="card-raised self-end">
          <h3 className="text-base">Volatility forecasts, 500-session rolling backtest, 15 stocks</h3>
          <p className="mt-1 text-sm text-mute">Lower QLIKE is better. VaR breaches should land near 5%.</p>
          <table className="table mt-4">
            <thead><tr><th>Model</th><th className="text-right">QLIKE</th><th className="text-right">VaR breach</th><th className="text-right">Best on</th></tr></thead>
            <tbody>
              {([["EWMA", "0.420", "4.9%", "8"], ["GJR-GARCH", "0.448", "3.4%", "1"], ["GARCH(1,1)", "0.450", "3.4%", "3"], ["LightGBM (HAR)", "0.460", "7.8%", "3"], ["22-day historical", "0.460", "5.5%", "0"]] as const)
                .map(([m, q, v, b], i) => (
                  <tr key={m} className={i === 0 ? "font-medium" : ""}>
                    <td>{m}</td><td className="text-right tabular-nums">{q}</td><td className="text-right tabular-nums">{v}</td><td className="text-right tabular-nums">{b}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Guardrails */}
      <section className="card-raised grid gap-8 sm:p-10 lg:grid-cols-4">
        {([
          ["Numbers come from code", "Returns, ranges and scores are computed. Language models only read text and explain."],
          ["Analysts have no tools", "Headlines are untrusted, so they reach the models fenced off as data, and every citation is checked."],
          ["A person decides", "High alerts wait for the owner. Unanswered ones expire instead of going out."],
          ["Never advice", "No buy, sell or hold calls, no price targets. The chat refuses to give them."],
        ] as const).map(([t, b]) => (
          <div key={t}>
            <h3 className="text-base">{t}</h3>
            <p className="mt-2 text-sm leading-relaxed text-ink-2">{b}</p>
          </div>
        ))}
      </section>

      {/* Close */}
      <section className="relative overflow-hidden rounded-3xl px-6 py-14 text-center text-white sm:px-12 sm:py-20"
        style={{ background: "radial-gradient(800px 300px at 50% 0%, #2b7a6e, var(--color-pine-deep))", boxShadow: "var(--shadow-3)" }}>
        <h2 className="font-cond text-3xl font-semibold tracking-tight text-white sm:text-4xl">See a run end to end</h2>
        <p className="mx-auto mt-4 max-w-xl text-white/80">
          The demo is a real run of the pipeline on four fictional companies, paused at the approval gate.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/today" className="btn bg-white px-6 text-base text-pine-deep shadow-lg hover:bg-white/90 hover:no-underline">Open the live demo</Link>
          <a href={`${REPO}/blob/main/docs/ARCHITECTURE.md`} target="_blank" rel="noopener noreferrer"
            className="btn border border-white/30 px-6 text-base text-white hover:bg-white/10 hover:no-underline">Read the architecture</a>
        </div>
        <p className="mt-10 text-xs text-white/60">
          LangGraph · Groq (gpt-oss, Qwen) · FastAPI · Postgres + pgvector · arch · LightGBM · Next.js · GitHub Actions
        </p>
      </section>
    </div>
  );
}
