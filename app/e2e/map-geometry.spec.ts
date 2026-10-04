// Geometry checks for the Florida map in /gallery against the accepted prototype: all 67 counties inside the container and viewport, four callouts, Map/List control, same aspect and position.
// Session 09; the prototype is opened from docs/design by file URL so the reference numbers are measured, never typed in.
import { existsSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

// docs/design is gitignored, so it is absent on a fresh clone and in CI; prototype-relative checks skip there, as in visual.spec.ts.
// B2P_PROTOTYPE_FILE overrides the path (point it at a missing file to rehearse the CI case).
const PROTOTYPE_PATH = resolve(process.cwd(), process.env.B2P_PROTOTYPE_FILE ?? "../docs/design/3-projects.html");
const HAS_PROTOTYPE = existsSync(PROTOTYPE_PATH);
const PROTOTYPE = pathToFileURL(PROTOTYPE_PATH).href;
const NO_PROTOTYPE = "the accepted prototype (docs/design/3-projects.html, gitignored) is not present, so prototype-relative checks are skipped";
if (!HAS_PROTOTYPE) console.log(`map-geometry: ${NO_PROTOTYPE}`);
type Box = { x: number; y: number; w: number; h: number };
type Geometry = { container: Box; counties: Box[]; union: Box; pills: Box[] };

async function measure(page: Page, svgSelector: string, pillSelector: string): Promise<Geometry> {
  await page.evaluate(() => document.fonts.ready);
  return page.evaluate(([svgSel, pillSel]) => {
    const rect = (r: DOMRect) => ({ x: r.left, y: r.top, w: r.width, h: r.height });
    const svg = document.querySelector(svgSel) as SVGElement;
    const c = (svg.parentElement as HTMLElement).getBoundingClientRect();
    const counties = [...svg.querySelectorAll("path[data-fips]")].map((p) => p.getBoundingClientRect());
    const l = Math.min(...counties.map((r) => r.left)), t = Math.min(...counties.map((r) => r.top));
    const r = Math.max(...counties.map((b) => b.right)), b = Math.max(...counties.map((x) => x.bottom));
    const pills = [...svg.querySelectorAll(pillSel)].map((p) => rect(p.getBoundingClientRect()));
    return { container: rect(c), counties: counties.map(rect), union: { x: l, y: t, w: r - l, h: b - t }, pills };
  }, [svgSelector, pillSelector]);
}

test("the 67 counties, four callouts and Map/List control fit the container and viewport", async ({ page }) => {
  const phone = (page.viewportSize()?.width ?? 0) <= 480;
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { level: 1, name: "Gallery" })).toBeVisible();
  const gallery = await measure(page, "svg.flmap", "[data-callout-pill]");

  const inside = (b: Box, c: Box): boolean => b.x >= c.x - 0.5 && b.y >= c.y - 0.5 && b.x + b.w <= c.x + c.w + 0.5 && b.y + b.h <= c.y + c.h + 0.5;
  expect(gallery.counties).toHaveLength(67);
  for (const b of gallery.counties) expect(inside(b, gallery.container)).toBe(true);
  if (phone) for (const b of gallery.counties) expect(b.x >= 0 && b.x + b.w <= 390).toBe(true);
  expect(gallery.pills).toHaveLength(4);
  for (const b of gallery.pills) expect(inside(b, gallery.container)).toBe(true);

  if (!phone) {
    const seg = page.getByTestId("g-view-seg");
    await seg.scrollIntoViewIfNeeded();
    await expect(seg).toBeVisible();
    const s = await seg.boundingBox();
    const c = (await page.locator("svg.flmap").first().evaluate((el) => (el.parentElement as HTMLElement).getBoundingClientRect().toJSON())) as { right: number; bottom: number };
    expect(Math.abs(c.right - (s!.x + s!.width) - 16)).toBeLessThanOrEqual(2);
    expect(Math.abs(c.bottom - (s!.y + s!.height) - 16)).toBeLessThanOrEqual(2);
  }

});

