// Component gate (RUNBOOK-v3 F1 WP2 uses it): each component in components.json is screenshotted on its gallery route and compared
// with its page-04 PNG with the check 1 thresholds, in both themes. A size mismatch fails with both sizes. Session F1 made it (WP3).
// F1 resume 3: icon-* cases use the approved anti-aliasing allowance of allowances.json (2% cap, guarded; checks.ts componentVerdict).
// F1 resume 4 (team lead rulings of 2026-11-06): the icon guard runs on every icon case (1); text is gated by geometry, each run within its
// recorded delta and at its Figma size and weight, and the pixel diff masks the text boxes and edge strips (2); masks.json component
// entries (frame "component:<name>") mask the measured Figma export and raster rows (3). Run 9: each text run must paint its recorded Figma
// fill (BUG T), and an icon box of allowances.json component_icons inside a component is gated by the icon guard instead of the diff (2b).
// F1 resume 3 (checker run 10): every icon inside a component has such a box (BUG 5), and every non-text paint must be one of the paints
// Figma uses in that component (allowances.json component_paints, BUG 7d). F1 run 11 (gate tightening): a per-tile raw diff that counts
// anti-aliased pixels (corner radius and edge changes), and growth past the Figma-size specimen box (overflow) fail as well.
// F1 run 13 (bug 1): the edge strips hide the edge they move, so each border side and SVG stroke is checked against the stroke of its own Figma
// node and each corner radius against that node's cornerRadius (allowances.json component_paints strokes), not by masked pixels.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { pngSize, allowedOverflow, overflowMisses, rootSizeMisses, tileDiffMisses, tileDiffWorst, validateTileBaselines, componentVerdict, inkSpan, paintMisses, radiusMisses, strokeMisses, validateComponentPaints, type ComponentPaints, validateComponentIcons, type ComponentIcon, maskArea, maskGateErrors, maskRects, textMaskRects, textRunMisses, validateAllowancesFile, validateMasksFile, validateTextWidths, type AaAllowance, type Rect, type TextRun, type TextWidthEntry } from "./lib/checks.ts";
import { captureSpecimen, type Comp } from "./lib/capture.ts";
import { FIGMA_DIR, loadMasks, PACK, packPresent, REPORT, THEMES } from "./lib/pack.ts";

const reg = JSON.parse(readFileSync(join(FIGMA_DIR, "components.json"), "utf8")) as { components: Comp[] };
const allow = JSON.parse(readFileSync(join(FIGMA_DIR, "allowances.json"), "utf8")) as { allowances: AaAllowance[]; text_widths: TextWidthEntry[]; component_icons: ComponentIcon[]; component_paints: ComponentPaints[]; tile_baselines: Record<string, number> };
const allowErrors = [...validateAllowancesFile(allow), ...validateTextWidths(allow), ...validateComponentIcons(allow), ...validateComponentPaints(allow), ...validateTileBaselines(allow)];
const masksFile = JSON.parse(readFileSync(join(FIGMA_DIR, "masks.json"), "utf8"));
const maskErrors = validateMasksFile(masksFile);

/** Ruling 2, ink method (wrapped Figma text, no per-line REST box): the build line width is its ink span on the render. */
function measured(runs: TextRun[], entry: TextWidthEntry | undefined, actual: Buffer): TextRun[] {
  const ink = new Set(entry?.runs.filter((r) => r.method === "ink").map((r) => `${r.text}#${r.line}`) ?? []);
  return runs.map((r) => {
    if (!ink.has(`${r.text}#${r.line}`)) return r;
    const s = inkSpan(actual, [r.box[0] - 3, r.box[1], r.box[2] + 6, r.box[3]]);
    return s ? { ...r, box: [s[0], r.box[1], s[1] - s[0], r.box[3]] as Rect } : r;
  });
}

