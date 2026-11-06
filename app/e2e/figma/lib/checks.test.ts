// Unit tests for the FIGMA PIXEL GATE check helpers: masks.json schema and gate rules, pixel and region diff, colour tokens, geometry coverage.
// Images are drawn in memory with pngjs and node lists are hand-written, so no design-pack file is read here.
// Session F1 made them (WP3); the F1 resume run added the opsz (D1), full-geometry (B5), mask exemption and glyph (D5) cases; F1 resume 3
// the icon-only anti-aliasing allowance (allowances.json, team lead 2026-11-06) with its guard plants.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { PNG } from "pngjs";
import { describe, expect, it } from "vitest";
import { inkSpan, maskRects, textMaskRects, textRunMisses, validateTextWidths, type TextRun, type TextWidthEntry } from "./checks";
import { aaOnlyMisses, allowanceFor, colourMatches, componentVerdict, diffImages, validateAllowancesFile, type AaAllowance, geometryCheck, maskKeyErrors, normaliseGlyphs, opszMisses, skipAxes, gradientMisses, maskArea, maskGateErrors, parseColours, parseShadows, regionsFromMeta, requiredNodes, shadowMisses, validateMasksFile, withinBox, type EffectStyle, type FigmaNode, type MaskEntry, type Rect } from "./checks";

function png(w: number, h: number, fill: [number, number, number], paint?: { x: number; y: number; w: number; h: number; c: [number, number, number] }): Buffer {
  const p = new PNG({ width: w, height: h });
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const inPaint = paint && x >= paint.x && x < paint.x + paint.w && y >= paint.y && y < paint.y + paint.h;
    const c = inPaint ? paint.c : fill;
    const i = (y * w + x) * 4;
    p.data[i] = c[0]; p.data[i + 1] = c[1]; p.data[i + 2] = c[2]; p.data[i + 3] = 255;
  }
  return PNG.sync.write(p);
}
const ok: MaskEntry = { frame: "d1", theme: "light", rect: [0, 0, 10, 10], kind: "pixel", reason: "r", approved_by: "team lead", approved_date: "2026-11-02", area_pct: null, large_area: false };

describe("masks.json", () => {
  it("the committed masks.json passes the schema check", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "masks.json"), "utf8"));
    expect(validateMasksFile(file)).toEqual([]);
  });
  it("fails an entry missing reason, approved_by or approved_date, or with neither rect nor keys", () => {
    for (const k of ["reason", "approved_by", "approved_date"] as const) {
      const e: Record<string, unknown> = { ...ok };
      delete e[k];
      expect(validateMasksFile({ masks: [e] }).join()).toMatch(new RegExp(k));
    }
    const { rect: _r, ...noArea } = ok;
    expect(validateMasksFile({ masks: [noArea] }).join()).toMatch(/rect or keys/);
  });
  it("approved_by PENDING fails the gate, an approved entry does not", () => {
    expect(maskGateErrors([{ ...ok, approved_by: "PENDING", approved_date: null }], 100, 100).join()).toMatch(/PENDING/);
    expect(maskGateErrors([ok], 100, 100)).toEqual([]);
  });
  it("area_pct is computed and masks over 5% of the frame fail unless every mask is large_area", () => {
    expect(maskArea([[0, 0, 10, 10], [5, 5, 10, 10]], 100, 100)).toBeCloseTo(1.75, 5);
    const big = { ...ok, rect: [0, 0, 30, 30] as [number, number, number, number] };
    expect(maskGateErrors([big], 100, 100).join()).toMatch(/over the 5% cap/);
    expect(maskGateErrors([{ ...big, large_area: true }], 100, 100)).toEqual([]);
  });
});

describe("pixel diff", () => {
  it("counts differing pixels over the frame and per region, and honours masked rects", () => {
    const a = png(100, 100, [255, 255, 255]);
    const b = png(100, 100, [255, 255, 255], { x: 0, y: 0, w: 10, h: 10, c: [0, 0, 0] });
    const r = diffImages(a, b, [], [{ name: "top", rect: [0, 0, 100, 50] }, { name: "bottom", rect: [0, 50, 100, 50] }]);
    expect(r.sizeError).toBeNull();
    expect(r.pct).toBeCloseTo(1, 5);
    expect(r.regions.find((x) => x.name === "top")!.pct).toBeCloseTo(2, 5);
    expect(r.regions.find((x) => x.name === "bottom")!.pct).toBe(0);
    expect(diffImages(a, b, [[0, 0, 10, 10]], []).pct).toBe(0);
  });
  it("a size mismatch is a failure with a message", () => {
    expect(diffImages(png(10, 10, [0, 0, 0]), png(10, 12, [0, 0, 0]), [], []).sizeError).toMatch(/10x12.*10x10/);
  });
});

