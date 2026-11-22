// The D1/M1 landing cards' states without a frame (RUNBOOK-v3 section 5.0, F2 owns D1 landing cards): a mocked pending load, a
// mocked empty load and a failed load (a missing file for the static adapter) on the production build. Session F2 made it (WP1).
// The FixtureSource loads each synthetic run as its own chunk, so the route of that chunk is held, replaced or answered 404 here.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { APP_DIR } from "./static-routes";

const RUN_DIR = join(APP_DIR, "src", "fixtures", "synthetic", "public");
const bill = JSON.parse(readFileSync(join(RUN_DIR, "bill.json"), "utf8")) as { latest_run_of_bill: string };
const run = JSON.parse(readFileSync(join(RUN_DIR, `run.${bill.latest_run_of_bill}.json`), "utf8")) as { answers: { figures: Array<Record<string, unknown>> }; places: unknown[] };
const CHUNK = `**/assets/run.${bill.latest_run_of_bill}*.js`;

async function heading(page: Page) {
  return page.getByRole("heading", { level: 1, name: /From a state housing bill|What would this bill change/ });
}

test("pending: the landing cards stay busy with no number until the run loads", async ({ page }) => {
  await page.route(CHUNK, () => new Promise(() => {}));
  await page.goto("/");
  await expect(page.locator("[data-page-state='pending'][aria-busy='true']")).toBeVisible();
  await expect(await heading(page)).toHaveCount(0);
  expect(await page.locator("[data-page-state='pending']").innerText()).not.toMatch(/\d/);
});

test("failed: a missing run file renders the refusal page, never a partial page", async ({ page }) => {
  await page.route(CHUNK, (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
  await expect(await heading(page)).toHaveCount(0);
});

test("empty: a run with no benchmark Figures and no places shows the not-computed card (vocab), no bars", async ({ page }, info) => {
  const empty = { ...run, places: [], answers: { ...run.answers, figures: run.answers.figures.filter((f) => f.source_status !== "benchmark") } };
  await page.route(CHUNK, (r) => r.fulfill({ contentType: "text/javascript", body: `export default ${JSON.stringify(empty)};` }));
  await page.goto("/");
  await expect(await heading(page)).toBeVisible();
  if (info.project.name.startsWith("desktop")) {
    const card = page.locator("article", { hasText: "How does the bill compare with the five benchmark policies?" });
    await expect(card.getByText("not computed")).toBeVisible();
    await expect(card.locator("[data-range]")).toHaveCount(0);
  } else {
    const card = page.locator("article", { hasText: "Which part of the bill matters most?" });
    await expect(card.getByText("not computed")).toBeVisible();
  }
});