for (const c of reg.components) for (const theme of THEMES) {
  test(`component ${c.name} ${theme}`, async ({ browser }) => {
    const png = join(PACK, c.png.replace("{theme}", theme));
    test.skip(!packPresent(), "figma-diff: docs/design/figma-v2/ absent; component gate skipped");
    test.skip(!c.selector, `component ${c.name}: selector pending (WP2 builds it); not a pass`);
    test.skip(!existsSync(png), `component ${c.name}: no ${theme} PNG in the pack`);
    // F3 run 10 (H2): the viewport is sized to the Figma PNG (lib/checks.ts specimenViewport).
    const { actual, pre, at, runs: raw, paints, radii } = await captureSpecimen(browser, c, theme, undefined, pngSize(readFileSync(png)));
    expect(allowErrors, "allowances.json schema").toEqual([]);
    expect(maskErrors, "masks.json schema").toEqual([]);
    const tw = allow.text_widths.find((e) => e.target === `component:${c.name}` && e.theme === theme);
    const runs = measured(raw, tw, actual);
    const compMasks = loadMasks().filter((m) => m.frame === `component:${c.name}` && m.theme === theme);
    const textMasks = tw ? textMaskRects(tw, runs) : [];
    const textMisses = tw ? textRunMisses(tw, runs) : runs.map((r) => `text "${r.text.slice(0, 40)}" line ${r.line}: no text-width record for component:${c.name} ${theme}`);
    const compRects = compMasks.flatMap(maskRects);
    const icons = allow.component_icons.filter((ci) => ci.target === `component:${c.name}` && ci.theme === theme);
    // BUG 7d (checker run 10): every non-text paint of a non-icon component is a Figma paint of it (icon cases: the icon guard checks ink).
    const pe = allow.component_paints.find((e) => e.target === `component:${c.name}` && e.theme === theme);
    const paintErrors = c.name.startsWith("icon-") ? [] : pe ? paintMisses(pe, paints) : [`no component_paints record for component:${c.name} ${theme}`];
    // F1 run 13 (bug 1): the edge strips mask the edge they move, so each border side and SVG stroke is held to the stroke of its own Figma
    // node and each corner radius to that node's cornerRadius (allowances.json component_paints strokes), wherever the edge lies.
    const strokeErrors = c.name.startsWith("icon-") ? [] : pe?.strokes ? [...strokeMisses(pe, paints), ...radiusMisses(pe, radii)] : [`no strokes record for component:${c.name} ${theme}`];
    const expected = readFileSync(png);
    const d = componentVerdict(c.name, expected, actual, allow.allowances, [...textMasks, ...compRects], theme, icons);
    // F1 run 11: the tile check on every non-icon case (icon cases: the icon guard reads every pixel already), with the same masks and
    // the recorded icon boxes out; and component growth (the positive text deltas may reach past the box).
    const tileMasks = [...textMasks, ...compRects, ...icons.map((ci) => ci.box)];
    const baseline = allow.tile_baselines[`component:${c.name}/${theme}`];
    const tileErrors = c.name.startsWith("icon-") ? [] : baseline === undefined ? [`no tile_baselines entry for component:${c.name}/${theme}`] : tileDiffMisses(expected, actual, tileMasks, baseline);
    const tileWorst = c.name.startsWith("icon-") ? null : tileDiffWorst(expected, actual, tileMasks);
    const growthErrors = [...overflowMisses(pre.overflow, allowedOverflow(tw, pre.w, pre.h)), ...rootSizeMisses(pre.root, tw)];
    // Evidence for the component gate table: the render, the diff and a one-line JSON result per component and theme (WP2).
    const out = join(REPORT, "components");
    mkdirSync(out, { recursive: true });
    writeFileSync(join(out, `${c.name}-${theme}-actual.png`), actual);
    if (d.diffPng) writeFileSync(join(out, `${c.name}-${theme}-diff.png`), d.diffPng);
    const [w, h] = [Math.round(pre.w), Math.round(pre.h)];
    const compMaskErrors = maskGateErrors(compMasks, w, h, maskRects);
    writeFileSync(join(out, `${c.name}-${theme}.json`), JSON.stringify({
      name: c.name, theme, pct: d.pct, icons: icons.map((ci) => ci.id), sizeError: d.sizeError, pass: d.pass && textMisses.length === 0 && compMaskErrors.length === 0 && paintErrors.length === 0 && strokeErrors.length === 0 && tileErrors.length === 0 && growthErrors.length === 0, tileErrors, tileWorst, growthErrors, overflow: pre.overflow, root: pre.root, allowance: d.allowance, guard: d.guard, textMisses, runs: raw,
      paints, paintMisses: paintErrors, strokeErrors, radii, textWidth: tw?.id ?? null, textMaskPct: maskArea(textMasks, w, h), masks: compMasks.map((m) => ({ id: m.id, rects: maskRects(m), area_pct: maskArea(maskRects(m), w, h) })), compMaskErrors,
    }));
    expect({ x: at.x, y: at.y, transform: at.transform }, `component ${c.name} ${theme}: whole-pixel layout position at capture`).toEqual({ x: Math.round(at.x), y: Math.round(at.y), transform: "none" });
    expect({ w: at.w, h: at.h }, `component ${c.name} ${theme}: specimen size unchanged by the pin`).toEqual({ w: pre.w, h: pre.h });
    expect(at.paint, `component ${c.name} ${theme}: computed colours unchanged by the pin`).toEqual(pre.paint);
    expect(d.sizeError, `component ${c.name} ${theme}`).toBeNull();
    expect.soft(textMisses, `component ${c.name} ${theme}: text runs (ruling 2)`).toEqual([]);
    expect.soft(paintErrors, `component ${c.name} ${theme}: non-text paints are Figma paints (BUG 7d)`).toEqual([]);
    expect.soft(strokeErrors, `component ${c.name} ${theme}: border and stroke colours and corner radii against the own Figma node (run 13, bug 1)`).toEqual([]);
    expect.soft(tileErrors, `component ${c.name} ${theme}: per-tile raw diff (corner and edge changes, run 11)`).toEqual([]);
    expect.soft(growthErrors, `component ${c.name} ${theme}: content past the Figma-size box (run 11)`).toEqual([]);
    expect.soft(compMaskErrors, `component ${c.name} ${theme}: masks.json component entries`).toEqual([]);
    expect({ pct: d.pct, pass: d.pass, allowance: d.allowance, guard: d.guard }, `component ${c.name} ${theme}: diff over the cap`).toMatchObject({ pass: true });
  });
}
