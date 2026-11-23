// The D-3.9 outcome-literal gate (worklist row 14): no outcome number is typed into the app. (A, CI) The tracked user-facing source
// (app/src non-test .ts/.tsx, app/src/content, app/index.html) and the built production dist (HTML and JS strings) hold no outcome
// literal: a signed count ("+31,000"), a count of homes, units or lots ("5,900 homes"), a "14k-58k" range or an "N% probability". Every
// outcome number comes from a run's data JSON, which is never scanned (it holds real numbers by design). A narrow allowlist names each
// exempt string with its file and reason. (B, local) The design HTML mock outcomes (docs/design/*.html, the private design pack) are
// listed and asserted absent from the dist; it skips with its reason when docs/design is absent (clean checkout, CI). Session V31 made it.
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { ALLOW, findOutcomeLiterals, scanFiles, sourceText } from "../scripts/outcome-literals.mjs";

const APP = join(__dirname, "..");
const REPO = join(APP, "..");
const DESIGN = process.env.B2P_DESIGN_DIR ?? join(REPO, "docs", "design");

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

describe("the outcome-literal scanner", () => {
  it("turns red on a planted outcome literal of each kind", () => {
    for (const planted of ["the bill adds +31,000 homes", "Miami-Dade +5,900", "5,900 extra homes authorized", "interval 14k–58k", "68% probability of profit", "−1,200 units"]) {
      expect(findOutcomeLiterals(planted).length, planted).toBeGreaterThan(0);
    }
  });
  it("does not trip on a real run value in data JSON, on templates, years or method wording", () => {
    // A run file holds numbers as JSON numbers; the app formats them at run time, so the raw data never reads as a typed literal.
    expect(findOutcomeLiterals('{"median": 31000, "p10": 14000, "p90": 58000, "g_positive_share": 0.68, "homes_5y": 5900}')).toEqual([]);
    for (const ok of ["in 8 of 10 simulated futures", "`+${fmt(n)} homes`", "between 2020 and 2025", "1,024 draws", "s.166.04151(7)(a)1.", "40 percent of the units"]) {
      expect(findOutcomeLiterals(ok), ok).toEqual([]);
    }
  });
  it("reads strings and JSX text, not comments", () => {
    const dir = mkdtempSync(join(tmpdir(), "b2p-src-"));
    const f = join(dir, "x.tsx");
    writeFileSync(f, '// a comment: about -1,700 homes\nexport const A = <p>adds +31,000 homes</p>;\n');
    const found = findOutcomeLiterals(sourceText(f)).map((h: { text: string }) => h.text);
    expect(found).toContain("+31,000"); // the JSX text is read
    expect(found.some((t: string) => t.includes("1,700"))).toBe(false); // the comment is not
  });
  it("never scans a run's data JSON", () => {
    expect(scanFiles(APP).some((f: string) => f.endsWith(".json"))).toBe(false);
  });
  it("every allowlist entry names an exact string, a file that holds it, and a reason", () => {
    for (const a of ALLOW) {
      expect(a.text.length).toBeGreaterThan(0);
      expect(a.reason.length).toBeGreaterThan(10);
      expect(readFileSync(join(REPO, a.file), "utf8")).toContain(a.text);
    }
  });
});

describe("(A) the tracked app source and the production dist hold no outcome literal", () => {
  it("app source", () => {
    const hits = scanFiles(APP).flatMap((f: string) => findOutcomeLiterals(f.endsWith(".html") ? readFileSync(f, "utf8") : sourceText(f), relative(REPO, f)));
    expect(hits).toEqual([]);
  });

  let dist = "";
  beforeAll(() => {
    const out = mkdtempSync(join(tmpdir(), "b2p-outcome-"));
    execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--outDir", out, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe" });
    dist = walk(out).filter((f) => /\.(html|js)$/.test(f)).map((f) => readFileSync(f, "utf8")).join("\n");
  }, 300_000);
  it("production dist", () => {
    expect(dist.length).toBeGreaterThan(1000);
    expect(findOutcomeLiterals(dist, "dist")).toEqual([]);
  });

  // (B) local extra, the private design pack.
  it.skipIf(!existsSync(DESIGN))(`design HTML mock outcomes are absent from the dist${existsSync(DESIGN) ? "" : " (skipped: docs/design is absent, a clean checkout or CI; restore the design pack to run it)"}`, () => {
    const mocks = [...new Set(readdirSync(DESIGN).filter((n) => n.endsWith(".html")).flatMap((n) => findOutcomeLiterals(readFileSync(join(DESIGN, n), "utf8").replace(/<[^>]+>/g, " "), undefined, { allow: false }).map((h: { text: string }) => h.text)))];
    expect(mocks.length, "the design pack holds mock outcomes to look for").toBeGreaterThan(0);
    expect(mocks.filter((m) => dist.includes(m))).toEqual([]);
  });
});
