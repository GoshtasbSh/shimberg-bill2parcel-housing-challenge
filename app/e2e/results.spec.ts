// The Florida results route "/fl/:bill/:run" on the production build (synthetic FixtureSource run): the Map/Table toggle equals the
// ?view=table deep link, the table sorts by any column header (aria-sort, rows keep their stamp), Copy sentence / Cite this / Share
// write the clipboard client-side with one polite status, the states without a frame (pending, failed, empty), the D2b overflow test
// on a length-stress run, the BN-1 and BN-2 build notes, and the M2 build condition (the map fits the 390 px frame). Session F3 (WP1).
// WP2 (round 1) adds the county page "?geo=county:<fips>" (D3, M5) and the phone why view (M4): BN-3 (cannot_say lines, 12 px stack),
// the why sheet close and reopen, the actions not rendered outside figma mode, and the pending, failed and empty states.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { APP_DIR } from "./static-routes";

const RUN_DIR = join(APP_DIR, "src", "fixtures", "synthetic", "public");
const bill = JSON.parse(readFileSync(join(RUN_DIR, "bill.json"), "utf8")) as { latest_run_of_bill: string };
const RUN = bill.latest_run_of_bill;
type RunFile = { places: Array<Record<string, unknown>>; answers: { figures: Array<Record<string, unknown>> } };
const run = JSON.parse(readFileSync(join(RUN_DIR, `run.${RUN}.json`), "utf8")) as RunFile;
const CHUNK = `**/assets/run.${RUN}*.js`;
const URL_MAP = `/fl/hb9999/9999?view=map&run_hash=${RUN}`;
const URL_TABLE = `/fl/hb9999/9999?view=table&run_hash=${RUN}`;

const desktop = (name: string) => name.startsWith("desktop");
const serve = (page: Page, file: RunFile) => page.route(CHUNK, (r) => r.fulfill({ contentType: "text/javascript", body: `export default ${JSON.stringify(file)};` }));
const noPageScroll = (page: Page) => page.evaluate(() => (document.scrollingElement as HTMLElement).scrollWidth <= (document.scrollingElement as HTMLElement).clientWidth);

test("map view: one h1, the county map as a keyboard listbox (ARCH-20, V29 WP3b), the Map/Table switch, no Download CSV or Get the data outside figma mode", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_MAP);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByRole("listbox", { name: "Florida counties by coverage tier" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Map" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Download CSV")).toHaveCount(0);
  await expect(page.getByText("Get the data")).toHaveCount(0);
});

test("the Map/Table toggle and the ?view=table deep link render the same table", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_MAP);
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page).toHaveURL(/view=table/);
  const region = page.getByRole("region", { name: "Counties, sortable table" });
  await expect(region.locator("tbody tr").first()).toBeVisible();
  const clicked = await region.innerText();
  await page.goto(URL_TABLE);
  const deep = page.getByRole("region", { name: "Counties, sortable table" });
  await expect(deep.locator("tbody tr").first()).toBeVisible();
  expect(await deep.innerText()).toBe(clicked);
});

test("the table sorts by any header (client side, aria-sort) and every row keeps its stamp", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_TABLE);
  const rows = page.locator(".rs-table tbody tr");
  await expect(rows.first()).toBeVisible();
  const pairs = async () => rows.evaluateAll((trs) => trs.map((tr) => `${tr.getAttribute("data-fips")}|${tr.getAttribute("data-stamp")}|${tr.querySelector(".c1")?.textContent}`));
  const before = new Set(await pairs());
  for (const name of ["County", "Coverage tier", "Backtest", "Change in homes, median (8 in 10)"]) {
    const button = page.getByRole("button", { name: `sort by ${name}` });
    await button.focus();
    await page.keyboard.press("Enter");
    const th = page.locator("th", { has: button });
    await expect(th).toHaveAttribute("aria-sort", "ascending");
    await page.keyboard.press("Enter");
    await expect(th).toHaveAttribute("aria-sort", "descending");
    expect(new Set(await pairs())).toEqual(before);
  }
  await page.getByRole("button", { name: "sort by County" }).click();
  const names = await page.locator(".rs-table tbody th").allTextContents();
  expect(names).toEqual([...names].sort((a, b) => a.localeCompare(b, "en-US")));
});

