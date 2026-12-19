import { test } from "node:test";
import assert from "node:assert/strict";
import { parseBrief, inline } from "./brief.ts";
import { demoFile, filterAlerts } from "./demo.ts";
import { istDateTime, sessionDate, hoursSince, durationSec } from "./format.ts";
import { scale, bandPath } from "./chart.ts";
import { authBaseUrl } from "./authurl.ts";
import { citationHref, splitCitations } from "./chat.ts";
import { parseShock, parseRationale, gaugePosition, shockFor } from "./insight.ts";
import { parseMetrics } from "./pipeline.ts";
import { analyse, ewmaSigmas, parseYahooChart, filterStocks, NIFTY50, REAL_WATCHLIST, SECTORS, MAX_MONITORED, sectorOf, type StockStat } from "./market.ts";

test("brief: headings, lists, rules and inline marks", () => {
  const blocks = parseBrief("# Title\n\n## High\n- **NTPC**: _event_ seen\n- b\n---\nEducational project. Not investment advice.");
  assert.deepEqual(blocks.map((b) => b.kind), ["h1", "h2", "list", "rule", "p"]);
  const list = blocks[2];
  assert.ok(list.kind === "list");
  assert.deepEqual(list.items[0], [{ text: "NTPC", bold: true }, { text: ": " }, { text: "event", italic: true }, { text: " seen" }]);
});

test("brief: html in the text stays text", () => {
  assert.deepEqual(inline("<script>x</script>"), [{ text: "<script>x</script>" }]);
  assert.deepEqual(inline("snake_case_name"), [{ text: "snake_case_name" }]);
});

test("demo: api paths map to static files", () => {
  assert.equal(demoFile("/runs"), "/demo/runs.json");
  assert.equal(demoFile("/runs/2026-12-03-post_close-abc"), "/demo/runs/2026-12-03-post_close-abc.json");
  assert.equal(demoFile("/stocks/acmeinfra?days=180"), "/demo/stocks/ACMEINFRA.json");
  assert.equal(demoFile("/alerts?severity=high"), "/demo/alerts.json");
  assert.equal(demoFile("/runs/../../etc"), null);
  assert.equal(demoFile("/runs/x/decision"), null);
  assert.equal(demoFile("/me"), "demo:me");
  assert.equal(demoFile("/metrics?days=30"), "/demo/metrics.json");
});

test("demo: alert filters", () => {
  const rows = [{ severity: "high", ticker: "A" }, { severity: "low", ticker: "B" }, { severity: "medium", ticker: "A" }];
  assert.equal(filterAlerts(rows, "/alerts?severity=high,medium").length, 2);
  assert.equal(filterAlerts(rows, "/alerts?ticker=a").length, 2);
  assert.equal(filterAlerts(rows, "/alerts").length, 3);
});

test("format: UTC is shown in IST", () => {
  assert.equal(istDateTime("2026-12-11T11:17:00+00:00"), "11 Dec, 16:47 IST");
  assert.equal(istDateTime(null), "—");
  assert.equal(sessionDate("2026-12-03"), "3 Dec 2026");
  assert.equal(hoursSince("2026-12-11T00:00:00Z", new Date("2026-12-11T06:00:00Z")), 6);
  assert.equal(durationSec("2026-12-11T00:00:00Z", "2026-12-11T00:01:05Z"), "1m 5s");
});

test("chart: linear scale and band path", () => {
  const s = scale([0, 10], [0, 100]);
  assert.equal(s(5), 50);
  assert.equal(scale([3, 3], [0, 100])(3), 50);
  const p = bandPath([{ x: 0, lo: 1, hi: 2 }, { x: 1, lo: 1, hi: 3 }], (x) => x * 10, (y) => 100 - y);
  assert.equal(p, "M0,98L10,97L10,99L0,99Z");
});

test("auth: the browser uses the site's /sb proxy unless it is turned off", () => {
  const real = "https://abc.supabase.co";
  assert.equal(authBaseUrl("https://mp.vercel.app", real, undefined), "https://mp.vercel.app/sb");
  assert.equal(authBaseUrl("https://mp.vercel.app/", real, "1"), "https://mp.vercel.app/sb");
  assert.equal(authBaseUrl("https://mp.vercel.app", real, "0"), real);
  assert.equal(authBaseUrl(null, real, undefined), real); // server render: no window
});

