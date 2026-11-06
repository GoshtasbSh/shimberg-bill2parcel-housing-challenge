// Component gate (RUNBOOK-v3 F1 WP2 uses it): each component in components.json is screenshotted on its gallery route and compared
// with its page-04 PNG with the check 1 thresholds, in both themes. A size mismatch fails with both sizes. Session F1 made it (WP3).
// F1 resume 3: icon-* cases may use the approved anti-aliasing allowance of allowances.json (2% cap, guarded; checks.ts componentVerdict).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { componentVerdict, validateAllowancesFile, type AaAllowance } from "./lib/checks.ts";
import { FIGMA_DIR, PACK, packPresent, REPORT, THEMES } from "./lib/pack.ts";
import { markHtml } from "./lib/render.ts";

type Comp = { name: string; png: string; selector: string; route: string };
const reg = JSON.parse(readFileSync(join(FIGMA_DIR, "components.json"), "utf8")) as { components: Comp[] };
const allow = JSON.parse(readFileSync(join(FIGMA_DIR, "allowances.json"), "utf8")) as { allowances: AaAllowance[] };
const allowErrors = validateAllowancesFile(allow);

/** Browser side: the specimen's box, its own transform, and the computed paint (colours, opacity) of it and every descendant. */
function probe(node: Element): { x: number; y: number; w: number; h: number; transform: string; paint: string[] } {
  const r = node.getBoundingClientRect();
  const paint = [node, ...node.querySelectorAll("*")].map((n) => {
    const st = getComputedStyle(n);
    return [st.color, st.backgroundColor, st.borderTopColor, st.borderRightColor, st.borderBottomColor, st.borderLeftColor, st.fill, st.stroke, st.outlineColor, st.opacity].join(" ");
  });
  return { x: r.x, y: r.y, w: r.width, h: r.height, transform: getComputedStyle(node).transform, paint };
}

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
    // Clip at the element box rounded to whole pixels; the rounded box size must still equal the PNG size (checked by diffImages).
    await el.scrollIntoViewIfNeeded();
    // Lift the specimen to a whole-pixel fixed position, as stamp-dash.spec.ts does: a transform snap of a specimen laid out at a fractional
    // x or y (dark column x.625, every row y.03125) still paints its SVG off the pixel grid. The node stays in the DOM inside its
    // [data-theme-scope] block, so tokens resolve as before; its box is pinned to the measured size, and the rest of the page is hidden so
    // nothing shows through its transparent pixels. Size and computed colours are checked unchanged against the in-flow render below.
    const pre = await el.evaluate(probe);
    const saved = await el.evaluate((node: HTMLElement, sz) => {
      const keys = ["position", "left", "top", "width", "height", "min-height", "max-width", "margin", "box-sizing", "z-index", "visibility"];
      const prior = { body: document.body.style.visibility, node: keys.map((k) => [k, node.style.getPropertyValue(k), node.style.getPropertyPriority(k)]) };
      document.body.style.visibility = "hidden";
      Object.assign(node.style, { position: "fixed", left: "0px", top: "0px", width: `${sz.w}px`, height: `${sz.h}px`, minHeight: "0", maxWidth: "none", margin: "0", boxSizing: "border-box", zIndex: "9999", visibility: "visible" });
      return prior;
    }, { w: pre.w, h: pre.h });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    // Capture geometry: the layout box must sit on whole pixels with no transform, or its SVG paint lands off the pixel grid.
    const at = await el.evaluate(probe);
    const b = await el.boundingBox();
    if (!b) throw new Error(`component ${c.name}: specimen not rendered`);
    const clip = { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), height: Math.round(b.height) };
    const actual = await page.screenshot({ clip, animations: "disabled", caret: "hide", omitBackground: true });
    await el.evaluate((node: HTMLElement, prior) => {
      document.body.style.visibility = prior.body;
      for (const [k, v, pr] of prior.node) node.style.setProperty(k, v, pr);
    }, saved);
    await ctx.close();
    expect(allowErrors, "allowances.json schema").toEqual([]);
    const d = componentVerdict(c.name, readFileSync(png), actual, allow.allowances);
    // Evidence for the component gate table: the render, the diff and a one-line JSON result per component and theme (WP2).
    const out = join(REPORT, "components");
    mkdirSync(out, { recursive: true });
    writeFileSync(join(out, `${c.name}-${theme}-actual.png`), actual);
    if (d.diffPng) writeFileSync(join(out, `${c.name}-${theme}-diff.png`), d.diffPng);
    writeFileSync(join(out, `${c.name}-${theme}.json`), JSON.stringify({ name: c.name, theme, pct: d.pct, sizeError: d.sizeError, pass: d.pass, allowance: d.allowance, guard: d.guard }));
    expect({ x: at.x, y: at.y, transform: at.transform }, `component ${c.name} ${theme}: whole-pixel layout position at capture`).toEqual({ x: Math.round(at.x), y: Math.round(at.y), transform: "none" });
    expect({ w: at.w, h: at.h }, `component ${c.name} ${theme}: specimen size unchanged by the pin`).toEqual({ w: pre.w, h: pre.h });
    expect(at.paint, `component ${c.name} ${theme}: computed colours unchanged by the pin`).toEqual(pre.paint);
    expect(d.sizeError, `component ${c.name} ${theme}`).toBeNull();
    expect({ pct: d.pct, pass: d.pass, allowance: d.allowance, guard: d.guard }, `component ${c.name} ${theme}: diff over the cap`).toMatchObject({ pass: true });
  });
}