describe("regions and coverage", () => {
  it("top-level regions are the direct children of the frame element in meta/<theme>/", () => {
    const xml = `<frame id="1" name="F" x="10" y="20" width="100" height="80">\n  <frame id="2" name="Top" x="0" y="0" width="100" height="10">\n    <text id="3" name="t" x="1" y="1" width="5" height="5" />\n  </frame>\n  <text id="4" name="Foot" x="0" y="70" width="40" height="10" />\n</frame>`;
    expect(regionsFromMeta(xml)).toEqual([{ name: "Top[2]", rect: [0, 0, 100, 10] }, { name: "Foot[4]", rect: [0, 70, 40, 10] }]);
  });
  it("required nodes are visible TEXT, icon roots and filled or stroked FRAME/RECTANGLE/INSTANCE inside the area, not icon paths", () => {
    const nodes = [
      { key: "f", type: "FRAME", visible: true, box: [0, 0, 100, 100], hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false },
      { key: "f/t[0]", type: "TEXT", visible: true, box: [1, 1, 10, 10], hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false },
      { key: "f/g[0]", type: "FRAME", visible: true, box: [1, 1, 10, 10], hasVisibleFill: false, hasVisibleStroke: false, isIconRoot: false },
      { key: "f/Icon/x[0]", type: "INSTANCE", visible: true, box: [1, 1, 10, 10], hasVisibleFill: false, hasVisibleStroke: false, isIconRoot: true },
      { key: "f/Icon/x[0]/Vector[0]", type: "VECTOR", visible: true, box: [1, 1, 10, 10], hasVisibleFill: false, hasVisibleStroke: true, isIconRoot: false },
      { key: "f/hid[0]", type: "TEXT", visible: false, box: [1, 1, 10, 10], hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false },
      { key: "f/below[0]", type: "TEXT", visible: true, box: [1, 200, 10, 10], hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false },
    ];
    expect(requiredNodes(nodes, [0, 0, 100, 100]).map((n) => n.key)).toEqual(["f", "f/t[0]", "f/Icon/x[0]"]);
  });
  it("geometry holds within 1 px only", () => {
    expect(withinBox([10, 10, 50, 20], [10.9, 9.2, 50.5, 20], 1)).toBe(true);
    expect(withinBox([10, 10, 50, 20], [12, 10, 50, 20], 1)).toBe(false);
  });
});

describe("colour tokens", () => {
  it("parses computed colours and box-shadow colours", () => {
    expect(parseColours("rgb(1, 2, 3)")).toEqual([[1, 2, 3, 1]]);
    expect(parseColours("rgba(0, 0, 0, 0.5) 0px 0px 0px 3px, rgb(255, 255, 255) 0px 0px 0px 7px")).toEqual([[0, 0, 0, 0.5], [255, 255, 255, 1]]);
    expect(parseColours("none")).toEqual([]);
  });
  it("matches a token within 1 per channel and fails a non-token colour", () => {
    const tokens = [[18, 28, 34, 1], [255, 255, 255, 1]] as Array<[number, number, number, number]>;
    expect(colourMatches([19, 27, 34, 1], tokens)).toBe(true);
    expect(colourMatches([21, 28, 34, 1], tokens)).toBe(false);
  });
});