test("chat: citations become numbers, links stay http(s) or internal run pages", () => {
  const parts = splitCitations("Flagged [verdict:r1:LT] after [news:abc] and [news:zzz].", ["verdict:r1:LT", "news:abc"]);
  assert.deepEqual(parts, [{ text: "Flagged " }, { n: 1 }, { text: " after " }, { n: 2 }, { text: " and " }, { text: "[news:zzz]" }, { text: "." }]);
  const base = { ticker: "LT", date: "2026-12-16", title: "t" };
  assert.equal(citationHref({ ...base, id: "verdict:2026-12-16-post_close-949ecab6:LT", kind: "verdict", url: null }), "/runs/2026-12-16-post_close-949ecab6");
  assert.equal(citationHref({ ...base, id: "news:a", kind: "news", url: "javascript:alert(1)" }), null);
  assert.equal(citationHref({ ...base, id: "news:a", kind: "news", url: "https://x.com/a" }), "https://x.com/a");
});

test("insight: quant shock parsed from the code-written summary", () => {
  const s = parseShock("BHARATFIN fell 7.7%, 4.7× its EWMA forecast of 1.7%.");
  assert.deepEqual(s, { movePct: -7.7, sigmaPct: 1.7, ratio: 4.7, model: "EWMA" });
  assert.equal(parseShock("ADANIENT rose 6.1%, 3.8× its GJR-GARCH forecast of 1.6%.")?.model, "GJR-GARCH");
  assert.equal(parseShock("ZENFOODS is on an ex-date; the 0.5% move is not assessed as a price shock."), null);
  assert.equal(parseShock(null), null);
  const f = (agent: string, summary: string) => ({ ticker: "X", agent, summary }) as never;
  assert.equal(shockFor([f("news", "x"), f("quant", "X rose 1.0%, 0.5× its EWMA forecast of 2.0%.")], "X")?.movePct, 1);
});

test("insight: rationale split per analyst; gauge position clamps", () => {
  const r = parseRationale("[news/rules] 3 headlines lean negative. [quant/code] X fell 7.7%.");
  assert.deepEqual(r.map((x) => [x.agent, x.method]), [["news", "rules"], ["quant", "code"]]);
  assert.equal(r[0].text, "3 headlines lean negative.");
  assert.deepEqual(parseRationale("A plain critic sentence."), [{ agent: "critic", method: "", text: "A plain critic sentence." }]);
  assert.equal(gaugePosition({ movePct: 0.1, sigmaPct: 1, ratio: 0, model: "" }), 0.5);
  assert.equal(gaugePosition({ movePct: -9, sigmaPct: 1, ratio: 9, model: "" }), 0);
  assert.equal(gaugePosition({ movePct: 2.5, sigmaPct: 1, ratio: 2.5, model: "" }), 0.75);
});

test("insight: headline loses a leading ticker only", async () => {
  const { dropTicker } = await import("./insight.ts");
  assert.equal(dropTicker("BHARATFIN fell 7.7%, 4.7× usual.", "BHARATFIN"), "Fell 7.7%, 4.7× usual.");
  assert.equal(dropTicker("Regulator fines BHARATFIN", "BHARATFIN"), "Regulator fines BHARATFIN");
});

test("market: EWMA sigma uses no look-ahead", () => {
  const r = Array.from({ length: 40 }, (_, i) => Math.sin(i) * 1.5);
  const a = ewmaSigmas(r);
  const b = ewmaSigmas([...r.slice(0, -1), 25]); // a shock on the last day
  assert.equal(a.length, r.length - 20 + 1);
  assert.deepEqual(a.slice(0, -1), b.slice(0, -1)); // every forecast up to the last day is unchanged
  assert.ok(b[b.length - 1] > a[a.length - 1]); // only the next-day forecast reacts
});

