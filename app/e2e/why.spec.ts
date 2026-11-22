// The "why this result" route "/fl/:bill/:run/why" (D9) on the production build (synthetic FixtureSource run). Session F3 made it
// (WP3): the D2 "Why this number" link reaches it with the run_hash kept, the DC-16 methods line and the headline Figure's cannot_say
// lines render, no drawn action is dead (D9 draws no Copy sentence, Cite this or Share; no Download CSV or Report a correction), the
// states without a frame (pending, failed, empty), and the reflow at 320 px with no page-level horizontal scroll.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { APP_DIR } from "./static-routes";

const RUN_DIR = join(APP_DIR, "src", "fixtures", "synthetic", "public");
const bill = JSON.parse(readFileSync(join(RUN_DIR, "bill.json"), "utf8")) as { latest_run_of_bill: string };
const RUN = bill.latest_run_of_bill;
type RunFile = { answers: { methods: Record<string, string>; figures: Array<Record<string, unknown>> } };
const run = JSON.parse(readFileSync(join(RUN_DIR, `run.${RUN}.json`), "utf8")) as RunFile;
const CHUNK = `**/assets/run.${RUN}*.js`;
const URL_WHY = `/fl/hb9999/9999/why?run_hash=${RUN}`;
const URL_MAP = `/fl/hb9999/9999?view=map&run_hash=${RUN}`;

const desktop = (name: string) => name.startsWith("desktop");
const serve = (page: Page, file: RunFile) => page.route(CHUNK, (r) => r.fulfill({ contentType: "text/javascript", body: `export default ${JSON.stringify(file)};` }));
const noPageScroll = (page: Page) => page.evaluate(() => (document.scrollingElement as HTMLElement).scrollWidth <= (document.scrollingElement as HTMLElement).clientWidth);
const head = run.answers.figures.find((f) => f.level === "state" && f.source_status !== "benchmark") as { cannot_say: string[] };

test("D2 'Why this number' links to the why page with the run_hash kept; one h1 and the breadcrumb ends at the page", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "the D2 answer panel link is desktop");
  await page.goto(URL_MAP);
  const link = page.getByRole("link", { name: "Why this number: clause, rule, engine" });
  await expect(link).toHaveAttribute("href", URL_WHY);
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/fl/hb9999/9999/why\\?run_hash=${RUN}$`));
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(page.locator(".rs-crumb li[aria-current='page']")).toHaveText("Why this result");
});

test("the methods line is DC-16 over the run's methods map, with no '(see provenance)' while DC-12 has not shipped", async ({ page }) => {
  await page.goto(URL_WHY);
  const line = page.locator(".wy-methods [data-src='figure:AnswersFile.methods']");
  const order = ["option_rule", "demand_ceiling", "beta_source"];
  const m = run.answers.methods;
  const slots = [...order.filter((s) => s in m), ...Object.keys(m).filter((s) => !order.includes(s))];
  await expect(line).toHaveText(`Pre-registered defaults: ${slots.map((s) => `${s} ${m[s]}`).join(", ")}`);
  await expect(page.locator(".wy-methods")).not.toContainText("see provenance");
});

test("'What this model cannot tell you' is the headline Figure's cannot_say, never template text", async ({ page }) => {
  await page.goto(URL_WHY);
  await expect(page.locator(".wy-cannot [data-src='figure:StateFigure.cannot_say']")).toHaveText(head.cannot_say);
});

test("no dead action: D9 draws no Copy sentence, Cite this, Share, Download CSV or Report a correction, and none renders", async ({ page }) => {
  await page.goto(URL_WHY);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  for (const name of ["Copy sentence", "Cite this", "Share", "Download CSV", "Download county CSV", "Report a correction", "Get the data"]) {
    await expect(page.getByText(name, { exact: true })).toHaveCount(0);
  }
  await expect(page.getByRole("status").filter({ hasText: "Copied" })).toHaveCount(0);
});

test("pending: busy, with no number, until the run loads", async ({ page }) => {
  await page.route(CHUNK, () => new Promise(() => {}));
  await page.goto(URL_WHY);
  const pending = page.locator("[aria-busy='true']").first();
  await expect(pending).toBeAttached();
  expect(await page.locator("body").innerText()).not.toMatch(/\d{2,}|synthetic/i);
  await expect(page.locator(".wy-main")).toHaveCount(0);
});

test("failed: a missing run file renders the refusal page, never a partial page", async ({ page }) => {
  await page.route(CHUNK, (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto(URL_WHY);
  await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
  await expect(page.locator(".wy-main, .wy-cannot, .wy-methods")).toHaveCount(0);
});

test("empty: the ledger is the not-computed card (vocab), with no row, method check or local codes table", async ({ page }) => {
  await page.goto(URL_WHY);
  await expect(page.locator(".wy-ledger [data-page-state='empty']")).toHaveText("Clause ledger: not computed");
  await expect(page.locator(".wy-ledger [role='row']")).toHaveCount(0);
  await expect(page.locator(".wy-checks, .wy-local")).toHaveCount(0);
});

test("an empty cannot_say list is refused by the V09 validator (minItems 1): the refusal page, never a page without its caveats", async ({ page }) => {
  await serve(page, { ...run, answers: { ...run.answers, figures: run.answers.figures.map((f) => ({ ...f, cannot_say: [] })) } });
  await page.goto(URL_WHY);
  await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
  await expect(page.locator(".wy-main")).toHaveCount(0);
});

test("reflow: no page-level horizontal scroll at 320 px, the methods line still readable", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(URL_WHY);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await noPageScroll(page)).toBe(true);
  await expect(page.locator(".wy-methods [data-src='figure:AnswersFile.methods']")).toBeVisible();
});
