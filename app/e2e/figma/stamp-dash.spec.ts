// Dashed-stamp check (proxy, illustrative, not-backtested, both themes): renders each gallery specimen and measures its top row and left
// column against the page-04 PNG: dash count, period and first dash centre per side, and every Figma gap pixel must be opaque fill.
// Session F1 made it (dashed-stamp fix run); it reads the truth from the PNGs, so a fixed "3 2" dasharray or an inset fill goes red.
// F1 resume 4 adds the stamp icon offset check (Figma 9.25, 8.25; Chromium snaps the inline SVG box to whole pixels).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { PNG } from "pngjs";
import { expect, test } from "@playwright/test";
import { captureSpecimen } from "./lib/capture.ts";
import { PACK, packPresent, THEMES } from "./lib/pack.ts";
import { markHtml } from "./lib/render.ts";

type Img = { w: number; h: number; d: Buffer };
type Fit = { n: number; period: number; first: number };

const rgb = (im: Img, x: number, y: number) => { const i = (y * im.w + x) * 4; return [im.d[i], im.d[i + 1], im.d[i + 2], im.d[i + 3]]; };
const sum = (c: number[]) => c[0] + c[1] + c[2];

/** Dash runs on a line of pixels: coverage 0 (fill) to 1 (stroke), sub-pixel edges from the partial end pixels; centres fitted linearly. */
function fitLine(cov: number[], off: number): Fit {
  const runs: Array<[number, number]> = [];
  for (let i = 0; i < cov.length; ) {
    if (cov[i] < 0.03) { i++; continue; }
    let j = i;
    while (j + 1 < cov.length && cov[j + 1] >= 0.03 && !(cov[j] < 0.97 && j > i)) j++;
    runs.push(j === i ? [i + off, i + off + cov[i]] : [i + (1 - cov[i]) + off, j + cov[j] + off]);
    i = j + 1;
  }
  const c = runs.slice(1, -1).map(([s, e]) => (s + e) / 2); // the end runs are clipped by the corner window
  const n = c.length;
  if (n < 2) return { n: runs.length, period: 0, first: 0 };
  let sx = 0, sy = 0, sxx = 0, sxy = 0;
  c.forEach((y, x) => { sx += x; sy += y; sxx += x * x; sxy += x * y; });
  const period = (n * sxy - sx * sy) / (n * sxx - sx * sx);
  return { n: runs.length, period, first: (sy - period * sx) / n - period };
}

/** Top row (y 0) and left column (x 0) of a stamp image, coverage against the truth's stroke and fill colours. */
function sides(im: Img, stroke: number, fill: number): { top: Fit; left: Fit } {
  const cov = (x: number, y: number) => Math.max(0, Math.min(1, (fill - sum(rgb(im, x, y))) / (fill - stroke)));
  return {
    top: fitLine(Array.from({ length: im.w - 10 }, (_, i) => cov(i + 5, 0)), 5),
    left: fitLine(Array.from({ length: im.h - 11 }, (_, i) => cov(0, i + 5)), 5),
  };
}

