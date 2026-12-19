import Link from "next/link";
import { HeroStack, MarketGrid } from "./LiveMarket";
import LivePipeline from "./LivePipeline";

const REPO = "https://github.com/NiKeT972/marketpulse";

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
            MarketPulse watches up to 15 NSE stocks, picked from the NIFTY 50, twice every trading day. It forecasts each stock&apos;s normal daily
            range, flags moves outside it, has AI analysts read the news and filings behind them, and asks a
            person before any high alert goes out.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/today" className="btn-primary px-6 text-base">Walk through a full run</Link>
            <a href={REPO} className="btn-ghost px-6 text-base" target="_blank" rel="noopener noreferrer">View the code</a>
          </div>
          <p className="mt-5 max-w-xl text-sm text-mute">Live prices and ranges for all NIFTY 50 stocks below. The walkthrough replays a full run on four fictional companies, because publishing AI alerts on real stocks would cross into advice. Educational project. Not investment advice.</p>
        </div>

        <HeroStack />
      </section>

      <LivePipeline />

      {/* Real stocks, live from Yahoo Finance */}
      <section id="market">
        <h2 className="font-cond text-3xl font-semibold tracking-tight">The NIFTY 50, live</h2>
        <p className="mt-3 max-w-2xl text-ink-2">
          Real end-of-day prices from Yahoo Finance for India&apos;s 50 largest companies. Each gauge shows the last
          day&apos;s move against the range MarketPulse expected from earlier days. Search, filter by sector, or pick the
          AI-monitored stocks (up to 15, chosen by the owner): for those, moves outside the range are what the private pipeline investigates.
        </p>
        <div className="mt-10"><MarketGrid /></div>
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
          The walkthrough is a full run of the pipeline on four fictional companies, paused at the approval gate.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/today" className="btn bg-white px-6 text-base text-pine-deep shadow-lg hover:bg-white/90 hover:no-underline">Walk through a full run</Link>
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