// WP2 (F1 WP3 leftover a): shadows are compared to the effects.json styles, gradient stops to the theme tokens.
describe("effects: box-shadow and gradient stops", () => {
  const effects: EffectStyle[] = [
    { name: "Elevation/1 card", effects: [{ type: "DROP_SHADOW", visible: true, radius: 2, spread: 0, offset: { x: 0, y: 1 }, color: { rgba255: [18, 28, 33, 0.06] } }] },
    { name: "Elevation/3 sheet", effects: [{ type: "DROP_SHADOW", visible: true, radius: 32, spread: 0, offset: { x: 0, y: 12 }, color: { rgba255: [18, 28, 33, 0.16] } }] },
  ];
  const tokens: Array<[number, number, number, number]> = [[24, 39, 45, 1], [245, 247, 248, 1], [0, 117, 106, 1]];
  it("parses computed box-shadow lists", () => {
    expect(parseShadows("rgba(18, 28, 33, 0.06) 0px 1px 2px 0px, rgb(24, 39, 45) 0px 0px 0px 3px")).toEqual([
      { rgba: [18, 28, 33, 0.06], x: 0, y: 1, blur: 2, spread: 0, inset: false },
      { rgba: [24, 39, 45, 1], x: 0, y: 0, blur: 0, spread: 3, inset: false },
    ]);
  });
  it("a shadow that equals an effect style passes; one with a wrong offset, blur or alpha fails", () => {
    expect(shadowMisses("rgba(18, 28, 33, 0.06) 0px 1px 2px 0px", effects, tokens)).toEqual([]);
    expect(shadowMisses("rgba(18, 28, 33, 0.16) 0px 12px 32px 0px", effects, tokens)).toEqual([]);
    expect(shadowMisses("rgba(18, 28, 33, 0.06) 0px 2px 2px 0px", effects, tokens)).toHaveLength(1);
    expect(shadowMisses("rgba(18, 28, 33, 0.2) 0px 1px 2px 0px", effects, tokens)).toHaveLength(1);
  });
  it("a solid ring shadow (no blur, no offset) must be a token colour", () => {
    expect(shadowMisses("rgb(245, 247, 248) 0px 0px 0px 3px", effects, tokens)).toEqual([]);
    expect(shadowMisses("rgb(1, 2, 3) 0px 0px 0px 3px", effects, tokens)).toHaveLength(1);
  });
  it("every gradient stop must be a token colour", () => {
    expect(gradientMisses("linear-gradient(45deg, rgb(0, 117, 106) 0px, rgba(0, 0, 0, 0) 2px)", tokens)).toEqual([]);
    expect(gradientMisses("linear-gradient(45deg, rgb(9, 9, 9) 0px, rgb(0, 117, 106) 2px)", tokens)).toEqual(["gradient stop rgba(9,9,9,1) is no token"]);
    expect(gradientMisses("none", tokens)).toEqual([]);
  });
});

describe("type check 4: opsz under decision D1 (wght-only Inter, Figma opsz 14)", () => {
  const wghtOnly = { opsz: null, figmaOpsz: 14 } as const;
  it("passes when the computed font-variation-settings has no opsz and Figma records none or 14", () => {
    expect(opszMisses(wghtOnly, { variation: "normal" }, null)).toEqual([]);
    expect(opszMisses(wghtOnly, { variation: '"wght" 500' }, 14)).toEqual([]);
  });
  it("fails an opsz in font-variation-settings, and a Figma opsz other than 14", () => {
    expect(opszMisses(wghtOnly, { variation: '"opsz" 32' }, null)).toHaveLength(1);
    expect(opszMisses(wghtOnly, { variation: "normal" }, 28)).toEqual(["opsz: Figma opsz 28, fixed 14 (decision D1)"]);
  });
  it("a font without any opsz record (JetBrains Mono) is not checked", () => {
    expect(opszMisses({ opsz: null }, { variation: "normal" }, null)).toEqual([]);
  });
});

describe("geometry check 3 covers every data-figma-key element (B5)", () => {
  const node = (key: string, box: number[], over: Partial<FigmaNode> = {}): FigmaNode => ({ key, type: "FRAME", visible: true, box, hasVisibleFill: false, hasVisibleStroke: false, isIconRoot: false, ...over });
  const nodes = [
    node("f", [0, 0, 200, 100], { hasVisibleFill: true }),
    node("f/Button ghost[0]", [10, 10, 80, 36]),
    node("f/Label[0]", [10, 60, 40, 20], { type: "TEXT" }),
  ];
  const dom = [
    { key: "f", box: [0, 0, 200, 100] as Rect },
    { key: "f/Button ghost[0]", box: [12, 10, 80, 36] as Rect },
    { key: "f/Label[0]", box: [10, 60, 40, 20] as Rect, textBox: [10, 61, 40, 18] as Rect, lines: 1 },
  ];
  it("a planted 2 px shift on a keyed node that is not coverage-required is a geometry miss", () => {
    const r = geometryCheck(nodes, dom, [0, 0, 200, 100], new Map());
    expect(r.required).toBe(2);
    expect(r.matched).toBe(2);
    expect(r.misses).toEqual(["f/Button ghost[0]: want 10.0,10.0,80.0,36.0 got 12.0,10.0,80.0,36.0"]);
  });
  it("the same element in place passes", () => {
    const fixed = dom.map((d) => (d.key === "f/Button ghost[0]" ? { ...d, box: [10, 10, 80, 36] as Rect } : d));
    expect(geometryCheck(nodes, fixed, [0, 0, 200, 100], new Map()).misses).toEqual([]);
  });
  it("a mask exempting both x and y skips both axes", () => {
    expect([...skipAxes(new Set(["geometry.x", "geometry.y"]))].sort()).toEqual([0, 1]);
    expect([...skipAxes(new Set(["geometry.y"]))]).toEqual([1]);
    const shifted = dom.map((d) => (d.key === "f/Button ghost[0]" ? { ...d, box: [12, 13, 80, 36] as Rect } : d));
    expect(geometryCheck(nodes, shifted, [0, 0, 200, 100], new Map([["f/Button ghost[0]", new Set(["geometry.x", "geometry.y"])]])).misses).toEqual([]);
  });
});