test("market: analyse flags a big last move against the earlier range", () => {
  const closes = Array.from({ length: 60 }, (_, i) => 100 * (1 + 0.004 * Math.sin(i)));
  closes.push(closes[closes.length - 1] * 0.92); // an 8% fall
  const days = closes.map((_, i) => `2026-01-${String((i % 28) + 1).padStart(2, "0")}`);
  const s = analyse("X", "X Ltd", closes, days)!;
  assert.equal(s.movePct, -8);
  assert.ok(s.ratio > 5 && s.next.lower < s.close && s.next.upper > s.close);
  assert.equal(s.closes.length, 60);
  assert.equal(analyse("X", "X", [1, 2, 3], ["a", "b", "c"]), null);
});

test("market: Yahoo chart parsing skips null closes and dates in IST", () => {
  const p = parseYahooChart({ chart: { result: [{ timestamp: [1797588560, 1797674960], indicators: { quote: [{ close: [1246, null] }] } }] } });
  assert.deepEqual(p, { closes: [1246], days: ["2026-12-18"] });
  assert.equal(parseYahooChart({}), null);
});

test("market: NIFTY 50 list is complete, unique, and marks the 15 AI-monitored stocks", () => {
  assert.equal(NIFTY50.length, 50);
  assert.equal(new Set(NIFTY50.map((s) => s.symbol)).size, 50);
  assert.deepEqual(REAL_WATCHLIST.map((s) => s.symbol).sort(), [
    "ADANIENT", "BHARTIARTL", "ETERNAL", "HDFCBANK", "ICICIBANK", "INFY", "ITC", "LT", "MARUTI", "NTPC",
    "RELIANCE", "SBIN", "SUNPHARMA", "TCS", "TMPV"]);
  assert.ok(SECTORS.includes("Banks") && SECTORS.includes("IT"));
  assert.ok(NIFTY50.every((s) => SECTORS.includes(s.sector)));
});

test("market: board filter by text, sector and AI-monitored", () => {
  const mk = (symbol: string, name: string, sector: string, ai = false) => ({ symbol, name, sector, ai } as StockStat);
  const all = [mk("INFY", "Infosys", "IT", true), mk("WIPRO", "Wipro", "IT"), mk("HDFCBANK", "HDFC Bank", "Banks", true), mk("HDFCLIFE", "HDFC Life", "Financial services")];
  assert.deepEqual(filterStocks(all, " hdfc ", null, false).map((s) => s.symbol), ["HDFCBANK", "HDFCLIFE"]);
  assert.deepEqual(filterStocks(all, "infosys", null, false).map((s) => s.symbol), ["INFY"]);
  assert.deepEqual(filterStocks(all, "", "IT", false).map((s) => s.symbol), ["INFY", "WIPRO"]);
  assert.deepEqual(filterStocks(all, "", null, true).map((s) => s.symbol), ["INFY", "HDFCBANK"]);
  assert.equal(filterStocks(all, "zzz", null, false).length, 0);
});

test("market: sectorOf and the monitored cap", () => {
  assert.equal(sectorOf("M&M"), "Auto");
  assert.equal(sectorOf("NOPE"), undefined);
  assert.equal(MAX_MONITORED, 15);
  assert.ok(REAL_WATCHLIST.length <= MAX_MONITORED);
});

test("pipeline: public metrics are trimmed to totals", () => {
  const s = parseMetrics({ runs: { total: 24, success_rate: 0.5, by_status: { done: 9, paused: 1, missed_late: 8, failed: 2 } }, latest_run: {
    run_type: "post_close", session_date: "2026-12-18", started_at: "2026-12-18T11:17:00+00:00", status: "done",
    stocks_analysed: 15, flagged: 2, llm_calls: 31 } });
  assert.equal(s.live, true);
  assert.deepEqual(s.lastRun, { runType: "post_close", sessionDate: "2026-12-18", startedAt: "2026-12-18T11:17:00+00:00",
    status: "done", stocksAnalysed: 15, flagged: 2 });
  assert.equal(s.runs30d, 24);
  assert.equal(s.completed30d, 10); // done + paused; skipped or failed runs are not counted
  const empty = parseMetrics({ runs: {}, latest_run: null });
  assert.equal(empty.lastRun, null);
  assert.equal(empty.completed30d, null);
  assert.equal(parseMetrics(null).runs30d, null);
});
