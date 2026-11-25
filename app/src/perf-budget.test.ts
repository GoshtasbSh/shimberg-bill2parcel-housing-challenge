// The ARCH-18 byte check on a fresh production build against app/perf-budget.json (interim, pre-V28): first-route JS gzip bytes under
// the 90 KB cap, and CSS gzip and shipped Inter woff2 bytes no larger than the recorded measurement. Session F1 made it (WP2); F3 run 9
// added the check that the Georgia/Alabama context geometry never reaches the first route.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { measureDist } from "../scripts/perf-bytes.mjs";
import { context } from "./map/flContextData";

const APP = join(__dirname, "..");
const budget = JSON.parse(readFileSync(join(APP, "perf-budget.json"), "utf8"));
let m: ReturnType<typeof measureDist>;
let ms: ReturnType<typeof measureDist> & { dir: string };
let out = "";

// one production build per mode: "production" (the live app) and "static" (the judged static site, V27)
function build(mode: string): string {
  const dir = mkdtempSync(join(tmpdir(), `b2p-perf-${mode}-`));
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", mode, "--outDir", dir, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe", env: { ...process.env, NODE_ENV: "production" } });
  return dir;
}

beforeAll(() => {
  out = build("production");
  m = measureDist(out);
  const sdir = build("static");
  ms = { ...measureDist(sdir), dir: sdir };
}, 300_000);

describe("perf budget (ARCH-18, interim pre-V28)", () => {
  it("is labelled interim and records a measurement", () => {
    expect(budget._about).toMatch(/^interim, pre-V28; V28 WP2 adopts or replaces it as the ARCH-18 committed budget/);
    expect(budget.measured?.machine).toMatch(/cloud machine|this machine/);
  });
  it("first-route JS is at most 90 KB gzip (ARCH-18 cap)", () => {
    expect(budget.caps.firstRouteJsGzipBytes).toBe(90 * 1024);
    expect(m.firstRouteJs.files.length).toBeGreaterThan(0);
    expect(m.firstRouteJs.gzipBytes).toBeLessThanOrEqual(budget.caps.firstRouteJsGzipBytes);
  });
  it("the static site's first-route JS is at most 90 KB gzip too (ARCH-18 cap, V27)", () => {
    expect(ms.firstRouteJs.files.length).toBeGreaterThan(0);
    expect(ms.firstRouteJs.gzipBytes).toBeLessThanOrEqual(budget.caps.firstRouteJsGzipBytes);
  });
  it("the lazy pages' marks and the lazy validator runtime are not in the first-route JS (V27)", () => {
    for (const [dir, mm] of [[out, m], [ms.dir, ms]] as const) {
      const first = mm.firstRouteJs.files.map((f) => readFileSync(join(dir, f), "utf8")).join("\n");
      expect(first).toContain("brand-mark"); // the probe is real: Brand is first-route (team lead 2026-11-25: the logo mark)
      for (const probe of ["seal-disc", "tierchip", "srcmark", ">=55296&&"]) expect(first).not.toContain(probe);
    }
  });
  it("both builds keep the modulepreload polyfill in the entry (lead 2026-11-22: old Safari and Firefox must not fetch chunks serially)", () => {
    for (const [dir, mm] of [[out, m], [ms.dir, ms]] as const) {
      const entry = readFileSync(join(dir, "index.html"), "utf8").match(/<script type="module"[^>]*src="\/?(assets\/[^"]+\.js)"/)?.[1];
      expect(entry && mm.firstRouteJs.files).toContain(entry);
      expect(readFileSync(join(dir, entry as string), "utf8")).toMatch(/supports\(["'`]modulepreload["'`]\)/);
    }
  });
  it("the gallery is not in the first-route JS (lazy route)", () => {
    expect(m.firstRouteJs.files.some((f) => /Gallery/.test(f))).toBe(false);
  });
  it("the context band geometry (flContextData) is not in the first-route JS (lazy CountyMap chunk only)", () => {
    const first = m.firstRouteJs.files.map((f) => readFileSync(join(out, f), "utf8")).join("\n");
    const all = readdirSync(join(out, "assets")).filter((f) => f.endsWith(".js")).map((f) => readFileSync(join(out, "assets", f), "utf8")).join("\n");
    for (const c of context) {
      const probe = c.d.slice(0, 40);
      expect(all).toContain(probe); // the probe is real: the build ships the geometry somewhere
      expect(first).not.toContain(probe);
    }
  });
  it("CSS and Inter bytes do not grow past the recorded measurement", () => {
    expect(m.css.gzipBytes).toBeLessThanOrEqual(budget.measured.cssGzipBytes + 64);
    expect(m.fonts.interWoff2Bytes).toBeLessThanOrEqual(budget.measured.fonts.interWoff2Bytes);
  });
  it("preloads exactly one font: the Inter latin wght file (decision D1)", () => {
    expect(m.fonts.preloaded).toHaveLength(1);
    expect(m.fonts.preloaded[0]).toMatch(/inter-latin-wght-normal-.*\.woff2$/);
  });
  it("LCP median under the recorded profile is within the D-4.12 first-load cap", () => {
    for (const v of Object.values(budget.measured.lcpGallery) as Array<{ medianMs: number }>) expect(v.medianMs).toBeLessThanOrEqual(budget.caps.firstLoadMs);
  });
});