describe("mask keys must exist in keys/", () => {
  it("a mask naming a key that is not in keys/<slug>.json fails the gate", () => {
    const keyed: MaskEntry = { ...ok, rect: undefined, keys: ["f/A[0]", "f/Gone[0]"], id: "M1" };
    expect(maskKeyErrors([keyed], { "f/A[0]": {} })).toEqual(["mask M1: key f/Gone[0] not in keys/"]);
    expect(maskKeyErrors([{ ...ok, rect: undefined, key: "f/A[0]" }], { "f/A[0]": {} })).toEqual([]);
  });
});

describe("type strings with the D5 glyph icons", () => {
  it("the four glyph code points drawn as icons compare equal to the Figma string; nothing else is normalised", () => {
    expect(normaliseGlyphs("Open the note \u2192")).toBe(normaliseGlyphs("Open the note"));
    expect(normaliseGlyphs("Source \u2197")).toBe("Source");
    expect(normaliseGlyphs("\u2318K search")).toBe("K search");
    expect(normaliseGlyphs("\u25B8 Details")).toBe("Details");
    expect(normaliseGlyphs("a \u2190 b")).toBe("a \u2190 b");
    expect(normaliseGlyphs("Open the note")).not.toBe(normaliseGlyphs("Open the notes"));
  });
});

/** A 24 x 24 transparent icon of three 18 px horizontal bars in ink rgb, drawn as two rows each (alpha top/bottom, ends endA/endB). */
function bars(rows: number[], top: number, bottom: number, endA: number, endB: number, ink: [number, number, number] = [30, 40, 50]): Buffer {
  const p = new PNG({ width: 24, height: 24 });
  p.data.fill(0);
  for (const y of rows) for (let x = 3; x <= 20; x++) for (const [yy, al, end] of [[y, top, endA], [y + 1, bottom, endB]] as const) {
    const i = (yy * 24 + x) * 4;
    p.data[i] = ink[0]; p.data[i + 1] = ink[1]; p.data[i + 2] = ink[2]; p.data[i + 3] = x === 3 || x === 20 ? end : al;
  }
  return PNG.sync.write(p);
}