test("Copy sentence, Cite this and Share write the clipboard, announce once politely and keep focus", async ({ page, context, browserName }, info) => {
  test.skip(browserName !== "chromium" || !desktop(info.project.name), "clipboard permissions are Chromium-only here; desktop layout");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(URL_MAP);
  const say = page.locator(".rs-say > p");
  await expect(say).toBeVisible();
  const copy = page.getByRole("button", { name: "Copy sentence" });
  await copy.click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(await say.textContent());
  const status = page.getByRole("status").filter({ hasText: "Copied to the clipboard" });
  await expect(status).toHaveCount(1);
  await expect(status).toHaveAttribute("aria-live", "polite");
  await expect(copy).toBeFocused();
  await page.getByRole("button", { name: "Cite this" }).click();
  const cite = await page.evaluate(() => navigator.clipboard.readText());
  expect(cite).toContain(RUN);
  expect(cite).toContain(page.url());
  await page.getByRole("button", { name: "Share" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(page.url());
  await expect(page.getByRole("status").filter({ hasText: "Copied to the clipboard" })).toHaveCount(1);
});

test("pending: the page stays busy with no number until the run loads", async ({ page }) => {
  await page.route(CHUNK, () => new Promise(() => {}));
  await page.goto(URL_MAP);
  const pending = page.locator("[data-page-state='pending'][aria-busy='true']").first();
  await expect(pending).toBeVisible();
  expect(await pending.innerText()).not.toMatch(/\d/);
});

test("failed: a missing run file renders the refusal page, never a partial page", async ({ page }) => {
  await page.route(CHUNK, (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto(URL_MAP);
  await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
  await expect(page.locator(".rs-answer, .rs-table")).toHaveCount(0);
});

test("empty: a run with no county places shows the not-computed card (vocab), no table and no number", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await serve(page, { ...run, places: run.places.filter((p) => p.kind !== "county") });
  await page.goto(URL_TABLE);
  const empty = page.locator("[data-page-state='empty']");
  await expect(empty).toHaveText("County: not computed");
  await expect(page.locator(".rs-table")).toHaveCount(0);
});

test("D2b overflow on a length-stress run: no clipping, no page h-scroll, the table scrolls in its own focusable region", async ({ page }) => {
  const long = "Very Long County Name For The Overflow Test Of The County Table, Which Must Wrap";
  const counties = run.answers.figures.filter((f) => f.level === "county");
  const stress = {
    ...run,
    places: run.places.map((p) => (p.kind === "county" ? { ...p, name: `${long} ${String(p.fips)}` } : p)),
    answers: { ...run.answers, figures: run.answers.figures.map((f) => (f.level === "county" ? { ...f, median: 987654321, p10: 123456789, p90: 1987654321 } : f)) },
  };
  expect(counties.length).toBeGreaterThan(0);
  // V28 fix (2026-11-16): run on a 6x slower CPU, as a slow phone would. The sheet handle is read only after the page settles: while
  // the run loads, the pending sheet shows data-snap="peek", and pressing the handle after the loaded full sheet replaces it collapsed
  // the table to the map (the lead's red runs on main, at load 14 and 100).
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });
  await serve(page, stress);
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(URL_TABLE);
    await expect(page.locator("[aria-busy='true']"), "the run has loaded").toHaveCount(0, { timeout: 15000 });
    if (width <= 480) {
      const handle = page.getByRole("button", { name: "Resize the answer sheet" });
      await expect(page.locator("[data-snap]")).toBeVisible();
      await expect(async () => {
        if ((await page.locator("[data-snap]").getAttribute("data-snap")) !== "full") {
          await handle.focus();
          await page.keyboard.press("Enter");
        }
        await expect(page.locator("[data-snap='full']")).toBeVisible({ timeout: 1000 });
      }).toPass();
    }
    const region = page.getByRole("region", { name: "Counties, sortable table" });
    await expect(region.locator("tbody tr").first()).toBeVisible();
    expect(await region.getAttribute("tabindex")).toBe("0");
    expect(await noPageScroll(page), `page h-scroll at ${width}`).toBe(true);
    const clipped = await page.locator(".rs-table th span, .rs-table td span").evaluateAll((els) =>
      els.filter((e) => {
        const s = getComputedStyle(e);
        return (s.overflow === "hidden" || s.overflow === "clip") && (e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1);
      }).length,
    );
    expect(clipped, `clipped text at ${width}`).toBe(0);
  }
});