for (const kind of ["not-backtested", "proxy", "illustrative"]) for (const theme of THEMES) {
  test(`dashed stamp ${kind} ${theme}: whole dashes per side and fill under the gaps`, async ({ browser }) => {
    const png = join(PACK, `components/stamp--kind-${kind}-${theme}.png`);
    test.skip(!packPresent() || !existsSync(png), "design pack absent (private); dashed-stamp check skipped");
    const ctx = await browser.newContext({ deviceScaleFactor: 1, reducedMotion: "reduce", colorScheme: theme });
    await ctx.addInitScript(markHtml, { "data-figma-gate": "", "data-theme": theme });
    const page = await ctx.newPage();
    await page.goto("/gallery");
    await page.evaluate(() => document.fonts.ready);
    const el = page.locator(`[data-spec="stamp--kind-${kind}"][data-spec-theme="${theme}"]`).first();
    await el.evaluate((node) => { for (let n = node.parentElement; n; n = n.parentElement) n.style.setProperty("background", "transparent", "important"); });
    // Pin the stamp to the Figma box: the packaged Inter sets the label about 0.8% narrower (a known, separate text-width gap), and one
    // page-06 instance is 30.625 px tall (proxy dark: bottom row alpha 160); the dash fit depends on the side lengths, so this check
    // isolates it from both. The height is read from the PNG's half-covered bottom row.
    const tp = PNG.sync.read(readFileSync(png));
    const box = { w: tp.width, h: tp.height - 1 + tp.data[((tp.height - 1) * tp.width + (tp.width >> 1)) * 4 + 3] / 255 };
    await el.evaluate((node, b) => { Object.assign((node.querySelector(".stamp") as HTMLElement).style, { width: `${b.w}px`, height: `${b.h}px` }); }, box);
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    // Lift the specimen to a whole-pixel fixed position: a transform snap of a specimen laid out at a fractional x (the dark column sits
    // at x.625) still paints its SVG edge a fraction of a pixel off, which would bias the sub-pixel dash fit. Everything else is hidden, so
    // nothing under the specimen can fill a transparent gap pixel.
    await el.evaluate((node) => {
      document.body.style.visibility = "hidden";
      Object.assign(node.style, { position: "fixed", left: "0px", top: "0px", zIndex: "9999", margin: "0", visibility: "visible" });
    });
    const b = await el.boundingBox();
    if (!b) throw new Error(`stamp ${kind}: specimen not rendered`);
    const shot = await page.screenshot({ clip: { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) }, animations: "disabled", caret: "hide", omitBackground: true });
    await ctx.close();
    const t = PNG.sync.read(readFileSync(png));
    const a = PNG.sync.read(shot);
    const truth: Img = { w: t.width, h: t.height, d: t.data };
    const got: Img = { w: a.width, h: a.height, d: a.data };
    expect(`${got.w}x${got.h}`, "render size").toBe(`${truth.w}x${truth.h}`);
    const fill = rgb(truth, 3, 15);
    const want = sides(truth, sum(rgb(truth, 0, 5)), sum(fill));
    const have = sides(got, sum(rgb(got, 0, 5)), sum(rgb(got, 3, 15)));
    for (const s of ["top", "left"] as const) {
      expect(have[s].n, `${s} dash count`).toBe(want[s].n);
      // The left column fits only 3 inner dashes after three corners of Chromium's arc approximation, so it gets 0.05 px (top 0.03).
      expect(Math.abs(have[s].period - want[s].period), `${s} period ${have[s].period} vs Figma ${want[s].period}`).toBeLessThanOrEqual(s === "top" ? 0.03 : 0.05);
      expect(Math.abs(have[s].first - want[s].first), `${s} first dash centre ${have[s].first} vs Figma ${want[s].first}`).toBeLessThanOrEqual(0.15);
    }
    // Every top-row pixel that is pure fill in Figma (a dash gap reaching the outer edge) must be opaque fill in the build too (24 levels
    // allow a dash edge 0.1 px into the pixel; the old inset fill left these pixels at alpha 128).
    const bad: string[] = [];
    for (let x = 5; x < truth.w - 5; x++) {
      const tp = rgb(truth, x, 0);
      if (tp[3] !== 255 || Math.abs(sum(tp) - sum(fill)) > 3) continue;
      const gp = rgb(got, x, 0);
      if (gp[3] !== 255 || Math.max(...[0, 1, 2].map((i) => Math.abs(gp[i] - fill[i]))) > 24) bad.push(`x=${x} rgba ${gp.join(",")}`);
    }
    expect(bad.slice(0, 5), `${bad.length} gap pixels not opaque fill`).toEqual([]);
  });
}

// F1 resume 4: the stamp icon sits at the Figma offset (9.25, 8.25) inside the stamp. Chromium snaps an inline SVG box to whole pixels, so
// an icon laid out at 9.25 paints at 9 (ink centroid 15.50 against Figma's 15.88 on passed dark). The check compares the ink centroid of
// the icon window (difference from the stamp fill) on the capture and on the page-04 PNG; it is red at 0.25 px or more off.
const KINDS = ["not-passed", "passed", "not-backtested", "estimate", "proxy", "illustrative"];
const centroid = (im: Img): [number, number] => {
  const bg = rgb(im, 5, 15);
  let s = 0, sx = 0, sy = 0;
  for (let y = 6; y < 25; y++) for (let x = 7; x < 26; x++) { const c = rgb(im, x, y); const d = Math.abs(c[0] - bg[0]) + Math.abs(c[1] - bg[1]) + Math.abs(c[2] - bg[2]); s += d; sx += d * x; sy += d * y; }
  return [sx / s, sy / s];
};
for (const kind of KINDS) for (const theme of THEMES) {
  test(`stamp ${kind} ${theme}: icon at the Figma offset 9.25, 8.25 (ink centroid within 0.12 px)`, async ({ browser }) => {
    const png = join(PACK, `components/stamp--kind-${kind}-${theme}.png`);
    test.skip(!packPresent() || !existsSync(png), "design pack absent (private); stamp icon check skipped");
    const name = `stamp--kind-${kind}`;
    const { actual } = await captureSpecimen(browser, { name, png: "", route: "/gallery", selector: `[data-spec="${name}"][data-spec-theme="{theme}"]` }, theme);
    const t = PNG.sync.read(readFileSync(png)), a = PNG.sync.read(actual);
    const [fx, fy] = centroid({ w: t.width, h: t.height, d: t.data }), [bx, by] = centroid({ w: a.width, h: a.height, d: a.data });
    expect(Math.max(Math.abs(bx - fx), Math.abs(by - fy)), `icon centroid ${bx.toFixed(3)},${by.toFixed(3)} vs Figma ${fx.toFixed(3)},${fy.toFixed(3)}`).toBeLessThan(0.12);
  });
}