describe("icon anti-aliasing allowance (F1 resume 3, team lead 2026-11-06)", () => {
  const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8")) as { allowances: AaAllowance[] };
  // Figma draws the 1.75 px menu strokes as rows 223/224 (ends 144); Chromium draws 192/255 (ends 119/167), as measured on icon-menu.
  const figma = bars([5, 11, 17], 223, 224, 144, 144);
  const chromium = bars([5, 11, 17], 192, 255, 119, 167);

  it("the committed allowances.json passes the schema check and holds the approved icon entry", () => {
    expect(validateAllowancesFile(file)).toEqual([]);
    const a = allowanceFor("icon-menu", file.allowances)!;
    expect(a).toMatchObject({ match: "icon-*", cap_pct: 2, max_ink_diff: 8, ink_ratio: [0.97, 1.03], approved_by: "team lead", approved_date: "2026-11-06" });
    expect(a.reason).toBe("Chromium stroke AA 192/255 vs Figma analytic 223/224 (F1 resume 2 checker)");
    expect(allowanceFor("brand", file.allowances)).toBeUndefined();
    expect(allowanceFor("stamp--kind-proxy", file.allowances)).toBeUndefined();
  });
  it("schema: a PENDING, undated, reasonless or over-cap entry is an error", () => {
    const a = file.allowances[0];
    expect(validateAllowancesFile({ allowances: [{ ...a, approved_by: "PENDING" }] }).join()).toMatch(/PENDING/);
    expect(validateAllowancesFile({ allowances: [{ ...a, approved_date: null }] }).join()).toMatch(/approved_date/);
    expect(validateAllowancesFile({ allowances: [{ ...a, reason: "" }] }).join()).toMatch(/reason/);
    expect(validateAllowancesFile({ allowances: [{ ...a, cap_pct: 2.5 }] }).join()).toMatch(/cap_pct/);
    expect(validateAllowancesFile({ allowances: [{ ...a, match: "*" }] }).join()).toMatch(/match/);
  });
  it("a stroke anti-aliasing difference over the 0.5% cap passes on an icon, and only through the guarded allowance", () => {
    const d = diffImages(figma, chromium, [], []);
    expect(d.pct).toBeGreaterThan(0.5);
    expect(d.pct).toBeLessThanOrEqual(2);
    expect(aaOnlyMisses(figma, chromium, file.allowances[0])).toEqual([]);
    const v = componentVerdict("icon-menu", figma, chromium, file.allowances);
    expect(v).toMatchObject({ pass: true, allowance: "icon-aa" });
    expect(componentVerdict("icon-menu", figma, chromium, []).pass).toBe(false);
  });
  it("plant: a wrong ink colour (another fill token) fails the guard", () => {
    const wrong = bars([5, 11, 17], 192, 255, 119, 167, [0, 117, 106]);
    expect(aaOnlyMisses(figma, wrong, file.allowances[0]).join()).toMatch(/ink colour/);
    expect(componentVerdict("icon-menu", figma, wrong, file.allowances).pass).toBe(false);
  });
  it("plant: an icon shifted 1 px fails the guard", () => {
    const shifted = bars([6, 12, 18], 192, 255, 119, 167);
    expect(aaOnlyMisses(figma, shifted, file.allowances[0]).join()).toMatch(/centroid/);
    expect(componentVerdict("icon-menu", figma, shifted, file.allowances).pass).toBe(false);
  });
  it("plant: a missing path fails the guard", () => {
    const missing = bars([5, 11], 192, 255, 119, 167);
    expect(aaOnlyMisses(figma, missing, file.allowances[0]).join()).toMatch(/ink total/);
    expect(componentVerdict("icon-menu", figma, missing, file.allowances).pass).toBe(false);
  });
  it("plant: a text component at 0.9% still fails at the 0.5% cap (no allowance outside icon-*)", () => {
    const a = png(100, 10, [255, 255, 255]);
    const b = png(100, 10, [255, 255, 255], { x: 10, y: 4, w: 9, h: 1, c: [0, 0, 0] });
    const v = componentVerdict("brand", a, b, file.allowances);
    expect(v.pct).toBeCloseTo(0.9, 5);
    expect(v).toMatchObject({ pass: false, allowance: null });
    expect(componentVerdict("seal-run-check", a, b, file.allowances).pass).toBe(false);
  });
  it("an icon over the allowance cap fails even when the guard is clean", () => {
    const tight = [{ ...file.allowances[0], cap_pct: 0.6 }];
    const v = componentVerdict("icon-menu", figma, chromium, tight);
    expect(v.pass).toBe(false);
    expect(v.guard.join()).toMatch(/over the 0.6% allowance cap/);
  });
});

/** Copy of a PNG with one pixel set to rgba (a planted dot or a removed one). */
function setPx(buf: Buffer, pts: Array<[number, number]>, rgba: [number, number, number, number]): Buffer {
  const p = PNG.sync.read(buf);
  for (const [x, y] of pts) { const i = (y * p.width + x) * 4; for (let c = 0; c < 4; c++) p.data[i + c] = rgba[c]; }
  return PNG.sync.write(p);
}

