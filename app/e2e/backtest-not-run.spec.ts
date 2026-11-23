// The backtest-state rule on the production build (LEAD DECISION 2026-11-16): the synthetic public run has no backtest (pooled gate false,
// every county backtest_pass null), so no public route claims "backtest not passed"; the home and results pages say it has not run yet.
// Session V30 made it; the rule is app/src/data/backtest.ts, unit-tested there with a failed backtest too.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { APP_DIR, fillPath, staticPaths } from "./static-routes";

const bill = JSON.parse(readFileSync(join(APP_DIR, "src", "fixtures", "synthetic", "public", "bill.json"), "utf8")) as { latest_run_of_bill: string };
const group = (name: string) => join(APP_DIR, "src", "routes", "public", `${name}.tsx`);
const paths = [...new Set([...staticPaths(), ...staticPaths(group("results")), ...staticPaths(group("compare"))])];
const NOT_RUN = /backtest held for the sealed statewide read/i; // V23 (lead decision 4): the stamp says why it has not run

for (const path of paths) {
  test(`${path}: no "backtest not passed" claim for a run with no backtest`, async ({ page }) => {
    await page.goto(fillPath(path, bill.latest_run_of_bill));
    await page.waitForLoadState("networkidle");
    await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
    const text = await page.evaluate(() => document.body.innerText);
    expect(text).not.toMatch(/backtest not passed/i);
    expect(text).not.toMatch(/\d+ of \d+ counties passed/i);
    if (path === "/" || path === "/fl/:bill/:run") expect(text).toMatch(NOT_RUN);
  });
}
