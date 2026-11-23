// The judge walk's route check (tools/judge_walk.sh): every public route of the static judged site, served by the walk itself, answers
// 200 and shows exactly one non-empty h1 once loading ends, with no page error. Session F7 made it at the project lead's request
// (2026-11-22). The walk copies this file into the fresh clone, so it checks any ref, even one that predates it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

const site = process.env.JUDGE_WALK_SITE ?? "";
const bills = JSON.parse(readFileSync(join(site, "bills.json"), "utf8")) as { bills: Array<{ run_id: string }> };
const run = JSON.parse(readFileSync(join(site, "runs", bills.bills[0].run_id, "run.json"), "utf8")) as { places: Array<{ fips: string }> };
const RUN = bills.bills[0].run_id;
const q = `run_hash=${RUN}`;
const base = `/fl/published/${RUN.slice(0, 8)}`;

/** Every public route of the static build (app/src/routes/public, App.tsx), filled from the published run; workbench routes are not in
 * the static build and /gallery is the internal kit page, so neither is walked. The last one is the catch-all page. */
export const ROUTES: string[] = [
  "/",
  "/how-it-works",
  `${base}?${q}`,
  `${base}?geo=county:${run.places[0].fips}&${q}`,
  `${base}/why?${q}`,
  `${base}/compare?${q}`,
  `${base}/rules?${q}`,
  `${base}/note?${q}`,
  `${base}/reproduce?${q}`,
  `/ut/published/${RUN.slice(0, 8)}?${q}`,
  "/no-such-page",
];

for (const route of ROUTES) {
  test(`route ${route.split("?")[0]}${route.includes("geo=") ? " (county)" : ""}`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const started = Date.now();
    const res = await page.goto(route);
    expect(res?.status()).toBe(200);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
    const h1 = page.getByRole("heading", { level: 1 });
    await expect(h1).toHaveCount(1);
    const text = (await h1.innerText()).trim();
    expect(text.length).toBeGreaterThan(0);
    expect(errors).toEqual([]);
    console.log(`walk route ${route} ${Date.now() - started} ms h1="${text}"`);
  });
}