// Team lead ruling 1 (2026-11-06): the guard runs on EVERY icon-* case, lost or added ink fails, ink_ratio 0.97..1.03, match exactly icon-*.
describe("icon guard on every icon case (ruling 1, team lead 2026-11-06)", () => {
  const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8")) as { allowances: AaAllowance[] };
  const figma = bars([5, 11, 17], 223, 224, 144, 144);
  const chromium = bars([5, 11, 17], 192, 255, 119, 167);
  const ink: [number, number, number, number] = [30, 40, 50, 255];
  it("schema: match must be exactly icon-*, ink_ratio within 0.97..1.03", () => {
    const a = file.allowances[0];
    for (const m of ["button-*", "icon*", "ico-*", "icon-menu-*", "*"]) expect(validateAllowancesFile({ allowances: [{ ...a, match: m }] }).join(), m).toMatch(/match/);
    expect(validateAllowancesFile({ allowances: [{ ...a, ink_ratio: [0.95, 1.05] }] }).join()).toMatch(/ink_ratio/);
    expect(validateAllowancesFile({ allowances: [{ ...a, ink_ratio: [0.97, 1.03] }] })).toEqual([]);
  });
  it("plant: a removed dot under the 0.5% cap still fails (the guard runs on every icon case)", () => {
    const dotted = setPx(figma, [[12, 22]], ink);
    const v = componentVerdict("icon-info", dotted, setPx(chromium, [[12, 22]], ink), file.allowances);
    expect(v).toMatchObject({ pass: true, allowance: "icon-aa" });
    const removed = componentVerdict("icon-info", dotted, figma, file.allowances);
    expect(removed.pct).toBeLessThanOrEqual(0.5);
    expect(removed.pass).toBe(false);
    expect(removed.guard.join()).toMatch(/lost ink/);
  });
  it("plant: added ink (alpha 160+ where Figma has 32 or less) fails", () => {
    const v = componentVerdict("icon-menu", figma, setPx(chromium, [[12, 22]], ink), file.allowances);
    expect(v.pass).toBe(false);
    expect(v.guard.join()).toMatch(/added ink/);
  });
  it("lost or added ink counts only alpha 160+ against 32 or less: the stroke AA rows (223/224 vs 192/255) pass", () => {
    expect(aaOnlyMisses(figma, chromium, file.allowances[0])).toEqual([]);
    expect(aaOnlyMisses(figma, setPx(chromium, [[12, 22]], [30, 40, 50, 33]), file.allowances[0]).join()).not.toMatch(/ink at/);
  });
  it("plant: a thinner stroke (1.5 px against 1.75) fails the tightened ink total", () => {
    const thin = bars([5, 11, 17], 192, 192, 119, 119);
    expect(aaOnlyMisses(figma, thin, file.allowances[0]).join()).toMatch(/ink total/);
    expect(componentVerdict("icon-sliders", figma, thin, file.allowances).pass).toBe(false);
  });
  it("plant: a half-pixel shift fails", () => {
    const half = bars([5, 11, 17], 96, 255, 60, 167);
    const h2 = PNG.sync.read(half);
    for (const y of [7, 13, 19]) for (let x = 3; x <= 20; x++) { const i = (y * 24 + x) * 4; h2.data[i] = 30; h2.data[i + 1] = 40; h2.data[i + 2] = 50; h2.data[i + 3] = 128; }
    expect(componentVerdict("icon-chart", figma, PNG.sync.write(h2), file.allowances).pass).toBe(false);
  });
  it("a non-icon component never gets the guard or the allowance", () => {
    expect(componentVerdict("brand", figma, figma, file.allowances)).toMatchObject({ pass: true, allowance: null, guard: [] });
  });
});

// Team lead ruling 2 (2026-11-06): text is gated by geometry (each run's width within its recorded wght-only vs Figma delta, label
// estimate) and by its Figma size and weight; the pixel gate masks the text boxes and their edge strips and stays at the 0.5% cap.
describe("text-width tolerance (ruling 2, team lead 2026-11-06)", () => {
  const entry: TextWidthEntry = {
    id: "TW-button-light", kind: "text-width", target: "component:button", theme: "light", tol_px: 0.25, label: "estimate",
    runs: [
      { text: "Button", line: 0, figma: [18, 12, 45, 20], build_w: 43.84, delta_w: -1.16, size: 14, weight: 500, method: "box", label: "estimate" },
      { text: "Button", line: 0, figma: [18, 72, 45, 20], build_w: 43.84, delta_w: -1.16, size: 14, weight: 500, method: "box", label: "estimate" },
    ],
    strips: [{ rect: [70, 0, 6, 44], delta: -1.16, why: "right edge of the auto-width button" }],
    measured: "Button label 43.84 px against Figma 45 (-1.16)", reason: "wght-only Inter advance widths (decision D1)", approved_by: "team lead", approved_date: "2026-11-06",
  };
  const dom = (w: number, over: Partial<TextRun> = {}): TextRun[] => [
    { text: "Button", line: 0, box: [18, 12, 43.84, 20], size: 14, weight: 500 },
    { text: "Button", line: 0, box: [18, 72, w, 20], size: 14, weight: 500, ...over },
  ];
  it("the committed allowances.json text-width entries pass the schema check", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(validateTextWidths(file)).toEqual([]);
    expect(file.text_widths.length).toBeGreaterThan(0);
  });
  it("schema: label estimate, measured, reason, team lead approval and a tolerance of at most 0.5 px are required", () => {
    expect(validateTextWidths({ text_widths: [entry] })).toEqual([]);
    for (const [k, v, re] of [["label", "exact", /label/], ["measured", "", /measured/], ["reason", "", /reason/], ["approved_by", "PENDING", /PENDING/], ["approved_date", null, /approved_date/], ["tol_px", 1, /tol_px/]] as const)
      expect(validateTextWidths({ text_widths: [{ ...entry, [k]: v }] }).join(), k).toMatch(re);
    expect(validateTextWidths({ text_widths: [{ ...entry, runs: [{ ...entry.runs[0], label: "exact" }] }] }).join()).toMatch(/estimate/);
  });
  it("a run inside its recorded delta passes, at Figma width or at the measured width", () => {
    expect(textRunMisses(entry, dom(43.84))).toEqual([]);
    expect(textRunMisses(entry, dom(45))).toEqual([]);
    expect(textRunMisses(entry, dom(44.4))).toEqual([]);
  });
  it("plant: a run outside its recorded delta fails (narrower or wider)", () => {
    expect(textRunMisses(entry, dom(43.2)).join()).toMatch(/width 43.20/);
    expect(textRunMisses(entry, dom(45.6)).join()).toMatch(/width 45.60/);
  });
  it("plant: a wrong weight or a wrong size fails even inside the width band", () => {
    expect(textRunMisses(entry, dom(44, { weight: 600 })).join()).toMatch(/weight 600/);
    expect(textRunMisses(entry, dom(44, { size: 15 })).join()).toMatch(/size 15/);
  });
  it("an unrecorded run or a missing run fails", () => {
    expect(textRunMisses(entry, [...dom(44), { text: "Other", line: 0, box: [0, 0, 10, 10], size: 14, weight: 500 }]).join()).toMatch(/not recorded/);
    expect(textRunMisses(entry, dom(44).slice(0, 1)).join()).toMatch(/missing/);
  });
  it("masks are the union of the Figma and build text boxes (whole pixels, 1 px side margin) plus the recorded edge strips", () => {
    expect(textMaskRects(entry, dom(43.84))).toEqual([[17, 12, 47, 20], [17, 72, 47, 20], [70, 0, 6, 44]]);
  });
  it("inkSpan finds the ink extent of a line band with sub-pixel ends", () => {
    const p = new PNG({ width: 20, height: 4 });
    for (let y = 0; y < 4; y++) for (let x = 0; x < 20; x++) {
      const i = (y * 20 + x) * 4;
      const a = x >= 5 && x <= 12 ? 255 : x === 4 ? 128 : x === 13 ? 64 : 0;
      p.data[i] = Math.round(255 - a); p.data[i + 1] = Math.round(255 - a); p.data[i + 2] = Math.round(255 - a); p.data[i + 3] = 255;
    }
    const [x0, x1] = inkSpan(PNG.sync.write(p), [0, 0, 20, 4])!;
    expect(x0).toBeCloseTo(4.5, 1);
    expect(x1).toBeCloseTo(13.25, 1);
  });
});

