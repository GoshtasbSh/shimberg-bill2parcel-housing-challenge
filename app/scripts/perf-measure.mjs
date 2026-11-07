// `node scripts/perf-measure.mjs`: rebuilds the production app, measures first-route bytes (perf-bytes.mjs) and the LCP of /gallery
// (median of 5 cold runs, Playwright Chromium, 1440x900 and 390x844) under the fixed profile in perf-budget.json, then rewrites the
// measured fields of app/perf-budget.json. Session F1 made it (WP2). It serves the build with vite preview on 4392 and stops it after.
import { execFileSync, spawn } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";
import { measureDist } from "./perf-bytes.mjs";

const APP = join(import.meta.dirname, "..");
const FILE = join(APP, "perf-budget.json");
const budget = JSON.parse(readFileSync(FILE, "utf8"));
const P = budget.profile;

execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--logLevel", "error"], { cwd: APP, stdio: "inherit" });
const bytes = measureDist(join(APP, "dist"));

const port = 4392;
const srv = spawn(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "preview", "--host", "127.0.0.1", "--port", String(port), "--strictPort"], { cwd: APP, stdio: "ignore" });
const base = `http://127.0.0.1:${port}`;
for (let i = 0; i < 50; i++) {
  try { if ((await fetch(base)).ok) break; } catch { /* not up yet */ }
  await new Promise((r) => setTimeout(r, 200));
}

async function lcpOnce(browser, vp, mobile) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: P.cpuSlowdown });
  await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: P.network.latencyMs, downloadThroughput: P.network.downloadBytesPerSec, uploadThroughput: P.network.uploadBytesPerSec });
  await page.addInitScript(() => {
    window.__lcp = { t: 0, el: "" };
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lcp = { t: e.startTime, el: e.element ? `${e.element.tagName.toLowerCase()} ${(e.element.textContent ?? "").slice(0, 30)}` : e.url }; }).observe({ type: "largest-contentful-paint", buffered: true });
  });
  await page.goto(`${base}/gallery`, { waitUntil: "load" });
  await page.waitForTimeout(1500);
  const r = await page.evaluate(() => window.__lcp);
  await ctx.close();
  return r;
}

const browser = await chromium.launch();
const lcp = {};
try {
  for (const [name, vp, mobile] of [["1440x900", { width: 1440, height: 900 }, false], ["390x844", { width: 390, height: 844 }, true]]) {
    const runs = [];
    for (let i = 0; i < 5; i++) runs.push(await lcpOnce(browser, vp, mobile));
    const ts = runs.map((r) => Math.round(r.t)).sort((a, b) => a - b);
    lcp[name] = { medianMs: ts[2], runsMs: ts, element: runs[0].el };
  }
} finally {
  await browser.close();
  srv.kill();
}

budget.measured = { date: new Date().toISOString().slice(0, 10), machine: "cloud machine, not the bench machine; re-measure locally before merge", firstRouteJsGzipBytes: bytes.firstRouteJs.gzipBytes, firstRouteJsFiles: bytes.firstRouteJs.files, cssGzipBytes: bytes.css.gzipBytes, fonts: bytes.fonts, lcpGallery: lcp };
writeFileSync(FILE, `${JSON.stringify(budget, null, 1)}\n`);
console.log(JSON.stringify(budget.measured, null, 1));
