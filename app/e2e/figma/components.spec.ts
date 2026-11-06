// Component gate (RUNBOOK-v3 F1 WP2 uses it): each component in components.json is screenshotted on its gallery route and compared
// with its page-04 PNG with the check 1 thresholds, in both themes. A size mismatch fails with both sizes. Session F1 made it (WP3).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { diffImages, PASS } from "./lib/checks.ts";
import { FIGMA_DIR, PACK, packPresent, REPORT, THEMES } from "./lib/pack.ts";
import { markHtml } from "./lib/render.ts";

type Comp = { name: string; png: string; selector: string; route: string };
const reg = JSON.parse(readFileSync(join(FIGMA_DIR, "components.json"), "utf8")) as { components: Comp[] };

for (const c of reg.components) for (const theme of THEMES) {
  test(`component ${c.name} ${theme}`, async ({ browser }) => {
    const png = join(PACK, c.png.replace("{theme}", theme));
    test.skip(!packPresent(), "figma-diff: docs/design/figma-v2/ absent; component gate skipped");
    test.skip(!c.selector, `component ${c.name}: selector pending (WP2 builds it); not a pass`);
    test.skip(!existsSync(png), `component ${c.name}: no ${theme} PNG in the pack`);
    const ctx = await browser.newContext({ deviceScaleFactor: 1, reducedMotion: "reduce", colorScheme: theme });
    await ctx.addInitScript(markHtml, { "data-figma-gate": "", "data-theme": theme });
    const page = await ctx.newPage();
    await page.goto(c.route);
    await page.evaluate(() => document.fonts.ready);
    const el = page.locator(c.selector.replaceAll("{theme}", theme)).first();
    // The page-04 PNGs are transparent outside the component: clear every ancestor background so the screenshot is too (WP2).
    await el.evaluate((node) => {
      for (let n = node.parentElement; n; n = n.parentElement) n.style.setProperty("background", "transparent", "important");
    });
    // Clip at the element box rounded to whole pixels: a gallery specimen can sit at a fractional page offset, where an element
    // screenshot would grow by one row. The rounded box size must still equal the PNG size (checked by diffImages).
    await el.scrollIntoViewIfNeeded();
    // Snap the specimen to the device-pixel grid: text and SVG paint at subpixel offsets, the Figma PNG starts on a whole pixel.
    await el.evaluate((node) => {
      const r = node.getBoundingClientRect();
      node.style.transform = `translate(${Math.round(r.left) - r.left}px, ${Math.round(r.top) - r.top}px)`;
    });
    const b = await el.boundingBox();
    if (!b) throw new Error(`component ${c.name}: specimen not rendered`);
    const clip = { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) };
    const actual = await page.screenshot({ clip, animations: "disabled", caret: "hide", omitBackground: true });
    await ctx.close();
    const d = diffImages(readFileSync(png), actual, [], []);
    // Evidence for the component gate table: the render, the diff and a one-line JSON result per component and theme (WP2).
    const out = join(REPORT, "components");
    mkdirSync(out, { recursive: true });
    writeFileSync(join(out, `${c.name}-${theme}-actual.png`), actual);
    if (d.diffPng) writeFileSync(join(out, `${c.name}-${theme}-diff.png`), d.diffPng);
    writeFileSync(join(out, `${c.name}-${theme}.json`), JSON.stringify({ name: c.name, theme, pct: d.pct, sizeError: d.sizeError, pass: !d.sizeError && d.pct <= PASS.framePct }));
    expect(d.sizeError, `component ${c.name} ${theme}`).toBeNull();
    expect(d.pct).toBeLessThanOrEqual(PASS.framePct);
  });
}
