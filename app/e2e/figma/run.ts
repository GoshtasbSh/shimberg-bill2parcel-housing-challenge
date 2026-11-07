// `pnpm e2e:figma` and `make figma-diff`: the FIGMA PIXEL GATE runner. It skips with a notice when docs/design/figma-v2/ is absent
// (FIGMA_REQUIRED=1 makes that an error), prints the session id and the built-frame scope, runs the Playwright "gate" project on the figma
// build, then prints the per-frame table and writes the HTML report to app/e2e/figma/report/ (gitignored). Session F1 made it (WP3).
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { APP, loadScope, packPresent, REPORT } from "./lib/pack.ts";
import { writeReport, type FrameResult } from "./lib/report.ts";

const required = process.env.FIGMA_REQUIRED === "1";
if (!packPresent()) {
  if (required) {
    console.error("figma-diff: design pack missing");
    process.exit(1);
  }
  console.log("figma-diff: docs/design/figma-v2/ absent (design pack is private); pixel gate skipped");
  process.exit(0);
}

const scope = loadScope();
console.log(`figma-diff: id ${scope.id ?? "(none)"}${process.env.FIGMA_ALL === "1" ? " (FIGMA_ALL)" : ""}`);
for (const e of scope.entries) if (e.state !== "check") console.log(`  skip ${e.slug.padEnd(18)} ${e.note}`);
for (const e of scope.entries) if (e.state === "check") console.log(`  check ${e.slug}${e.masks.length ? ` (masks: ${e.masks.join(", ")})` : ""}`);
if (scope.errors.length) {
  for (const err of scope.errors) console.error(err);
  process.exit(1);
}

rmSync(join(REPORT, "results"), { recursive: true, force: true });
mkdirSync(REPORT, { recursive: true });
const pw = spawnSync("pnpm", ["exec", "playwright", "test", "-c", "playwright.figma.config.ts", "--project=gate", ...process.argv.slice(2)], { cwd: APP, stdio: "inherit", env: process.env });

const dir = join(REPORT, "results");
const results: FrameResult[] = existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => JSON.parse(readFileSync(join(dir, f), "utf8")) as FrameResult) : [];
results.sort((a, b) => `${a.slug}${a.theme}`.localeCompare(`${b.slug}${b.theme}`));
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "  n/a" : `${v.toFixed(2)}%`);
console.log(`\nfigma-diff per-frame table (id ${scope.id ?? "(none)"})`);
console.log("frame              theme  diff %   worst region %            geometry misses  coverage  result");
for (const r of results) {
  const worst = r.worstRegion ? `${pct(r.worstRegion.pct)} ${r.worstRegion.name.slice(0, 16)}` : "n/a";
  const geo = r.geometryMisses.length + r.unmatched.length + r.unknownKeys.length;
  console.log(`${r.slug.padEnd(18)} ${r.theme.padEnd(6)} ${pct(r.diffPct).padStart(7)}  ${worst.padEnd(25)} ${String(geo).padStart(15)}  ${`${r.coverage.matched}/${r.coverage.required}`.padStart(8)}  ${r.pass ? "green" : `RED${r.sizeError ? ` (${r.sizeError})` : ""}`}`);
}
writeFileSync(join(REPORT, "index.html"), writeReport(scope, results));
console.log(`figma-diff: HTML report app/e2e/figma/report/index.html`);
const red = results.filter((r) => !r.pass).length;
process.exit(pw.status !== 0 || red > 0 ? 1 : 0);