describe("frame geometry with recorded text deltas (ruling 2, spec-focus-states)", () => {
  const node = (key: string, box: number[], type = "FRAME"): FigmaNode => ({ key, type, visible: true, box, hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false });
  const nodes = [node("f/b", [37, 77, 241, 44]), node("f/b/l", [55, 89, 205, 20], "TEXT")];
  const deltas = new Map([["f/b", { dx: 0, dw: -1.6 }], ["f/b/l", { dx: 0, dw: -1.6 }]]);
  it("a width within the recorded delta passes; without the record it is a miss", () => {
    const dom = [{ key: "f/b", box: [37, 77, 239.4, 44] as Rect }, { key: "f/b/l", box: [55, 89, 203.4, 20] as Rect, textBox: [55, 89, 203.4, 20] as Rect }];
    expect(geometryCheck(nodes, dom, [0, 0, 900, 246], new Map(), deltas).misses).toEqual([]);
    expect(geometryCheck(nodes, dom, [0, 0, 900, 246], new Map()).misses).toHaveLength(2);
    const far = [{ key: "f/b", box: [37, 77, 236.5, 44] as Rect }, { key: "f/b/l", box: [55, 89, 200.4, 20] as Rect, textBox: [55, 89, 200.4, 20] as Rect }];
    expect(geometryCheck(nodes, far, [0, 0, 900, 246], new Map(), deltas).misses).toHaveLength(2);
  });
  it("plant: a run outside its recorded delta fails (tolerance 0.25 px around the band)", () => {
    const tight = new Map([["f/b/l", { dx: 0, dw: -1.6 }]]);
    const out = [{ key: "f/b/l", box: [55, 89, 202.9, 20] as Rect, textBox: [55, 89, 202.9, 20] as Rect }];
    expect(geometryCheck([nodes[1]], out, [0, 0, 900, 246], new Map(), tight).misses.join()).toMatch(/f\/b\/l/);
  });
});

