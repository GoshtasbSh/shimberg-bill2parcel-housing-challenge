// Simulated click test T1-T6 on the design fixture. Scripted personas read the page text and pick a status; they are not people.
// Session V10 made it (WP3); Session V31 added T6 (AMENDMENT-A2.md A2-11 Y11: the W7 parcel drawer, a lot Live Local changes, its
// clause and status; simulated, n = 6 scripted personas, no time claim). Logs go to docs/reports/v2/study-logs/ only when STUDY_EXPORT=1, so a plain test run leaves no files.
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { optionsFor, type Task } from "../../src/study/model.ts";

const OUT = join(import.meta.dirname, "..", "..", "..", "docs", "reports", "v2", "study-logs");
const PERSONAS = [
  { id: "P1", name: "House staffer", width: 1280, why: true },
  { id: "P2", name: "Housing agency analyst", width: 1280, why: false },
  { id: "P3", name: "Rural planning director", width: 390, why: true },
  { id: "P4", name: "Small infill builder", width: 390, why: false },
  { id: "P5", name: "Affordability advocate", width: 1280, why: true },
  { id: "P6", name: "Judge alone", width: 390, why: false },
] as const;

/** What a reader does: take the status label printed on the answer itself, else a status label on the page, else say "don't know". */
async function read(page: Page, task: Task): Promise<string> {
  const options = optionsFor(task);
  const marker = page.locator(`[data-study-answer^="${task}:"]`).first();
  const near = ((await marker.innerText().catch(() => "")) + " " + (await marker.locator("xpath=ancestor::*[position()<=2]").first().innerText().catch(() => ""))).toLowerCase();
  const own = options.filter((o) => near.includes(o.label.toLowerCase()));
  if (own.length === 1) return own[0].id;
  const body = (await page.locator("main").first().innerText()).toLowerCase();
  const seen = options.filter((o) => body.includes(o.label.toLowerCase()));
  return seen.length === 1 ? seen[0].id : "unknown";
}

async function finish(page: Page, task: Task): Promise<void> {
  const study = page.getByRole("region", { name: "Click study" });
  const marker = page.locator(`[data-study-answer^="${task}:"]`).first();
  // A participant who cannot find the answer gives up and says "don't know"; the log then has no answer event for the task.
  const found = await marker.waitFor({ state: "attached", timeout: 4000 }).then(() => true, () => false);
  if (found) {
    await marker.scrollIntoViewIfNeeded();
    await expect.poll(async () => await page.evaluate((t) => (sessionStorage.getItem("b2p.study.v1") ?? "").includes(`"type":"answer","task":"${t}"`), task)).toBe(true);
  }
  const choice = found ? await read(page, task) : "unknown";
  await study.getByRole("button", { name: "State answer status" }).click();
  await study.getByLabel("Answer status").selectOption(choice);
  await study.getByRole("button", { name: "Record answer" }).click();
}

for (const p of PERSONAS) {
  test(`simulated ${p.id} ${p.name} at ${p.width}px`, async ({ page }) => {
    test.setTimeout(120_000); // six tasks in one session (V31 added T6)
    await page.setViewportSize({ width: p.width, height: 844 });
    const study = page.getByRole("region", { name: "Click study" });
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/?study=1");
    // T1: home -> builder card -> answer.
    await study.getByRole("button", { name: "Start task" }).click();
    await page.getByRole("region", { name: "Builder response" }).getByRole("link", { name: "Open the answer and the map" }).click();
    await finish(page, "T1");
    // T2: same page, grey counties.
    await study.getByRole("button", { name: "Start task" }).click();
    await finish(page, "T2");
    // T3: the Why link, then the clause behind the number.
    await study.getByRole("button", { name: "Start task" }).click();
    const why = page.getByRole("link", { name: /^why\b/i }).first();
    if (await why.count() === 0) await page.getByRole("button", { name: /^why\b/i }).first().click();
    if (await why.count() > 0) await why.click();
    await finish(page, "T3");
    // T4: back to the questions page, district card.
    await study.getByRole("button", { name: "Start task" }).click();
    await page.goto("/");
    await finish(page, "T4");
    // T5: workbench review (the fixture has no link from the public pages; the participant is given the address).
    await study.getByRole("button", { name: "Start task" }).click();
    await page.goto("/workbench/projects/design");
    await finish(page, "T5");
    // T6: the parcel lookup (the participant is given the address); the design drawer opens on a lot, and its PROXY change row is the answer.
    await study.getByRole("button", { name: "Start task" }).click();
    await page.goto("/workbench/projects/design/parcels");
    await finish(page, "T6");
    expect(await page.evaluate(() => (sessionStorage.getItem("b2p.study.v1") ?? "").includes('"type":"response","task":"T6","choice":"proxy"')), "T6 answered PROXY").toBe(true);
    expect(errors).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(p.width);
    if (process.env.STUDY_EXPORT === "1") {
      await mkdir(OUT, { recursive: true });
      const download = page.waitForEvent("download");
      await study.getByRole("button", { name: "Export log" }).click();
      await (await download).saveAs(join(OUT, `sim-${p.id}.json`));
    }
  });
}
