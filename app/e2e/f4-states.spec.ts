// Session F4. No-frame states on the production routes with synthetic run chunks only.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { APP_DIR, fillPath } from "./static-routes";

const fixtures = join(APP_DIR, "src", "fixtures", "synthetic", "public");
const { latest_run_of_bill: hash } = JSON.parse(readFileSync(join(fixtures, "bill.json"), "utf8")) as { latest_run_of_bill: string };
const run = JSON.parse(readFileSync(join(fixtures, `run.${hash}.json`), "utf8")) as {
  answers: { figures: unknown[] };
  places: unknown[];
  rules: unknown[];
};
const chunk = `**/assets/run.${hash}*.js`;
const empty = { ...run, places: [], rules: [], answers: { ...run.answers, figures: [] } };

for (const [path, heading, emptyText] of [
  ["compare", /Compare scenarios/, "not computed"],
  ["rules", /Rules from the bill/, "NOT FOUND"],
  ["note", /Housing Impact Note/, "NOT FOUND"],
] as const) {
  test.describe(`F4 ${path} no-frame states`, () => {
    const href = fillPath(`/fl/:bill/:run/${path}`, hash);

    test("pending stays busy without a number", async ({ page }) => {
      await page.route(chunk, () => new Promise(() => {}));
      await page.goto(href);
      const pending = page.locator("[data-page-state='pending'][aria-busy='true']");
      await expect(pending).toBeVisible();
      expect(await pending.innerText()).not.toMatch(/\d/);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toHaveCount(0);
    });

    test("a missing fixture file refuses the page", async ({ page }) => {
      await page.route(chunk, (route) => route.fulfill({ status: 404, body: "" }));
      await page.goto(href);
      await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
      await expect(page.getByRole("heading", { level: 1, name: heading })).toHaveCount(0);
    });

    test("an empty unit uses vocabulary copy", async ({ page }) => {
      await page.route(chunk, (route) => route.fulfill({
        contentType: "text/javascript",
        body: `export default ${JSON.stringify(empty)};`,
      }));
      await page.goto(href);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
      await expect(page.getByText(emptyText, { exact: true })).toBeVisible();
    });
  });
}