describe("component masks in masks.json (ruling 3, team lead 2026-11-06)", () => {
  const cm: MaskEntry = { id: "C-1", frame: "component:stamp--kind-passed", theme: "dark", rect: [0, 30, 77, 1], kind: "pixel", reason: "Figma export half-row", measured: "row 30: 41 px differ", approved_by: "team lead", approved_date: "2026-11-06", area_pct: null, large_area: false };
  it("a component mask needs a rect and a measured value; a frame mask does not need measured", () => {
    expect(validateMasksFile({ masks: [cm] })).toEqual([]);
    expect(validateMasksFile({ masks: [{ ...cm, measured: "" }] }).join()).toMatch(/measured/);
    const { measured: _m, ...noMeasured } = cm;
    expect(validateMasksFile({ masks: [noMeasured] }).join()).toMatch(/measured/);
    const { rect: _r, ...noRect } = cm;
    expect(validateMasksFile({ masks: [{ ...noRect, keys: ["k"] }] }).join()).toMatch(/component masks need a rect/);
    expect(validateMasksFile({ masks: [ok] })).toEqual([]);
    expect(validateMasksFile({ masks: [{ ...noRect, rects: [[6, 4, 1, 1], [4, 9, 1, 1]] }] })).toEqual([]);
    expect(validateMasksFile({ masks: [{ ...noRect, rects: [] }] }).join()).toMatch(/component masks need a rect/);
    expect(maskRects({ ...noRect, rects: [[6, 4, 1, 1], [4, 9, 1, 1]] } as MaskEntry)).toEqual([[6, 4, 1, 1], [4, 9, 1, 1]]);
    expect(maskRects(cm)).toEqual([[0, 30, 77, 1]]);
  });
  it("componentVerdict copies masked rects from the truth before the diff", () => {
    const a = png(10, 10, [255, 255, 255]);
    const b = png(10, 10, [255, 255, 255], { x: 0, y: 9, w: 10, h: 1, c: [0, 0, 0] });
    expect(componentVerdict("stamp--kind-passed", a, b, []).pass).toBe(false);
    expect(componentVerdict("stamp--kind-passed", a, b, [], [[0, 9, 10, 1]])).toMatchObject({ pass: true, pct: 0 });
  });
});

describe("per-icon ink baseline (ruling 1 band 0.97..1.03 around the measured real-icon ratio)", () => {
  const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8")) as { allowances: AaAllowance[] };
  const figma = bars([5, 11, 17], 223, 224, 144, 144);
  const light = bars([5, 11, 17], 200, 200, 120, 120);
  it("a raw ink total outside 0.97..1.03 fails without a baseline and passes with the recorded one; a plant 14% lighter still fails", () => {
    const a = { ...file.allowances[0], ink_baseline: {} };
    expect(aaOnlyMisses(figma, light, a, "icon-menu/light").join()).toMatch(/ink total/);
    const based = { ...a, ink_baseline: { "icon-menu/light": 0.89 } };
    expect(aaOnlyMisses(figma, light, based, "icon-menu/light")).toEqual([]);
    expect(aaOnlyMisses(figma, light, based, "icon-menu/dark").join()).toMatch(/ink total/);
    const thin = bars([5, 11, 17], 172, 172, 103, 103);
    expect(aaOnlyMisses(figma, thin, based, "icon-menu/light").join()).toMatch(/ink total/);
    expect(componentVerdict("icon-menu", figma, light, [based], [], "light").pass).toBe(true);
  });
  it("schema: baselines are keyed icon-<name>/<theme> and lie within 0.85..1.15", () => {
    const a = file.allowances[0];
    expect(validateAllowancesFile({ allowances: [{ ...a, ink_baseline: { "icon-x/light": 0.9 } }] })).toEqual([]);
    expect(validateAllowancesFile({ allowances: [{ ...a, ink_baseline: { "brand/light": 0.9 } }] }).join()).toMatch(/ink_baseline/);
    expect(validateAllowancesFile({ allowances: [{ ...a, ink_baseline: { "icon-x/light": 0.8 } }] }).join()).toMatch(/ink_baseline/);
  });
});

describe("lost or added ink shapes (ruling 1: the Figma info dot is 2 x 2 px at alpha 144, under the per-pixel 160)", () => {
  const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8")) as { allowances: AaAllowance[] };
  const figma = bars([5, 11, 17], 223, 224, 144, 144);
  const chromium = bars([5, 11, 17], 192, 255, 119, 167);
  const dot = (b: Buffer, a: number) => setPx(b, [[11, 21], [12, 21], [11, 22], [12, 22]], [30, 40, 50, a]);
  it("plant: a removed faint dot (alpha 144, no build ink over 32 there) fails", () => {
    const v = componentVerdict("icon-info", dot(figma, 144), chromium, file.allowances, [], "light");
    expect(v.pass).toBe(false);
    expect(v.guard.join()).toMatch(/lost ink shape/);
  });
  it("plant: an added faint shape fails", () => {
    expect(componentVerdict("icon-info", figma, dot(chromium, 144), file.allowances, [], "light").guard.join()).toMatch(/added ink shape/);
  });
  it("the same dot drawn in both at other coverage (144 against 119/167) passes", () => {
    expect(componentVerdict("icon-info", dot(figma, 144), dot(chromium, 120), file.allowances, [], "light").guard.join()).not.toMatch(/ink shape/);
  });
});

