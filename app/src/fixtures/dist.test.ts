// The dist fixture-grep and tree-shaking tests (RUNBOOK-v3 section 5.0 fixture privacy): the production build holds no design-fixture
// data value, no ?figma-state hook and no data-figma-gate rule, while the figma build does (so the test can see them at all).
// Session F1 made it (WP3). The design-value part skips with a notice when app/src/fixtures/design-v2/ is absent (clean checkout, CI).
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { findLeaks } from "../../scripts/fixture-grep.mjs";

const APP = join(__dirname, "..", "..");
const DESIGN = join(__dirname, "design-v2");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? files(p) : [p];
  });
}
function build(mode: string): { js: string; css: string; all: string } {
  const out = mkdtempSync(join(tmpdir(), `b2p-dist-${mode}-`));
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", mode, "--outDir", out, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe" });
  const text = (ext: RegExp) => files(out).filter((f) => ext.test(f)).map((f) => readFileSync(f, "utf8")).join("\n");
  return { js: text(/\.js$/), css: text(/\.css$/), all: text(/\.(js|css|html|json|svg|txt)$/) };
}
function designValues(): string[] {
  const dirs = [DESIGN, join(DESIGN, "workbench")].filter(existsSync);
  const vals: string[] = [];
  for (const d of dirs) for (const f of readdirSync(d).filter((n) => n.endsWith(".json"))) {
    const j = JSON.parse(readFileSync(join(d, f), "utf8"));
    if (Array.isArray(j)) vals.push(...j.map((e: { value: string }) => e.value));
    else vals.push(...(j.data ?? []).map((e: { value: string }) => e.value));
  }
  return vals;
}

let prod: ReturnType<typeof build>;
let figma: ReturnType<typeof build>;
beforeAll(() => {
  prod = build("production");
  figma = build("figma");
}, 180_000);

describe("production dist", () => {
  it("has no ?figma-state hook (grep -c figma-state = 0) and the figma build has it", () => {
    expect(prod.all.split("figma-state").length - 1).toBe(0);
    expect(figma.js).toContain("figma-state");
  });
  it("has no data-figma-gate selector in its CSS or JS; only the figma build carries the banner rule", () => {
    expect(prod.css).not.toContain("data-figma-gate");
    expect(prod.all).not.toContain("data-figma-gate");
    expect(figma.all).toContain("[data-figma-gate] .fixture-banner{display:none}");
  });
  it("contains no design-fixture data value", (ctx) => {
    const values = designValues();
    if (values.length === 0) {
      console.warn("dist fixture-grep: app/src/fixtures/design-v2/ absent (run pnpm fixtures:design with the design pack); skipped");
      ctx.skip();
    }
    const leaks = findLeaks(prod.all, values);
    if (leaks.length) console.warn(`dist fixture-grep leaks: ${JSON.stringify(leaks)}`);
    expect(leaks).toEqual([]);
    // Sensitivity: the figma build does load the design fixture, so the same grep finds values there.
    expect(findLeaks(figma.all, values).length).toBeGreaterThan(0);
  });
});

describe("fixture grep rules", () => {
  const bundle = 'const a="Download the county file";const b=[1,2,3,12001,2025];const t="Made-up page title";const n="0 to 70 homes";';
  it("is red on a planted data value and a planted string", () => {
    expect(findLeaks(bundle, ["0 to 70 homes"])).toEqual(["0 to 70 homes"]);
    expect(findLeaks(`${bundle}const p="planted run 4242";`, ["planted run 4242"])).toEqual(["planted run 4242"]);
    expect(findLeaks('x="\\u201cquoted clause\\u201d"', ["“quoted clause”"])).toEqual(["“quoted clause”"]);
  });
  it("skips values under 4 characters and matches bare numbers as whole tokens only", () => {
    expect(findLeaks(bundle, ["70", "T", "1"])).toEqual([]);
    expect(findLeaks(bundle, ["2001"])).toEqual([]);
    expect(findLeaks(bundle, ["12001"])).toEqual(["12001"]);
  });
  it("leaves static copy alone when no data value is planted", () => {
    expect(findLeaks(bundle, ["about 410", "run 0001"])).toEqual([]);
  });
});
