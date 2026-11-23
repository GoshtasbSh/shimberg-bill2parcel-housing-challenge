// `node scripts/static-first-load.mjs <make publish site folder> [--port 4418] [--runs 5]`: the first load of the judged static site (gate
// audit 5.7, D-4.12 "site first load <= 2 s"). It builds `vite build --mode static`, serves it with the site under /data on vite preview,
// and measures home, results, why and compare at 1440x900 and 390x844 under perf-budget.json's profile (CPU 4x, Fast 4G, cache off,
// cold context per run): LCP, TBT (long tasks over 50 ms after FCP, until 3 s after load) and bytes over the wire (CDP encodedDataLength).
// Median of the runs per page and width, printed as JSON. Session V27 made it; it changes no file. The build gets the site
// (B2P_PRELOAD_SITE), so index.html preloads its default run.json as a deploy built with the site does (5.7 option b).
import { execFileSync, spawn } from "node:child_process";
import { cpSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const APP = join(import.meta.dirname, "..");
const args = process.argv.slice(2);
const site = args[0];
if (!site) throw new Error("usage: node scripts/static-first-load.mjs <site folder> [--port N] [--runs N]");
const opt = (name, dflt) => { const i = args.indexOf(name); return i < 0 ? dflt : Number(args[i + 1]); };
const port = opt("--port", 4418);
const RUNS = opt("--runs", 5);
const P = JSON.parse(readFileSync(join(APP, "perf-budget.json"), "utf8")).profile;
const bills = JSON.parse(readFileSync(join(site, "bills.json"), "utf8")).bills;
const RUN = bills[0].run_id;

const out = mkdtempSync(join(tmpdir(), "b2p-first-load-"));
const vite = join(APP, "node_modules/vite/bin/vite.js");
execFileSync(process.execPath, [vite, "build", "--mode", "static", "--outDir", join(out, "dist"), "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "inherit", env: { ...process.env, B2P_PRELOAD_SITE: site } });
cpSync(site, join(out, "dist", "data"), { recursive: true });
const srv = spawn(process.execPath, [vite, "preview", "--outDir", join(out, "dist"), "--host", "127.0.0.1", "--port", String(port), "--strictPort"], { cwd: APP, stdio: "ignore" });
const base = `http://127.0.0.1:${port}`;
for (let i = 0; i < 100; i++) {
  try { if ((await fetch(`${base}/data/publish.json`)).ok) break; } catch { /* not up yet */ }
  await new Promise((r) => setTimeout(r, 200));
}

const short = RUN.slice(0, 8);
const PAGES = { home: "/", results: `/fl/published/${short}?run_hash=${RUN}`, why: `/fl/published/${short}/why?run_hash=${RUN}`, compare: `/fl/published/${short}/compare?run_hash=${RUN}` };
const WIDTHS = { "1440x900": [{ width: 1440, height: 900 }, false], "390x844": [{ width: 390, height: 844 }, true] };

async function once(browser, path, vp, mobile) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  let bytes = 0;
  cdp.on("Network.loadingFinished", (e) => { bytes += e.encodedDataLength; });
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: P.cpuSlowdown });
  await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: P.network.latencyMs, downloadThroughput: P.network.downloadBytesPerSec, uploadThroughput: P.network.uploadBytesPerSec });
  await page.addInitScript(() => {
    window.__m = { lcp: 0, el: "", fcp: 0, tasks: [] };
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__m = { ...window.__m, lcp: e.startTime, el: e.element ? `${e.element.tagName.toLowerCase()} ${(e.element.textContent ?? "").slice(0, 40)}` : e.url }; }).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) if (e.name === "first-contentful-paint") window.__m.fcp = e.startTime; }).observe({ type: "paint", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__m.tasks.push([e.startTime, e.duration]); }).observe({ type: "longtask", buffered: true });
  });
  await page.goto(`${base}${path}`, { waitUntil: "load" });
  await page.waitForTimeout(3000);
  const m = await page.evaluate(() => window.__m);
  await ctx.close();
  const tbt = m.tasks.filter(([s]) => s >= m.fcp).reduce((n, [, d]) => n + Math.max(0, d - 50), 0);
  return { lcp: Math.round(m.lcp), fcp: Math.round(m.fcp), tbt: Math.round(tbt), bytes, el: m.el };
}

const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];
const browser = await chromium.launch();
const result = { profile: `CPU ${P.cpuSlowdown}x, ${P.network.name} (latency ${P.network.latencyMs} ms, ${P.network.downloadBytesPerSec} B/s down), cache off, cold context, median of ${RUNS}`, target: "D-4.12: first load <= 2 s (perf-budget.json caps.firstLoadMs 2000, checked as LCP)", run: RUN, pages: {} };
try {
  for (const [name, path] of Object.entries(PAGES)) {
    for (const [w, [vp, mobile]] of Object.entries(WIDTHS)) {
      const runs = [];
      for (let i = 0; i < RUNS; i++) runs.push(await once(browser, path, vp, mobile));
      result.pages[`${name} ${w}`] = { lcpMs: median(runs.map((r) => r.lcp)), fcpMs: median(runs.map((r) => r.fcp)), tbtMs: median(runs.map((r) => r.tbt)), transferBytes: median(runs.map((r) => r.bytes)), lcpRunsMs: runs.map((r) => r.lcp), lcpElement: runs[0].el };
    }
  }
} finally {
  await browser.close();
  srv.kill();
}
console.log(JSON.stringify(result, null, 1));
