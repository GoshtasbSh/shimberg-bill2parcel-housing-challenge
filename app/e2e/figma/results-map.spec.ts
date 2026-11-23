// The per-county class comparison that replaces the masked county interiors of the results maps (RUNBOOK-v3 section 5.0 Masks: the
// D2/M2 county-interior case). Session F3 (WP1) made it; it uses the harness libraries read-only. For every county path the build
// draws on D2 (tier map), D2c (signed example), D2-loading, and the M2/M3/M10/M16 phone maps (round 1 added d2-loading, m2, m16), it samples the build at an interior point of the V06 path,
// at least 4 px from its edge and not under a card, and the Figma PNG at the same pixel; the colours must agree (8 per channel) at a
// majority of five spread points (a lake or coast the Figma vector cuts out can hold one point). So each county keeps the class the
// frame draws even where its outline differs from the Figma vector. M2 fits the map to 390 px (build condition), so each M2 build
// point is mapped into the Figma map box (keys/m2.json) by the box ratio before the Figma pixel is read. Skips when the pack is absent.
// Run 9 adds the context band check: points inside each Georgia/Alabama context path (4 px from its edge, not under a county or card)
// must match the Figma pixel (8 per channel) at 75% of the points, and the most common Figma colour of the points must be the build's
// band colour. The Figma band also draws the neighbour county lines, which the build does not (team lead: state outlines only); at the
// phone scale (0.3) their antialiased edges touch up to about 20% of the points (gate run 9, 2026-11-09). Run 10 adds the class check of
// the component:map-florida-counties specimen (behind its masks) and plants: a wrong county fill under a round-3 edge mask, and on the specimen.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { PNG } from "pngjs";
import { specimenViewport } from "./lib/checks.ts";
import { loadKeys, loadRoutes, PACK, packPresent, pngPath, THEMES, type RouteSpec } from "./lib/pack.ts";
import { markHtml, openFrame, runActions } from "./lib/render.ts";

const FRAMES = ["d2", "d2c", "d2-loading", "m2", "m3", "m10", "m16"] as const;
/** Frames whose build map box differs from the Figma map box (the M2 fit): build pixels map into the Figma box by ratio. */
const FITTED: Record<string, string> = { m2: "m2/Map[0]/Map/Florida counties[0]" };
const TOL = 8;
const present = packPresent();
const routes = present ? loadRoutes() : new Map<string, RouteSpec>();

type Pt = { x: number; y: number };
/** Interior sample points of every county path under `scope` (at least 4 px from its edge, not under another element), page pixels. */
async function countyPoints(page: Page, scope: string): Promise<Array<{ fips: string; pts: Pt[] }>> {
  return page.evaluate((sel) => {
    const out: Array<{ fips: string; pts: Array<{ x: number; y: number }> }> = [];
    for (const p of Array.from(document.querySelectorAll<SVGPathElement>(`${sel} path[data-fips]`))) {
      const svg = p.ownerSVGElement as SVGSVGElement;
      const m = p.getScreenCTM();
      if (!m) continue;
      const r = p.getBoundingClientRect();
      const inside = (x: number, y: number): boolean => {
        const pt = svg.createSVGPoint();
        pt.x = x;
        pt.y = y;
        const local = pt.matrixTransform(m.inverse());
        if (!p.isPointInFill(local)) return false;
        const hit = document.elementFromPoint(x, y);
        return hit === p;
      };
      const all: Array<{ x: number; y: number }> = [];
      for (let y = r.top + 4; y < r.bottom - 4; y += 3) {
        for (let x = r.left + 4; x < r.right - 4; x += 3) {
          if ([[0, 0], [4, 0], [-4, 0], [0, 4], [0, -4]].every(([dx, dy]) => inside(x + dx, y + dy))) all.push({ x: Math.round(x + window.scrollX), y: Math.round(y + window.scrollY) });
        }
      }
      const pts = all.length <= 5 ? all : [0, 1, 2, 3, 4].map((i) => all[Math.floor(((i + 0.5) * all.length) / 5)]);
      if (pts.length) out.push({ fips: p.dataset.fips as string, pts });
    }
    return out;
  }, scope);
}
/** Counties whose build colour differs from the Figma pixel (8 per channel) at a majority of their points. */
function classMisses(points: Array<{ fips: string; pts: Pt[] }>, shot: PNG, want: PNG, toFigma: (p: Pt) => Pt, toShot: (p: Pt) => Pt = (p) => p): string[] {
  const at = (img: PNG, x: number, y: number) => {
    const i = (img.width * y + x) * 4;
    return [img.data[i], img.data[i + 1], img.data[i + 2]];
  };
  return points.flatMap((c) => {
    const pts = c.pts.map((p) => ({ b: toShot(p), f: toFigma(p) })).filter(({ b, f }) => f.x >= 0 && f.y >= 0 && f.x < want.width && f.y < want.height && b.x >= 0 && b.y >= 0 && b.x < shot.width && b.y < shot.height);
    const bad = pts.filter(({ b, f }) => at(shot, b.x, b.y).some((v, i) => Math.abs(v - at(want, f.x, f.y)[i]) > TOL));
    if (bad.length * 2 < pts.length) return [];
    const { b, f } = bad[0];
    return [`c${c.fips}: ${bad.length} of ${pts.length} points differ, e.g. ${b.x},${b.y}: build ${at(shot, b.x, b.y).join(",")} Figma ${f.x},${f.y} ${at(want, f.x, f.y).join(",")}`];
  });
}

