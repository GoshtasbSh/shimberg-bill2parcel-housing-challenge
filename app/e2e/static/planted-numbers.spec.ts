// Checker S3 (Session V27): the judged static build shows the published numbers exactly as run.json holds them, proven on a planted run
// whose state and county medians, p10 and p90 are all nonzero (the engine's synthetic sample gives zero bands). The planted site is a
// whole consistent site (publish.json lists the sha256 of each file it serves), routed under data/; it is never a tamper. Planted values.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

type Fig = { level: string; county_fips?: string; median: number; p10: number; p90: number };
const answers = JSON.parse(readFileSync(new URL("../../src/gate/fixtures/answers.valid.synthetic.json", import.meta.url), "utf8")) as {
  run_hash: string; schema_version: string; methods_ref: string; methods: Record<string, string>; figures: Fig[];
};
const H = answers.run_hash;
const RUN = {
  run_hash: H, methods_ref: answers.methods_ref, methods: { [answers.methods_ref]: answers.methods }, figures: answers.figures,
  variants_run: [], method_deltas: [], fit_notes: [], schema_version: answers.schema_version,
  places: [{ kind: "county", fips: "12001", name: "Example County A (synthetic)" }, { kind: "county", fips: "12003", name: "Example County B (synthetic)" }],
  run: { run_hash: H, run_id: "planted-run", lock_sha: null, seed: 7, engine_version: "0.0.0" },
};
const bytes = (v: unknown): Buffer => Buffer.from(JSON.stringify(v));
const runBytes = bytes(RUN);
const SITE: Record<string, Buffer> = {
  "publish.json": bytes({ site_version: 1, k: 5, runs: [{ project_id: "p", run_id: H, files: { "run.json": createHash("sha256").update(runBytes).digest("hex") } }] }),
  "bills.json": bytes({ bills: [{ project_id: "p", title: "Planted bill (test data)", label: "planted", run_id: H }] }),
  [`runs/${H}/run.json`]: runBytes,
};
/** The pages print "about" numbers (src/pages/results/data.ts about(): two significant figures from 100 up, grouped). Restated here, not
 *  imported, so a change of that rule shows as a failure here rather than moving both sides; the CSV check below is exact. */
const about = (n: number): string => {
  const a = Math.abs(n);
  if (a < 100) return Math.round(n).toLocaleString("en-US");
  const p = 10 ** (Math.floor(Math.log10(a)) - 1);
  return (Math.round(n / p) * p).toLocaleString("en-US");
};

async function serve(page: Page): Promise<void> {
  await page.route("**/data/**", (route) => {
    const body = SITE[new URL(route.request().url()).pathname.replace(/^\/data\//, "")];
    return body ? route.fulfill({ status: 200, contentType: "application/json", body }) : route.fulfill({ status: 404, body: "" });
  });
}

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
}

test("the planted figures are nonzero (else this check proves nothing)", () => {
  for (const f of answers.figures) for (const v of [f.median, f.p10, f.p90]) expect(v).not.toBe(0);
});

const phone = (name: string): boolean => name.startsWith("static-phone");

test("results: the statewide median and 8 in 10 range shown equal run.json's state Figure", async ({ page }, info) => {
  await serve(page);
  await page.goto(`/fl/published/${H.slice(0, 8)}?run_hash=${H}`);
  await settle(page);
  const state = answers.figures.find((f) => f.level === "state");
  if (!state) throw new Error("no state Figure");
  const [m, lo, hi] = [state.median, state.p10, state.p90].map(about);
  const line = phone(info.project.name)
    ? `median of about ${m} over five years; ${lo} to ${hi} in 8 of 10 futures.`
    : `median of about ${m} over five years. In 8 of 10 simulated futures, between about ${lo} and ${hi}.`;
  await expect(page.getByText(line).first()).toBeVisible();
  await expect(page.getByText(/FIXTURE/)).toHaveCount(0);
});

test("county page: the county median and range shown equal run.json's county Figure, and the CSV holds them exactly", async ({ page }, info) => {
  await serve(page);
  await page.goto(`/fl/published/${H.slice(0, 8)}?geo=county:12003&run_hash=${H}`);
  await settle(page);
  const county = answers.figures.find((f) => f.level === "county" && f.county_fips === "12003");
  if (!county) throw new Error("no county Figure");
  const [m, lo, hi] = [county.median, county.p10, county.p90].map(about);
  const line = phone(info.project.name)
    ? `About ${m} more homes over five years; ${lo} to ${hi} in 8 of 10 futures.`
    : `About ${m} more homes permitted over five years; in 8 of 10 futures between ${lo} and ${hi}.`;
  await expect(page.getByText(line).first()).toBeVisible();
  test.skip(!info.project.name.startsWith("static-desktop"), "the CSV button check runs once, on desktop");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download county CSV" }).click();
  const csv = readFileSync((await (await download).path()) ?? "", "utf8").split("\r\n");
  const diff = csv.find((l) => l.includes(",difference,"));
  expect(diff?.split(",").slice(3, 6)).toEqual([county.median, county.p10, county.p90].map(String));
});
