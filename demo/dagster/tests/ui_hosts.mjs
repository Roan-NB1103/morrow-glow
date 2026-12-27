// Opens the Dagster UI's asset graph in headless Chromium (Playwright) and
// prints, as JSON, every origin the page sent a request to (data: and blob:
// URLs, which stay in the page, are left out) and whether the graph rendered.
// Used by tests/integration.sh when Playwright is available.
// Usage: node ui_hosts.mjs http://127.0.0.1:PORT [SCREENSHOT.png]
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const [base, screenshot] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const origins = new Set();
page.on("request", (request) => {
  const url = new URL(request.url());
  if (url.protocol !== "data:" && url.protocol !== "blob:") origins.add(url.origin);
});
// The gold group's lineage (code location "demo"; the UI writes a location's
// only repository, __repository__, as the location's name).
await page.goto(`${base}/locations/demo/asset-groups/gold`, { waitUntil: "networkidle", timeout: 60000 });
// The graph draws one node per asset; wait for a Gold model's name to appear.
let rendered = true;
try {
  await page.getByText("fct_order_items").first().waitFor({ timeout: 30000 });
} catch {
  rendered = false;
}
await page.waitForTimeout(2000);
if (screenshot) await page.screenshot({ path: screenshot });
await browser.close();
console.log(JSON.stringify({ origins: [...origins].sort(), rendered }));