test("BN-1 and BN-2: the change column has 12 px right padding; the last row has a divider and the footer sits 12 px below it", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_TABLE);
  const cell = page.locator(".rs-table tbody td.c3").first();
  await expect(cell).toBeVisible();
  expect(await cell.evaluate((e) => getComputedStyle(e).paddingRight)).toBe("12px");
  const last = page.locator(".rs-table tbody tr").last();
  expect(await last.locator("th").evaluate((e) => getComputedStyle(e).borderBottomWidth)).toBe("1px");
  const gap = await page.evaluate(() => {
    const row = document.querySelector(".rs-table tbody tr:last-child")?.getBoundingClientRect();
    const foot = document.querySelector(".rs-tfoot")?.getBoundingClientRect();
    return row && foot ? Math.round(foot.top - row.bottom) : null;
  });
  expect(gap).toBe(12);
});

test("M2 build condition: the map fits the 390 px frame, with no horizontal overflow at 390 and 320 px", async ({ page }, info) => {
  test.skip(desktop(info.project.name), "phone layout");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(URL_MAP);
  const map = page.getByRole("listbox", { name: "Florida counties by coverage tier" });
  await expect(map.locator("path").first()).toBeVisible();
  await expect.poll(async () => (await map.boundingBox()) !== null).toBe(true);
  const box = await map.boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  expect(await noPageScroll(page)).toBe(true);
  await page.setViewportSize({ width: 320, height: 844 });
  expect(await noPageScroll(page)).toBe(true);
});

test("ARCH-20 keyboard map (V29 WP3b): one tab stop, arrows move in table order with a named active county, Enter opens the county page", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_MAP);
  const map = page.getByRole("listbox", { name: "Florida counties by coverage tier" });
  await expect(map).toBeVisible();
  await map.focus();
  const order = (await map.getAttribute("aria-owns"))!.split(" ");
  expect(order.length).toBeGreaterThan(1);
  await expect(map).toHaveAttribute("aria-activedescendant", order[0]!);
  await page.keyboard.press("ArrowDown");
  await expect(map).toHaveAttribute("aria-activedescendant", order[1]!);
  await page.keyboard.press("End");
  await expect(map).toHaveAttribute("aria-activedescendant", order[order.length - 1]!);
  await page.keyboard.press("Home");
  const first = page.locator(`[id="${order[0]}"]`);
  expect(await first.getAttribute("aria-label")).toMatch(/; Tier |; /);
  await expect(page.locator("g.rs-act path")).toHaveCount(2);
  const fips = await first.getAttribute("data-fips");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`geo=county%3A${fips}`));
});

test("ARCH-20 real-data map passes axe (V29 checker BUG 2): the listbox owns only options, the scale bar is described, not owned", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_MAP);
  const map = page.getByRole("listbox", { name: "Florida counties by coverage tier" });
  await expect(map).toBeVisible();
  await map.focus();
  const axe = await new AxeBuilder({ page }).include(".rs-map").analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
  const desc = await map.getAttribute("aria-describedby");
  expect(await page.locator(`[id="${desc}"]`).innerText()).toMatch(/\d+ /);
});

test("ARCH-20 listbox follows the table sort (V29 checker LOW 3): sort by county descending, then Home is the table's first row", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_TABLE);
  const region = page.getByRole("region", { name: "Counties, sortable table" });
  await expect(region.locator("tbody tr").first()).toBeVisible();
  const sortBtn = page.getByRole("button", { name: /^sort by County$/ });
  await sortBtn.click();
  await sortBtn.click();
  const first = await region.locator("tbody tr").first().getAttribute("data-fips");
  await page.getByRole("button", { name: "Map" }).click();
  const map = page.getByRole("listbox", { name: "Florida counties by coverage tier" });
  await map.focus();
  await page.keyboard.press("Home");
  const id = await map.getAttribute("aria-activedescendant");
  expect(await page.locator(`[id="${id}"]`).getAttribute("data-fips")).toBe(first);
});