/** The class check of one frame and theme; `plant` changes the page first (the planted red tests). */
async function frameClassMisses(browser: Browser, slug: string, theme: "light" | "dark", plant?: (page: Page) => Promise<void>): Promise<{ misses: string[]; points: number }> {
  const route = routes.get(slug) as RouteSpec;
  const { ctx, page } = await openFrame(browser, route, { theme });
  try {
    await runActions(page, route);
    await page.locator(`[data-figma-key="${route.ready_key}"]`).first().waitFor({ timeout: 15_000 });
    await page.locator("svg.rs-map path[data-fips]").first().waitFor({ timeout: 15_000 });
    if (plant) await plant(page);
    const points = await countyPoints(page, "svg.rs-map");
    // Build point -> Figma pixel: identity, or (M2) the ratio of the Figma map box to the build map box.
    const fit = FITTED[slug];
    let toFigma = (p: Pt) => p;
    if (fit) {
      const fb = loadKeys(slug)[fit][theme === "light" ? "light_box" : "dark_box"];
      const bb = await page.evaluate(() => {
        const r = (document.querySelector("svg.rs-map") as SVGSVGElement).getBoundingClientRect();
        return [r.left + window.scrollX, r.top + window.scrollY, r.width, r.height];
      });
      toFigma = (p) => ({ x: Math.round(fb[0] + ((p.x - bb[0]) * fb[2]) / bb[2]), y: Math.round(fb[1] + ((p.y - bb[1]) * fb[3]) / bb[3]) });
    }
    const shot = PNG.sync.read(await page.screenshot({ fullPage: route.screenshot.mode === "full-page", animations: "disabled", caret: "hide" }));
    const want = PNG.sync.read(readFileSync(pngPath(slug, theme)));
    return { misses: classMisses(points, shot, want, toFigma), points: points.length };
  } finally {
    await ctx.close();
  }
}

for (const slug of FRAMES) {
  for (const theme of THEMES) {
    test(`results map classes ${slug} ${theme}`, async ({ browser }) => {
      test.skip(!present, "design pack absent; per-county class check skipped");
      const { misses, points } = await frameClassMisses(browser, slug, theme);
      expect(points).toBeGreaterThan(30);
      expect(misses).toEqual([]);
    });
  }
}

// F3 run 10 (lead ruling STATUS "F3 masks round 3"): the map-edge tile masks hide edges only; a wrong county fill under one of them must
// still fail here. Plant: Lee (c12071, under the new d2 edge tiles) and Franklin (c12037) drawn with another class.
test("plant: a wrong county fill under a round-3 edge mask fails the class check (d2 light)", async ({ browser }) => {
  test.skip(!present, "design pack absent");
  const { misses } = await frameClassMisses(browser, "d2", "light", async (page) => {
    await page.evaluate(() => {
      for (const f of ["12071", "12037"]) {
        const p = document.querySelector<SVGPathElement>(`svg.rs-map path[data-fips="${f}"]`)!;
        p.setAttribute("class", p.getAttribute("class")!.replace(/tier-[123]|excluded|none/, "") + (p.classList.contains("tier-1") ? " tier-3" : " tier-1"));
      }
    });
  });
  expect(misses.map((m) => m.split(":")[0]).sort()).toEqual(["c12037", "c12071"]);
});

