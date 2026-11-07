// The dist fixture-grep and tree-shaking tests (RUNBOOK-v3 section 5.0 fixture privacy): the production build holds no design-fixture
// data value, no ?figma-state hook and no data-figma-gate rule, while the figma build does (so the test can see them at all).
// Session F1 made it (WP3). The design-value part skips with a notice when app/src/fixtures/design-v2/ is absent (clean checkout, CI).
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { findLeaks, loadCountyNames, stripLayoutValues } from "../../scripts/fixture-grep.mjs";

const APP = join(__dirname, "..", "..");
const DESIGN = join(__dirname, "design-v2");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? files(p) : [p];
  });
}
function build(mode: string): { js: string; css: string; all: string; other: string } {
  const out = mkdtempSync(join(tmpdir(), `b2p-dist-${mode}-`));
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", mode, "--outDir", out, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe" });
  const text = (ext: RegExp) => files(out).filter((f) => ext.test(f)).map((f) => readFileSync(f, "utf8")).join("\n");
  return { js: text(/\.js$/), css: text(/\.css$/), all: text(/\.(js|css|html|json|svg|txt)$/), other: text(/\.(html|json|svg|txt)$/) };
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
  it("has no scoped-bill figma state (decision D7) and the figma build has it", () => {
    expect(prod.all.split("scoped-bill").length - 1).toBe(0);
    expect(figma.js).toContain("scoped-bill");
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
    // D3: decimals and percentages are grepped; sizing declarations (width:100%, line-height:1.25) are layout, not data, and are dropped first.
    const hay = [stripLayoutValues(prod.css, "css"), stripLayoutValues(prod.js, "js"), stripLayoutValues(prod.other, "js")].join("\n");
    const leaks = findLeaks(hay, values);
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

describe("fixture grep rules (team lead decision D3, 2026-11-02)", () => {
  const shipped = 'const k={scale:1.25,share:"0.50",cap:"100%"};const c="Alachua";const d="Gotham";';
  it("greps every value of 4 characters or more, decimals and percentages included (planted 1.25 is red)", () => {
    expect(findLeaks(shipped, ["1.25"])).toEqual(["1.25"]);
    expect(findLeaks(shipped, ["0.50", "100%"])).toEqual(["0.50", "100%"]);
    // Whole-token only for numbers: 1.25 inside 11.250 is not a leak.
    expect(findLeaks("x=11.250", ["1.25"])).toEqual([]);
    // Under 4 characters stays skipped.
    expect(findLeaks("x=2.5;y=7", ["2.5", "7"])).toEqual([]);
  });
  it("exempts a value only when it equals a county name read from the shipped map data file", () => {
    const names = loadCountyNames();
    expect(names.size).toBe(67);
    expect(names.has("Alachua")).toBe(true);
    expect(findLeaks(shipped, ["Alachua"])).toEqual([]);
    expect(findLeaks(shipped, ["Gotham"])).toEqual(["Gotham"]);
    expect(findLeaks('const x="Alachua County"', ["Alachua County"])).toEqual(["Alachua County"]);
  });
  it("reads the county names at run time (a map file without Alachua makes Alachua red)", () => {
    const dir = mkdtempSync(join(tmpdir(), "b2p-map-"));
    const file = join(dir, "flMapData.ts");
    writeFileSync(file, 'export const counties = [{"fips":"12003","name":"Baker","d":"M0 0Z","cx":1,"cy":1}];');
    const names = loadCountyNames(file);
    expect([...names]).toEqual(["Baker"]);
    expect(findLeaks(shipped, ["Alachua"], names)).toEqual(["Alachua"]);
  });
});

describe("fixture grep haystack: CSS layout declarations (F1 resume, approved by the team lead 2026-11-02)", () => {
  it("drops numbers only inside sizing declarations (CSS and JS style objects), never a planted data value", () => {
    const css = "h1{line-height:1.25}.a{width:100%;max-width:min(480px,100%)}html{-webkit-text-size-adjust:100%}";
    expect(findLeaks(stripLayoutValues(css, "css"), ["1.25", "100%"])).toEqual([]);
    const js = 'h(`rect`,{x:`0`,width:`100%`,height:h});const s={flexBasis:`100%`,maxWidth:"100%"};';
    expect(findLeaks(stripLayoutValues(js, "js"), ["100%"])).toEqual([]);
    expect(findLeaks(stripLayoutValues("const s=`.g{width:100%;height:100%}`", "js"), ["100%"])).toEqual([]);
    const planted = 'const k={multiplier:1.25,label:"1.25",share:`100%`};const w={width:w0,note:"100%"};const v={width:1.25,y:2};';
    expect(findLeaks(stripLayoutValues(planted, "js"), ["1.25", "100%"])).toEqual(["1.25", "100%"]);
    expect(findLeaks(stripLayoutValues(".x::after{content:\"1.25\"}", "css"), ["1.25"])).toEqual(["1.25"]);
  });
});