// -------------------------------------------------------------------------------------------------------------------------------
// WP2: the county page (D3, M5) and the phone why view (M4).

const URL_COUNTY = `/fl/hb9999/9999?geo=county:12001&run_hash=${RUN}`;

test("D3 county page: one h1, the Figure's cannot_say lines 12 px apart (BN-3), Download county CSV (V28), no correction or Get the data outside figma mode", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  const planted = { ...run, answers: { ...run.answers, figures: run.answers.figures.map((f) => (f.level === "county" ? { ...f, cannot_say: ["Planted line one (e2e).", "Planted line two (e2e)."] } : f)) } };
  await serve(page, planted);
  await page.goto(URL_COUNTY);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  const lines = page.locator("[data-cannot-say] p");
  await expect(lines).toHaveText(["Planted line one (e2e).", "Planted line two (e2e)."]);
  const gap = await lines.evaluateAll((ps) => ps[1].getBoundingClientRect().top - ps[0].getBoundingClientRect().bottom);
  expect(gap).toBe(12);
  // Session V28 (BN-5) built Download county CSV (a client-side CSV of the county's Figures); the other two stay unbuilt.
  await expect(page.getByRole("button", { name: "Download county CSV" })).toHaveCount(1);
  for (const t of ["Report a correction", "Get the data"]) await expect(page.getByText(t)).toHaveCount(0);
});

test("D3: the why sheet closes from its button and reopens from the figure's why control, focus stays usable", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "desktop layout");
  await page.goto(URL_COUNTY);
  await expect(page.locator("[data-cannot-say]")).toBeVisible();
  await page.getByRole("button", { name: "Close why this number" }).click();
  await expect(page.locator("[data-cannot-say]")).toHaveCount(0);
  const why = page.getByRole("button", { name: "Why this number" });
  await expect(why).toHaveAttribute("aria-expanded", "false");
  await why.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("[data-cannot-say]")).toBeVisible();
});

test("M5 county page opens the why view (M4 layout) and its close button returns to the county page", async ({ page }, info) => {
  test.skip(desktop(info.project.name), "phone layout");
  await page.goto(URL_COUNTY);
  await page.getByRole("button", { name: "Why this number" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Why this number" })).toBeVisible();
  await expect(page.locator("[data-cannot-say] p")).toHaveText(["Synthetic numbers for tests only (synthetic)."]);
  await page.getByRole("button", { name: "Close why this number" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Example County A (synthetic)" })).toBeVisible();
  expect(await noPageScroll(page)).toBe(true);
});

test("M3 to M4: the half sheet's why control opens the statewide why view with the headline Figure's cannot_say", async ({ page }, info) => {
  test.skip(desktop(info.project.name), "phone layout");
  await page.goto(URL_MAP);
  await page.locator("#rs-sheet").click({ position: { x: 200, y: 60 } });
  await page.getByRole("button", { name: "Why this number: clause, rule, engine" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Why this number" })).toBeVisible();
  await expect(page.locator("[data-cannot-say] p").first()).toBeVisible();
  await page.getByRole("button", { name: "Close why this number" }).click();
  await expect(page.locator("#rs-sheet")).toHaveAttribute("data-snap", "half");
});

test("county page states: pending is busy with no number; a missing run file refuses; a county the run lacks shows the not-computed card", async ({ page }) => {
  await page.route(CHUNK, () => new Promise(() => {}));
  await page.goto(URL_COUNTY);
  const pending = page.locator("[aria-busy='true']").first();
  await expect(pending).toBeAttached();
  expect(await page.locator("main").allInnerTexts().then((t) => t.join(" "))).not.toMatch(/\d/);
  await page.unroute(CHUNK);
  await page.route(CHUNK, (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto(URL_COUNTY);
  await expect(page.getByRole("heading", { name: "This run's data does not match this app version" })).toBeVisible();
  await expect(page.locator(".df")).toHaveCount(0);
  await page.unroute(CHUNK);
  await page.goto(`/fl/hb9999/9999?geo=county:12099&run_hash=${RUN}`);
  await expect(page.locator("[data-page-state='empty']")).toHaveText("County: not computed");
  await expect(page.locator(".df, [data-cannot-say]")).toHaveCount(0);
});