// F3 run 10 (lead ruling STATUS "F3 component map masks"): the per-county class check behind the component:map-florida-counties masks.
// The /gallery specimen is sampled in place; each point is compared with the page-04 (light) or page-06 instance (dark) PNG at the same
// offset from the specimen box.
async function componentClassMisses(browser: Browser, theme: "light" | "dark", plant?: (page: Page) => Promise<void>): Promise<{ misses: string[]; points: number }> {
  const png = PNG.sync.read(readFileSync(join(PACK, "components", `map-florida-counties-${theme}.png`)));
  const ctx = await browser.newContext({ deviceScaleFactor: 1, reducedMotion: "reduce", colorScheme: theme, viewport: specimenViewport(png) });
  await ctx.addInitScript(markHtml, { "data-figma-gate": "", "data-theme": theme });
  const page = await ctx.newPage();
  try {
    await page.goto("/gallery");
    const sel = `[data-spec="map-florida-counties"][data-spec-theme="${theme}"]`;
    const spec = page.locator(sel).first();
    await spec.locator("path[data-fips]").first().waitFor({ timeout: 15_000 });
    await spec.scrollIntoViewIfNeeded();
    // Session V27: the specimen sets some county tiers late (seen: a county going tier-1 -> tier-3 after the first paths render), so wait
    // until the county classes hold still for 500 ms before planting and shooting (flaky on a loaded Mac otherwise).
    await page.waitForLoadState("networkidle");
    const read = () => page.evaluate((s) => Array.from(document.querySelectorAll(`${s} path[data-fips]`)).map((p) => p.getAttribute("class")).join("|"), sel);
    for (let last = await read(), i = 0; i < 40; i++) {
      await page.waitForTimeout(500);
      const now = await read();
      if (now === last) break;
      last = now;
    }
    if (plant) await plant(page);
    const points = await countyPoints(page, sel);
    const box = await spec.evaluate((n) => { const r = n.getBoundingClientRect(); return [r.left + window.scrollX, r.top + window.scrollY]; });
    const classes = plant ? await page.evaluate((s) => Array.from(document.querySelectorAll(`${s} path[data-fips]`)).map((p) => p.getAttribute("class")).join("|"), sel) : "";
    // Session V27: shoot the specimen itself, not the full page: a full-page shot resizes the viewport and the specimen re-renders
    // during it, which put a planted class back (the plant test failed with the plant gone at the shot).
    const shot = PNG.sync.read(await spec.screenshot({ animations: "disabled", caret: "hide" }));
    if (plant) {
      const after = await page.evaluate((s) => Array.from(document.querySelectorAll(`${s} path[data-fips]`)).map((p) => p.getAttribute("class")).join("|"), sel);
      const a0 = classes.split("|"), a1 = after.split("|");
      const diff = a0.map((c, i) => (c === a1[i] ? null : `${i}: ${c} -> ${a1[i]}`)).filter(Boolean).slice(0, 4);
      expect(diff, `the plant still stands at the shot (${a0.length} -> ${a1.length} paths)`).toEqual([]);
    }
    const rel = (p: Pt) => ({ x: Math.round(p.x - box[0]), y: Math.round(p.y - box[1]) });
    return { misses: classMisses(points, shot, png, rel, rel), points: points.length };
  } finally {
    await ctx.close();
  }
}

for (const theme of THEMES) {
  test(`component map-florida-counties classes ${theme}`, async ({ browser }) => {
    test.skip(!present, "design pack absent; component class check skipped");
    const { misses, points } = await componentClassMisses(browser, theme);
    expect(points).toBeGreaterThan(30);
    expect(misses).toEqual([]);
  });
}

test("plant: a wrong tier on the component specimen fails the class check (light and dark)", async ({ browser }) => {
  test.skip(!present, "design pack absent");
  for (const theme of THEMES) {
    const { misses } = await componentClassMisses(browser, theme, async (page) => {
      await page.evaluate((t) => {
        const p = document.querySelector<SVGPathElement>(`[data-spec="map-florida-counties"][data-spec-theme="${t}"] path[data-fips="12071"]`)!;
        p.setAttribute("class", "rs-c " + (p.classList.contains("tier-1") ? "tier-2" : "tier-1"));
      }, theme);
    });
    expect(misses.map((m) => m.split(":")[0]), theme).toEqual(["c12071"]);
  }
});

/** Share of context band points that must match the Figma pixel (the rest may sit on a Figma neighbour county line). */
const BAND_SHARE = 0.75;