test("the county union has the prototype's aspect and position", async ({ page }) => {
  test.skip(!HAS_PROTOTYPE, NO_PROTOTYPE);
  const phone = (page.viewportSize()?.width ?? 0) <= 480;
  const tolerance = phone ? 4 : 6;
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { level: 1, name: "Gallery" })).toBeVisible();
  const gallery = await measure(page, "svg.flmap", "[data-callout-pill]");
  await page.goto(PROTOTYPE, { waitUntil: "load" });
  const proto = await measure(page, "#s-overview svg.flmap", "g[transform*='scale']");
  expect(Math.abs(gallery.union.w / gallery.union.h / (proto.union.w / proto.union.h) - 1)).toBeLessThan(0.02);
  const rel = (g: Geometry) => ({ x: g.union.x - g.container.x, y: g.union.y - g.container.y });
  expect(Math.abs(rel(gallery).x - rel(proto).x)).toBeLessThanOrEqual(tolerance);
  expect(Math.abs(rel(gallery).y - rel(proto).y)).toBeLessThanOrEqual(tolerance);
});


type BarGeometry = { bar: Box; card: Box; ticks: { text: string; box: Box }[]; n: Box | null };

async function measureBar(page: Page, barSel: string, cardSel: string): Promise<BarGeometry> {
  return page.evaluate(([b, c]) => {
    const rect = (r: DOMRect) => ({ x: r.left, y: r.top, w: r.width, h: r.height });
    const bar = document.querySelector(b) as HTMLElement;
    const card = document.querySelector(c) as HTMLElement;
    const ticks = [...bar.querySelectorAll("span")].map((s) => ({ text: (s.textContent ?? "").trim(), box: rect(s.getBoundingClientRect()) }));
    const n = bar.querySelector("svg");
    return { bar: rect(bar.getBoundingClientRect()), card: rect(card.getBoundingClientRect()), ticks, n: n ? rect(n.getBoundingClientRect()) : null };
  }, [barSel, cardSel]);
}

test("the scale bar and north arrow are complete and clear of the impact card", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) <= 480, "the prototype hides the scale bar on phones");
  await page.goto("/gallery");
  await expect(page.getByTestId("scale-bar")).toBeVisible();
  const g = await measureBar(page, "[data-testid='scale-bar']", ".g-impact");
  expect(g.ticks.map((t) => t.text)).toEqual(["0", "50", "100", "200 Miles"]);
  expect(g.n).not.toBeNull();
  expect(g.bar.x).toBeGreaterThanOrEqual(g.card.x + g.card.w);
});

test("the scale bar is the size of the prototype's", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) <= 480, "the prototype hides the scale bar on phones");
  test.skip(!HAS_PROTOTYPE, NO_PROTOTYPE);
  await page.goto("/gallery");
  await expect(page.getByTestId("scale-bar")).toBeVisible();
  const g = await measureBar(page, "[data-testid='scale-bar']", ".g-impact");
  await page.goto(PROTOTYPE, { waitUntil: "load" });
  const p = await measureBar(page, "#s-overview .scale", "#s-overview .impact");
  expect(Math.abs(g.bar.w - p.bar.w)).toBeLessThanOrEqual(6);
  expect(Math.abs(g.bar.x - p.bar.x)).toBeLessThanOrEqual(6);
  const gl = g.ticks[3].box.x + g.ticks[3].box.w, pl = p.ticks[3].box.x + p.ticks[3].box.w;
  expect(Math.abs(pl - p.bar.x - (gl - g.bar.x))).toBeLessThanOrEqual(6);
});


test("on phones the map carries no scale bar, so nothing collides at the lower left", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) > 480, "phone only");
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { level: 1, name: "Gallery" })).toBeVisible();
  await expect(page.getByTestId("scale-bar")).toBeHidden();
});
