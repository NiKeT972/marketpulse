// Smoke test of the public site in a real browser (CI runs it against `NEXT_PUBLIC_DEMO=1 npm start`).
// It checks what a visitor sees first: the front page, the live board (or its "unavailable" note,
// since Yahoo may be unreachable), the pipeline panel, the walkthrough on fictional companies,
// the footer link to the dashboard, no script errors, and no sideways scroll on a phone.
import { chromium } from "playwright";
import assert from "node:assert/strict";

const BASE = (process.env.BASE_URL ?? "http://localhost:3000").replace(/\/+$/, "");
const FICTIONAL = ["ACMEINFRA", "BHARATFIN", "ZENFOODS", "VAYUMOTORS"];

const browser = await chromium.launch();
const errors = [];
try {
  for (const [name, viewport] of [["desktop", { width: 1366, height: 900 }], ["phone", { width: 390, height: 844 }]]) {
    const page = await browser.newPage({ viewport });
    page.on("pageerror", (e) => errors.push(`${name}: ${e.message}`));

    await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
    assert.match(await page.textContent("h1"), /moved more than they should/);
    await page.waitForSelector("text=The NIFTY 50, live");
    await page.waitForSelector("section[aria-labelledby=live-pipeline]");
    // the board shows cards, or says prices are unavailable; never an empty, silent page
    await page.waitForFunction(() => document.querySelectorAll("#market li.card:not([aria-busy])").length > 0
      || /unavailable/.test(document.querySelector("#market")?.textContent ?? ""), null, { timeout: 30000 });
    const footer = await page.getAttribute("footer a", "href");
    assert.ok(footer && footer.endsWith("/login"), `footer link: ${footer}`);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(overflow <= 0, `${name}: page scrolls sideways by ${overflow}px`);

    await page.goto(`${BASE}/today`, { waitUntil: "networkidle" });
    const text = await page.textContent("main");
    assert.ok(FICTIONAL.some((t) => text.includes(t)), "walkthrough shows a fictional company");
    assert.match(await page.textContent("header"), /fictional companies/);
    console.log(`${name}: ok`);
    await page.close();
  }
  assert.deepEqual(errors, [], `script errors:\n${errors.join("\n")}`);
  console.log("smoke: all checks passed");
} finally {
  await browser.close();
}