for (const slug of FRAMES) {
  for (const theme of THEMES) {
    test(`results map context band ${slug} ${theme}`, async ({ browser }) => {
      test.skip(!present, "design pack absent; context band check skipped");
      const route = routes.get(slug) as RouteSpec;
      const { ctx, page } = await openFrame(browser, route, { theme });
      try {
        await runActions(page, route);
        await page.locator(`[data-figma-key="${route.ready_key}"]`).first().waitFor({ timeout: 15_000 });
        await page.locator("svg.rs-map path.rs-ctx").first().waitFor({ timeout: 15_000 });
        const bands = await page.evaluate(() => {
          const out: Array<{ state: string; pts: Array<{ x: number; y: number }> }> = [];
          for (const p of Array.from(document.querySelectorAll<SVGPathElement>("svg.rs-map path.rs-ctx"))) {
            const svg = p.ownerSVGElement as SVGSVGElement;
            const m = p.getScreenCTM();
            if (!m) continue;
            const box = svg.getBoundingClientRect();
            const r = p.getBoundingClientRect();
            const inside = (x: number, y: number): boolean => {
              if (x < box.left + 1 || y < box.top + 1 || x > box.right - 1 || y > box.bottom - 1) return false;
              const pt = svg.createSVGPoint();
              pt.x = x;
              pt.y = y;
              if (!p.isPointInFill(pt.matrixTransform(m.inverse()))) return false;
              return document.elementFromPoint(x, y) === p;
            };
            const pts: Array<{ x: number; y: number }> = [];
            for (let y = r.top + 4; y < r.bottom - 4; y += 4) {
              for (let x = r.left + 4; x < r.right - 4; x += 4) {
                if ([[0, 0], [4, 0], [-4, 0], [0, 4], [0, -4]].every(([dx, dy]) => inside(x + dx, y + dy))) pts.push({ x: Math.round(x + window.scrollX), y: Math.round(y + window.scrollY) });
              }
            }
            out.push({ state: p.dataset.state as string, pts });
          }
          return out;
        });
        expect(bands.map((b) => b.state)).toEqual(["01", "13"]);
        const fit = FITTED[slug];
        let toFigma = (p: { x: number; y: number }) => p;
        if (fit) {
          const fb = loadKeys(slug)[fit][theme === "light" ? "light_box" : "dark_box"];
          const bb = await page.evaluate(() => {
            const r = (document.querySelector("svg.rs-map") as SVGSVGElement).getBoundingClientRect();
            return [r.left + window.scrollX, r.top + window.scrollY, r.width, r.height];
          });
          toFigma = (p) => ({ x: Math.round(fb[0] + ((p.x - bb[0]) * fb[2]) / bb[2]), y: Math.round(fb[1] + ((p.y - bb[1]) * fb[3]) / bb[3]) });
        }
        const shot = PNG.sync.read(await page.screenshot({ fullPage: route.screenshot.mode === "full-page", animations: "disabled", caret: "hide" }));
        const want = PNG.sync.read(readFileSync(pngPath(slug, theme)));
        const at = (img: PNG, x: number, y: number) => {
          const i = (img.width * y + x) * 4;
          return [img.data[i], img.data[i + 1], img.data[i + 2]];
        };
        const total = bands.reduce((n, b) => n + b.pts.length, 0);
        expect(total).toBeGreaterThan(20);
        const misses = bands.flatMap((b) => {
          const pts = b.pts.map((p) => ({ b: p, f: toFigma(p) })).filter(({ f }) => f.x >= 0 && f.y >= 0 && f.x < want.width && f.y < want.height);
          const bad = pts.filter(({ b: q, f }) => at(shot, q.x, q.y).some((v, i) => Math.abs(v - at(want, f.x, f.y)[i]) > TOL));
          const mode = (img: PNG, list: Array<{ x: number; y: number }>) => {
            const n = new Map<string, number>();
            for (const q of list) n.set(at(img, q.x, q.y).join(","), (n.get(at(img, q.x, q.y).join(",")) ?? 0) + 1);
            return [...n.entries()].sort((a, c) => c[1] - a[1])[0][0].split(",").map(Number);
          };
          const fm = mode(want, pts.map((p) => p.f));
          const bm = mode(shot, pts.map((p) => p.b));
          if (fm.some((v, i) => Math.abs(v - bm[i]) > TOL)) return [`state ${b.state}: band colour ${bm.join(",")} but the Figma band is ${fm.join(",")}`];
          if (bad.length <= (1 - BAND_SHARE) * pts.length) return [];
          const { b: q, f } = bad[0];
          return [`state ${b.state}: ${bad.length} of ${pts.length} points differ, e.g. ${q.x},${q.y}: build ${at(shot, q.x, q.y).join(",")} Figma ${f.x},${f.y} ${at(want, f.x, f.y).join(",")}`];
        });
        expect(misses).toEqual([]);
      } finally {
        await ctx.close();
      }
    });
  }
}
