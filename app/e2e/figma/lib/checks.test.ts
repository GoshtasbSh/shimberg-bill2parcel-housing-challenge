// Unit tests for the FIGMA PIXEL GATE check helpers: masks.json schema and gate rules, pixel and region diff, colour tokens, geometry coverage.
// Images are drawn in memory with pngjs and node lists are hand-written, so no design-pack file is read here.
// Session F1 made them (WP3); the F1 resume run added the opsz (D1), full-geometry (B5), mask exemption and glyph (D5) cases; F1 resume 3
// the icon-only anti-aliasing allowance (allowances.json, team lead 2026-11-06) with its guard plants.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { PNG } from "pngjs";
import { describe, expect, it } from "vitest";
type Rgba4 = [number, number, number, number];
import { focusAllSelector } from "../../../src/figma/install";
import { MASK_CAP_PCT, maskCapFor, parseControl, pngSize, specimenViewport, unreachableControls, validateMaskCaps } from "./checks";
import { MASK_CAP_CEILINGS, MASK_CAP_OVERRIDE_MAX, maskExemptions } from "./checks";
import { allowedOverflow, frameStrokeMisses, ringCornerRects, radiusMisses, strokeMisses, type BuildRadius, overflowMisses, rootSizeMisses, PASS, ringPaintMisses, TEXT_MASK_AA_PX, tileDiffMisses, tileDiffWorst, validateTileBaselines, type TextWidthRun } from "./checks";
import { iconBoxMisses, inkSpan, maskRects, paintMisses, validateComponentPaints, type ComponentPaints, segColours, TEXT_COLOUR_TOL, textColourMisses, textDecorationError, textMaskRects, textRunMisses, validateComponentIcons, validateTextWidths, type ComponentIcon, type TextRun, type TextWidthEntry } from "./checks";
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
  // V28b W4-5 (lead 2026-11-22): an empty Figma TEXT (characters "", e.g. a header cell over a switch column) has a box but no glyph;
  // it is checked for its box only. A TEXT with characters still needs its line count.
  const inPlace = dom.map((d) => (d.key === "f/Button ghost[0]" ? { ...d, box: [10, 10, 80, 36] as Rect } : d));
  it("an empty Figma TEXT is checked for its box only, not its line count", () => {
    const empty = [...nodes, node("f/Text[0]", [100, 60, 36, 16], { type: "TEXT", textLines: 1, characters: "" })];
    const built = [...inPlace, { key: "f/Text[0]", box: [100, 60, 36, 16] as Rect, textBox: null, lines: 0 }];
    expect(geometryCheck(empty, built, [0, 0, 200, 100], new Map()).misses).toEqual([]);
    const moved = built.map((d) => (d.key === "f/Text[0]" ? { ...d, box: [103, 60, 36, 16] as Rect } : d));
    expect(geometryCheck(empty, moved, [0, 0, 200, 100], new Map()).misses.join()).toMatch(/f\/Text\[0\]: want/);
  });
  it("a TEXT with characters still needs its line count", () => {
    const full = [...nodes, node("f/Note[0]", [100, 60, 36, 16], { type: "TEXT", textLines: 1, characters: "Note" })];
    const built = [...inPlace, { key: "f/Note[0]", box: [100, 60, 36, 16] as Rect, textBox: [100, 60, 36, 16] as Rect, lines: 0 }];
    expect(geometryCheck(full, built, [0, 0, 200, 100], new Map()).misses).toEqual(["f/Note[0]: 0 lines, Figma 1"]);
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
      { text: "Button", line: 0, figma: [18, 12, 45, 20], build_w: 43.84, delta_w: -1.16, dx: 0, dy: 0, size: 14, weight: 500, method: "box", label: "estimate", fill: [{ text: "Button", rgba: [255, 255, 255, 1], token: "accent/on" }], fill_src: "test" },
      { text: "Button", line: 0, figma: [18, 72, 45, 20], build_w: 43.84, delta_w: -1.16, dx: 0, dy: 0, size: 14, weight: 500, method: "box", label: "estimate", fill: [{ text: "Button", rgba: [18, 28, 34, 1], token: "text/primary" }], fill_src: "test" },
    ],
    strips: [{ rect: [70, 0, 4, 44], delta: -1.16, why: "right edge of the auto-width button" }],
    measured: "Button label 43.84 px against Figma 45 (-1.16)", reason: "wght-only Inter advance widths (decision D1)", approved_by: "team lead", approved_date: "2026-11-06",
  };
  const dom = (w: number, over: Partial<TextRun> = {}): TextRun[] => [
    { text: "Button", line: 0, box: [18, 12, 43.84, 20], size: 14, weight: 500, colours: [{ text: "Button", rgba: [255, 255, 255, 1] }] },
    { text: "Button", line: 0, box: [18, 72, w, 20], size: 14, weight: 500, colours: [{ text: "Button", rgba: [18, 28, 34, 1] }], ...over },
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
  it("F6: a computed size Chromium rounds (10.5085 for Figma's 10.508474349975586) passes; a size 0.01 px off still fails", () => {
    const fr = { ...entry, runs: entry.runs.map((r) => ({ ...r, size: 10.508474349975586 })) };
    const sized = (size: number) => dom(44).map((r) => ({ ...r, size }));
    expect(textRunMisses(fr, sized(10.5085)).join()).not.toMatch(/size/);
    expect(textRunMisses(fr, sized(10.52)).join()).toMatch(/size 10.52/);
  });
  // V28b W4-5: a Figma size is a float32 (9.295 is stored as 9.295000076293945); the build's computed 9.295 is the same size.
  it("a size equal to Figma's at float32 precision passes, a different size still fails", () => {
    const scaled: TextWidthEntry = { ...entry, runs: entry.runs.map((r) => ({ ...r, size: 9.295000076293945 })) };
    const at = (size: number) => dom(44).map((d) => ({ ...d, size }));
    expect(textRunMisses(scaled, at(9.295)).join()).not.toMatch(/size/);
    expect(textRunMisses(scaled, at(9.3)).join()).toMatch(/size 9.3 != Figma 9.295000076293945/);
  });
  it("an unrecorded run or a missing run fails", () => {
    expect(textRunMisses(entry, [...dom(44), { text: "Other", line: 0, box: [0, 0, 10, 10], size: 14, weight: 500 }]).join()).toMatch(/not recorded/);
    expect(textRunMisses(entry, dom(44).slice(0, 1)).join()).toMatch(/missing/);
  });
  it("masks are the Figma box joined with the recorded build box (whole pixels, no side margin) plus the recorded edge strips", () => {
    expect(textMaskRects(entry, dom(43.84))).toEqual([[18, 12, 45, 20], [18, 72, 45, 20], [70, 0, 4, 44]]);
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


describe("text colour per run (BUG T, team lead 2026-11-06: the text masks hid a wrong colour)", () => {
  const run = { text: "Bill2Parcel", line: 0, figma: [42, 0, 91, 24] as Rect, build_w: 91, delta_w: 0, dx: 0, dy: 0, size: 20, weight: 600, method: "box" as const, label: "estimate" as const,
    fill: [{ text: "Bill", rgba: [18, 28, 34, 1] as Rgba4, token: "text/primary" }, { text: "2", rgba: [0, 92, 83, 1] as Rgba4, token: "accent/text" }, { text: "Parcel", rgba: [18, 28, 34, 1] as Rgba4, token: "text/primary" }], fill_src: "test" };
  const entry: TextWidthEntry = { id: "TW-brand-light", kind: "text-width", target: "component:brand", theme: "light", tol_px: 0.25, label: "estimate", runs: [run], strips: [], measured: "m", reason: "r", approved_by: "team lead", approved_date: "2026-11-06" };
  const build = (two: Rgba4 = [0, 92, 83, 1], rest: Rgba4 = [18, 28, 34, 1]): TextRun[] => [{ text: "Bill2Parcel", line: 0, box: [42, 0, 91, 24], size: 20, weight: 600, colours: [{ text: "Bill", rgba: rest }, { text: "2", rgba: two }, { text: "Parcel", rgba: rest }] }];
  it("the Figma fill of every run is recorded with its source (schema)", () => {
    expect(validateTextWidths({ text_widths: [entry] })).toEqual([]);
    const { fill: _f, ...noFill } = run;
    expect(validateTextWidths({ text_widths: [{ ...entry, runs: [noFill] }] }).join()).toMatch(/fill/);
    expect(validateTextWidths({ text_widths: [{ ...entry, runs: [{ ...run, fill_src: "" }] }] }).join()).toMatch(/fill_src/);
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(file.text_widths.flatMap((e: TextWidthEntry) => e.runs).every((r: { fill?: unknown[] }) => Array.isArray(r.fill) && r.fill.length > 0)).toBe(true);
  });
  it("the right colours pass, per character (the accent 2 of the Brand)", () => {
    expect(textRunMisses(entry, build())).toEqual([]);
    expect(textColourMisses("t", run.fill, build()[0].colours)).toEqual([]);
  });
  it("plant: a wrong colour on the whole run fails (srcmark text/primary for accent/text)", () => {
    expect(textRunMisses(entry, build([18, 28, 34, 1])).join()).toMatch(/colour/);
    expect(textRunMisses(entry, build(undefined, [0, 92, 83, 1])).join()).toMatch(/colour/);
  });
  it("plant: an opacity change fails (alpha is colour alpha times every opacity up the tree)", () => {
    expect(textRunMisses(entry, build([0, 92, 83, 0.5], [18, 28, 34, 0.5])).join()).toMatch(/colour/);
  });
  it("tolerance: one 8-bit step and 0.01 alpha pass, two steps fail", () => {
    expect(TEXT_COLOUR_TOL).toEqual({ rgb: 1, alpha: 0.01 });
    expect(textRunMisses(entry, build([1, 93, 82, 1]))).toEqual([]);
    expect(textRunMisses(entry, build([2, 92, 83, 1])).join()).toMatch(/colour/);
  });
  it("a run with no captured colour, or with other characters, fails", () => {
    expect(textRunMisses(entry, [{ ...build()[0], colours: undefined }]).join()).toMatch(/no computed colour/);
    expect(textColourMisses("t", run.fill, [{ text: "Bill2Parce", rgba: [18, 28, 34, 1] }]).join()).toMatch(/characters/);
  });
  it("case and white space do not shift the pairing (text-transform uppercase labels)", () => {
    expect(textColourMisses("t", [{ text: "Bill2Parcel check", rgba: [79, 95, 103, 1], token: null }], [{ text: "BILL2PARCEL  CHECK", rgba: [79, 95, 103, 1] }])).toEqual([]);
  });
});

describe("text paint effects (checker run 10, BUG 2a and 7b: ::first-letter colour, underline, shadow, stroke, filter passed)", () => {
  const fill = [{ text: "Passed", rgba: [23, 102, 63, 1] as Rgba4, token: "status/good-text" }];
  const seg = (fx?: string[]) => [{ text: "Passed", rgba: [23, 102, 63, 1] as Rgba4, ...(fx ? { fx } : {}) }];
  it("no effect passes (no gated Figma text has a decoration or an effect)", () => {
    expect(textColourMisses("t", fill, seg())).toEqual([]);
    expect(textColourMisses("t", fill, seg([]))).toEqual([]);
  });
  it("plant: a ::first-letter colour fails", () => {
    expect(textColourMisses("t", fill, seg(["::first-letter color rgb(0, 92, 83)"])).join()).toMatch(/first-letter/);
  });
  it("plant: text-shadow, text stroke, filter and blend each fail", () => {
    for (const fx of ["text-shadow rgb(0, 92, 83) 0px 0px 2px", "-webkit-text-stroke-width 0.6px", "filter brightness(1.8)", "mix-blend-mode multiply"])
      expect(textColourMisses("t", fill, seg([fx])).join(), fx).toMatch(/text effect/);
  });
  it("plant: an underline where Figma draws none fails", () => {
    expect(textColourMisses("t", fill, seg(["text-decoration-line underline"])).join()).toMatch(/decoration underline at "p".*Figma none/);
  });
  // F5r (project lead ruling A, 2026-11-08): W frames draw Figma textDecoration (strings/ base style and range overrides); each character's
  // computed text-decoration-line must equal its run's Figma decoration (UNDERLINE underline, STRIKETHROUGH line-through, NONE none).
  describe("text decoration per character (F5r ruling A)", () => {
    const g: Rgba4 = [18, 28, 34, 1];
    const dfill = [{ text: "6 stories", rgba: g, token: null, decoration: "STRIKETHROUGH" as const }, { text: " to 3", rgba: g, token: null }];
    it("pass: the build strikes exactly the Figma STRIKETHROUGH characters", () => {
      expect(textColourMisses("t", dfill, [{ text: "6 stories", rgba: g, fx: ["text-decoration-line line-through"] }, { text: " to 3", rgba: g }])).toEqual([]);
      expect(textColourMisses("t", [{ text: "§ 7", rgba: g, token: null, decoration: "UNDERLINE" }], [{ text: "§ 7", rgba: g, fx: ["text-decoration-line underline"] }])).toEqual([]);
      expect(textColourMisses("t", [{ text: "a", rgba: g, token: null, decoration: "NONE" }], [{ text: "a", rgba: g }])).toEqual([]);
    });
    it("missing: Figma strikes, the build does not", () => {
      expect(textColourMisses("t", dfill, [{ text: "6 stories to 3", rgba: g }]).join()).toMatch(/decoration none at "6".*Figma line-through/);
    });
    it("extra: the build strikes characters Figma leaves plain", () => {
      expect(textColourMisses("t", dfill, [{ text: "6 stories to 3", rgba: g, fx: ["text-decoration-line line-through"] }]).join()).toMatch(/decoration line-through at "t".*Figma none/);
    });
    it("wrong: underline where Figma strikes", () => {
      expect(textColourMisses("t", dfill, [{ text: "6 stories", rgba: g, fx: ["text-decoration-line underline"] }, { text: " to 3", rgba: g }]).join()).toMatch(/decoration underline at "6".*Figma line-through/);
    });
    it("a decoration never hides another effect", () => {
      expect(textColourMisses("t", dfill, [{ text: "6 stories", rgba: g, fx: ["text-decoration-line line-through", "filter blur(1px)"] }, { text: " to 3", rgba: g }]).join()).toMatch(/text effect filter/);
    });
    it("schema: a fill decoration must be UNDERLINE, STRIKETHROUGH or NONE", () => {
      expect(textDecorationError({ decoration: "OVERLINE" })).toMatch(/decoration/);
      expect(textDecorationError({ decoration: "UNDERLINE" })).toBeNull();
      expect(textDecorationError({})).toBeNull();
    });
  });
  it("segColours keeps the effects of each segment", () => {
    expect(segColours([{ text: "a", fill: "rgb(1, 2, 3)", opacity: 1, fx: ["filter blur(1px)"] }])[0].fx).toEqual(["filter blur(1px)"]);
    expect(segColours([{ text: "a", fill: "rgb(1, 2, 3)", opacity: 1 }])[0].fx).toBeUndefined();
  });
});

/** A component specimen: an opaque bg with a transparent icon render composited at (ox, oy) and a text block at x 40. */
function composite(icon: Buffer, ox: number, oy: number, bg: [number, number, number] = [30, 42, 48], text: [number, number, number] = [201, 211, 216]): Buffer {
  const ic = PNG.sync.read(icon);
  const p = new PNG({ width: 60, height: 30 });
  for (let y = 0; y < 30; y++) for (let x = 0; x < 60; x++) {
    const i = (y * 60 + x) * 4;
    let c = [...bg];
    if (x >= 40 && x < 56 && y >= 10 && y < 20) c = [...text];
    const ix = x - ox, iy = y - oy;
    if (ix >= 0 && iy >= 0 && ix < ic.width && iy < ic.height) {
      const j = (iy * ic.width + ix) * 4, a = ic.data[j + 3] / 255;
      c = c.map((v, k) => Math.round(v * (1 - a) + ic.data[j + k] * a));
    }
    p.data[i] = c[0]; p.data[i + 1] = c[1]; p.data[i + 2] = c[2]; p.data[i + 3] = 255;
  }
  return PNG.sync.write(p);
}

describe("icons inside components (ruling 2b, team lead 2026-11-06: stamp--kind-proxy dark)", () => {
  const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8")) as { allowances: AaAllowance[]; component_icons: ComponentIcon[] };
  const ink: [number, number, number] = [201, 211, 216];
  const ci: ComponentIcon = { id: "CI-test", target: "component:stamp--kind-proxy", theme: "dark", icon: "icon-menu", box: [3, 2, 26, 26], ink: [...ink, 1], ink_token: "stamp/text", src: "test", measured: "m", reason: "r", approved_by: "team lead", approved_date: "2026-11-06" };
  const figma = composite(bars([5, 11, 17], 200, 200, 144, 144, ink), 4, 3);
  const chromium = composite(bars([5, 11, 17], 140, 255, 119, 167, ink), 4, 3);
  it("schema: the committed component_icons pass; an entry needs a whole-pixel box, the ink, its source and the approval", () => {
    expect(validateComponentIcons(file)).toEqual([]);
    expect(file.component_icons.length).toBeGreaterThan(0);
    expect(validateComponentIcons({ component_icons: [ci] })).toEqual([]);
    for (const [k, v, re] of [["icon", "stamp", /icon/], ["box", [3.5, 2, 26, 26], /box/], ["src", "", /src/], ["approved_by", "PENDING", /PENDING/], ["target", "frame:d1", /target/]] as const)
      expect(validateComponentIcons({ component_icons: [{ ...ci, [k]: v }] }).join(), k).toMatch(re);
  });
  it("stroke anti-aliasing of the icon inside an opaque component fails the plain 0.5% cap and passes under the icon guard", () => {
    // Figma rows 200/200 against Chromium 140/255 (same ink total), as the layers icon of the proxy stamp differs by up to 74 per channel.
    expect(componentVerdict("stamp--kind-proxy", figma, chromium, file.allowances, [], "dark").pass).toBe(false);
    expect(iconBoxMisses(figma, chromium, ci, file.allowances)).toEqual([]);
    expect(componentVerdict("stamp--kind-proxy", figma, chromium, file.allowances, [], "dark", [ci])).toMatchObject({ pass: true, guard: [], allowance: "icon-aa" });
  });
  it("plant: a wrong icon inside the component (one bar missing) fails", () => {
    const wrong = composite(bars([5, 11], 140, 255, 119, 167, ink), 4, 3);
    const v = componentVerdict("stamp--kind-proxy", figma, wrong, file.allowances, [], "dark", [ci]);
    expect(v.pass).toBe(false);
    expect(v.guard.join()).toMatch(/lost ink|ink total/);
  });
  it("plant: the icon in a wrong colour fails (accent/text for stamp/text)", () => {
    const v = componentVerdict("stamp--kind-proxy", figma, composite(bars([5, 11, 17], 140, 255, 119, 167, [111, 211, 194]), 4, 3), file.allowances, [], "dark", [ci]);
    expect(v.pass).toBe(false);
    expect(v.guard.join()).toMatch(/ink colour|ink total/);
  });
  it("plant: a shifted icon fails; a change outside the icon box is still diffed", () => {
    expect(componentVerdict("stamp--kind-proxy", figma, composite(bars([5, 11, 17], 140, 255, 119, 167, ink), 5, 3), file.allowances, [], "dark", [ci]).pass).toBe(false);
    expect(componentVerdict("stamp--kind-proxy", figma, composite(bars([5, 11, 17], 200, 200, 144, 144, ink), 4, 3, undefined, [111, 211, 194]), file.allowances, [], "dark", [ci]).pass).toBe(false);
  });
  it("plant: a wrong component background under the icon fails", () => {
    expect(iconBoxMisses(figma, composite(bars([5, 11, 17], 140, 255, 119, 167, ink), 4, 3, [40, 52, 58]), ci, file.allowances).join()).toMatch(/background/);
  });  it("BUG 5 (checker run 10): every icon inside a gated component case has an entry (stamps, seal, clause quote, trace chain)", () => {
    const has = (t: string, th: string, icon: string) => file.component_icons.some((c) => c.target === t && c.theme === th && c.icon === icon);
    for (const [k, icon] of [["not-passed", "icon-circle-slash"], ["passed", "icon-check-circle"], ["not-backtested", "icon-circle-dashed"], ["estimate", "icon-info"], ["proxy", "icon-layers"], ["illustrative", "icon-sparkles"]] as const)
      for (const th of ["light", "dark"]) expect(has(`component:stamp--kind-${k}`, th, icon), `${k} ${th}`).toBe(true);
    for (const th of ["light", "dark"]) expect(has("component:seal-run-check", th, "icon-circle-slash"), `seal ${th}`).toBe(true);
    for (const th of ["light", "dark"]) expect(has("component:clause-quote", th, "icon-check-circle"), `clause ${th}`).toBe(true);
    expect(file.component_icons.filter((c) => c.target === "component:trace-chain" && c.theme === "light").length).toBe(7);
  });
  it("an entry's measured ink_baseline replaces the standalone icon baseline (opaque unmix reads less ink than a transparent render)", () => {
    const thin = composite(bars([5, 11, 17], 120, 230, 100, 150, ink), 4, 3);
    expect(iconBoxMisses(figma, thin, ci, file.allowances).join()).toMatch(/ink total/);
    expect(iconBoxMisses(figma, thin, { ...ci, ink_baseline: 0.9 }, file.allowances).join()).not.toMatch(/ink total/);
    expect(validateComponentIcons({ component_icons: [{ ...ci, ink_baseline: 0.5 }] }).join()).toMatch(/ink_baseline/);
  });
  it("an icon on a transparent part of the component (trace-chain chevrons) is gated on the straight-alpha crop", () => {
    const icon = bars([5, 11, 17], 200, 200, 144, 144, ink), clear = (b: Buffer) => { const p = PNG.sync.read(b); const o = new PNG({ width: 40, height: 30 }); PNG.bitblt(p, o, 0, 0, p.width, p.height, 4, 3); return PNG.sync.write(o); };
    const t = { ...ci, box: [3, 2, 26, 26] as Rect };
    expect(iconBoxMisses(clear(icon), clear(bars([5, 11, 17], 140, 255, 119, 167, ink)), t, file.allowances)).toEqual([]);
    expect(iconBoxMisses(clear(icon), clear(bars([5, 11, 17], 140, 255, 119, 167, [111, 211, 194])), t, file.allowances).join()).toMatch(/ink colour/);
    expect(iconBoxMisses(clear(icon), clear(bars([5, 11], 140, 255, 119, 167, ink)), t, file.allowances).join()).toMatch(/lost ink|ink total/);
  });
});

describe("component paints (checker run 10, BUG 7d: a close token swap on a border or fill passed the pixel diff)", () => {
  const entry: ComponentPaints = { target: "component:stamp--kind-passed", theme: "light", src: "REST page_11-2.json 13:40", paints: [
    { rgba: [23, 102, 63, 1], token: "status/good-text", nodes: ["stroke 13:40"] }, { rgba: [232, 245, 238, 1], token: "status/good-bg", nodes: ["fill 13:40"] }, { rgba: [76, 195, 177, 0.5], token: "accent/default", nodes: ["fill 1:2"] }] };
  const p = (value: string, opacity = 1, prop = "stroke") => ({ el: "rect", prop, value, opacity });
  it("schema: the committed list passes and covers every gated non-icon case", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(validateComponentPaints(file)).toEqual([]);
    // 48 F1 cases plus map-florida-counties light and dark (F3 run 10, H2: the map specimen is gated whole).
    expect(file.component_paints.filter((e: ComponentPaints) => e.target.startsWith("component:")).length).toBe(50);
    expect(file.component_paints.filter((e: ComponentPaints) => e.target === "frame:spec-focus-states").length).toBe(2);
    expect(validateComponentPaints({ component_paints: [{ ...entry, src: "" }] }).join()).toMatch(/src/);
    expect(validateComponentPaints({ component_paints: [{ ...entry, paints: [{ rgba: [1, 2], token: null, nodes: [] }] }] }).join()).toMatch(/rgba/);
  });
  it("every build paint that Figma uses passes; transparent paints are ignored", () => {
    expect(paintMisses(entry, [p("rgb(23, 102, 63)"), p("rgb(232, 245, 238)", 1, "fill"), p("rgba(0, 0, 0, 0)", 1, "background-color"), p("rgb(1, 2, 3)", 0, "fill")])).toEqual([]);
  });
  it("element opacity folds into the alpha (the disabled Size M button at 0.5)", () => {
    expect(paintMisses(entry, [p("rgb(76, 195, 177)", 0.5, "background-color")])).toEqual([]);
    expect(paintMisses(entry, [p("rgb(76, 195, 177)", 1, "background-color")]).join()).toMatch(/not a Figma paint/);
  });
  it("plant: the passed stamp edge in accent/text for status/good-text fails; one 8-bit step passes, two fail", () => {
    expect(paintMisses(entry, [p("rgb(0, 92, 83)")]).join()).toMatch(/rect stroke rgba\(0,92,83,1\)/);
    expect(paintMisses(entry, [p("rgb(24, 101, 63)")])).toEqual([]);
    expect(paintMisses(entry, [p("rgb(25, 102, 63)")]).join()).toMatch(/not a Figma paint/);
  });
  it("box-shadow colours are each checked", () => {
    expect(paintMisses(entry, [p("rgb(23, 102, 63) 0px 0px 0px 1px, rgb(9, 9, 9) 0px 1px 2px 0px", 1, "box-shadow")]).join()).toMatch(/rgba\(9,9,9,1\)/);
  });
});

// F1 gate tightening (team lead 2026-11-06, run 11): text runs gated on x and y, masks narrowed to the Figma box plus the measured shift,
// edge strips only over the measured shift, a per-tile raw diff that sees corner-radius and edge changes, the painted focus ring, and
// component growth (overflow of the pinned specimen box).
describe("gate tightening (F1 run 11)", () => {
  const run = (over: Partial<TextWidthRun> = {}): TextWidthRun => ({ text: "Button", line: 0, figma: [18, 12, 45, 20], build_w: 43.84, delta_w: -1.16, dx: 0, dy: -0.5, size: 14, weight: 500, method: "box", label: "estimate", fill: [{ text: "Button", rgba: [255, 255, 255, 1], token: "accent/on" }], fill_src: "test", ...over });
  const entry = (runs: TextWidthRun[], strips: TextWidthEntry["strips"] = []): TextWidthEntry => ({ id: "TW-x", kind: "text-width", target: "component:button--kind-ghost-size-l", theme: "light", tol_px: 0.25, label: "estimate", runs, strips, measured: "m", reason: "r", approved_by: "team lead", approved_date: "2026-11-06" });
  // The build's Range box is the content area (17 px for 14/20 Inter), centred 0.5 px above the Figma line box (dy -0.5).
  const dom = (x = 18, y = 13, w = 43.84): TextRun[] => [{ text: "Button", line: 0, box: [x, y, w, 17], size: 14, weight: 500, colours: [{ text: "Button", rgba: [255, 255, 255, 1] }] }];
  it("a run at its recorded x and centre-y offset passes", () => {
    expect(textRunMisses(entry([run()]), dom())).toEqual([]);
    expect(textRunMisses(entry([run()]), dom(18.2, 13.2))).toEqual([]);
  });
  it("plant: a label moved +2 px in x fails; moved +1.5 px in y fails", () => {
    expect(textRunMisses(entry([run()]), dom(20)).join()).toMatch(/x 20\.00/);
    expect(textRunMisses(entry([run()]), dom(18, 14.5)).join()).toMatch(/centre y/);
  });
  it("schema: dx and dy are required and bounded (dx by the entry's summed deltas + 0.5, dy by 0.75)", () => {
    expect(validateTextWidths({ text_widths: [entry([run()])] })).toEqual([]);
    const { dx: _dx, ...noDx } = run();
    expect(validateTextWidths({ text_widths: [entry([noDx as TextWidthRun])] }).join()).toMatch(/dx/);
    expect(validateTextWidths({ text_widths: [entry([run({ dx: 2 })])] }).join()).toMatch(/dx 2/);
    expect(validateTextWidths({ text_widths: [entry([run({ dy: 1 })])] }).join()).toMatch(/dy 1/);
  });
  it("run 13 (bug 3): no half-pixel layout snap in the dx bound; the seal runs sit at the Figma x (dx 0)", () => {
    // delta_w -1.16: the old bound was 1.16 + 0.5 = 1.66, so a dx of 1.5 (a text 1.5 px off) passed the schema.
    expect(validateTextWidths({ text_widths: [entry([run({ dx: 1.5 })])] }).join()).toMatch(/dx 1\.5/);
    expect(validateTextWidths({ text_widths: [entry([run({ dx: -0.5, delta_w: 0.08 })])] }).join()).toMatch(/dx -0\.5/);
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    const seal = file.text_widths.filter((e: TextWidthEntry) => e.target === "component:seal-run-check");
    expect(seal).toHaveLength(2);
    expect(seal.flatMap((e: TextWidthEntry) => e.runs.map((r) => r.dx))).toEqual([0, 0, 0, 0, 0, 0]);
  });
  it("the mask is the Figma box plus the recorded shift only (not the union with a moved build box)", () => {
    const e = entry([run()]);
    const want = textMaskRects(e, dom());
    expect(want).toEqual([[18 - TEXT_MASK_AA_PX, 12, 45 + 2 * TEXT_MASK_AA_PX, 20]]);
    expect(textMaskRects(e, dom(20, 15))).toEqual(want);
    expect(textMaskRects(entry([run({ dx: -1.4, delta_w: 0.3 })]), dom())).toEqual([[16 - TEXT_MASK_AA_PX, 12, 47 + 2 * TEXT_MASK_AA_PX, 20]]);
  });
  it("schema: an edge strip is at most ceil(|delta|) + 2 px wide (a corner-arc row of 2 rows at most + 12) and never the full radius-wide, full-height box", () => {
    const s = (rect: Rect, delta = -1.16) => ({ rect, delta, why: "right edge" });
    expect(validateTextWidths({ text_widths: [entry([run()], [s([70, 2, 3, 40])])] })).toEqual([]);
    expect(validateTextWidths({ text_widths: [entry([run()], [s([68, 0, 13, 44])])] }).join()).toMatch(/strip/);
    expect(validateTextWidths({ text_widths: [entry([run()], [s([71, 0, 9, 1])])] })).toEqual([]);
    expect(validateTextWidths({ text_widths: [entry([run()], [s([60, 0, 20, 1])])] }).join()).toMatch(/corner-arc/);
  });
  // A 40 x 30 opaque box whose corners are cut on a radius r (coverage per pixel), on a transparent ground.
  const rounded = (r: number, w = 40, h = 30): Buffer => {
    const p = new PNG({ width: w, height: h });
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let cov = 0;
      for (let sy = 0; sy < 4; sy++) for (let sx = 0; sx < 4; sx++) {
        const px = x + (sx + 0.5) / 4, py = y + (sy + 0.5) / 4;
        const cx = Math.min(Math.max(px, r), w - r), cy = Math.min(Math.max(py, r), h - r);
        if ((px - cx) ** 2 + (py - cy) ** 2 <= r * r) cov++;
      }
      const i = (y * w + x) * 4;
      p.data[i] = 40; p.data[i + 1] = 60; p.data[i + 2] = 80; p.data[i + 3] = Math.round((255 * cov) / 16);
    }
    return PNG.sync.write(p);
  };
  it("plant: a +2 px corner radius (anti-aliased edge pixels pixelmatch skips) fails the tile check; the same image passes", () => {
    expect(diffImages(rounded(12), rounded(14), [], []).pct).toBeLessThan(PASS.framePct);
    expect(tileDiffMisses(rounded(12), rounded(12), [])).toEqual([]);
    expect(tileDiffWorst(rounded(12), rounded(14), [])!.sum).toBeGreaterThan(5);
    expect(tileDiffMisses(rounded(12), rounded(14), []).join()).toMatch(/tile/);
    expect(tileDiffMisses(rounded(6), rounded(8), []).join()).toMatch(/tile/);
    // A recorded baseline (Figma against Chromium corner coverage) still leaves the plant red.
    expect(tileDiffMisses(rounded(12), rounded(14), [], 2.4).join()).toMatch(/baseline 2.4/);
  });
  it("zero-mean anti-aliasing noise (+-12 alpha on alternate edge pixels) stays under the margin; a masked corner is not counted", () => {
    const noisy = PNG.sync.read(rounded(12));
    let flip = 1;
    for (let i = 3; i < noisy.data.length; i += 4) if (noisy.data[i] > 12 && noisy.data[i] < 243) { noisy.data[i] += 12 * flip; flip = -flip; }
    expect(tileDiffMisses(rounded(12), PNG.sync.write(noisy), [])).toEqual([]);
    expect(tileDiffMisses(rounded(12), rounded(14), [[0, 0, 40, 30]])).toEqual([]);
  });
  it("the committed tile_baselines pass the schema and cover the 50 gated non-icon component cases", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(validateTileBaselines(file)).toEqual([]);
    // 48 F1 cases plus map-florida-counties light and dark (F3 run 10, H2).
    expect(Object.keys(file.tile_baselines).filter((k) => k.startsWith("component:"))).toHaveLength(50);
    // F1 run 13 (bug 2): and the two spec-frame cases (the frame gate runs the tile check too).
    // Later F sessions add their own measured frame baselines (team lead 2026-11-08, "F2/F5 text width"); the schema check above
    // bounds every entry, so here the F1 pair must stay and every frame key names one frame in both themes.
    const frames = Object.keys(file.tile_baselines).filter((k) => k.startsWith("frame:"));
    expect(frames).toEqual(expect.arrayContaining(["frame:spec-focus-states/dark", "frame:spec-focus-states/light"]));
    for (const k of frames) expect(frames, `${k} needs both themes`).toContain(k.replace(/\/(dark|light)$/, (_, t: string) => (t === "dark" ? "/light" : "/dark")));
  });
  it("run 13 (bug 2): frame baselines are keyed frame:<slug>/<theme>, 0 to 6", () => {
    expect(validateTileBaselines({ tile_baselines: { "frame:spec-focus-states/dark": 1.51 } })).toEqual([]);
    expect(validateTileBaselines({ tile_baselines: { "frame:spec-focus-states/dark": 9 } }).join()).toMatch(/0 to 6/);
    expect(validateTileBaselines({ tile_baselines: { "spec-focus-states/dark": 1 } }).join()).toMatch(/tile_baselines/);
    // A frame-sized image: a 13 px bottom radius on a 10 px one (a button corner of the spec frame) is over baseline 1.51 + 1.
    expect(tileDiffMisses(rounded(10, 40, 30), rounded(13, 40, 30), [], 1.51).join()).toMatch(/tile/);
  });
  it("schema: tile baselines are keyed component:<name>/<theme>, 0 to 6", () => {
    expect(validateTileBaselines({ tile_baselines: { "component:clause-quote/light": 2.41 } })).toEqual([]);
    expect(validateTileBaselines({ tile_baselines: { "clause-quote/light": 2.41 } }).join()).toMatch(/tile_baselines/);
    expect(validateTileBaselines({ tile_baselines: { "component:clause-quote/light": 9 } }).join()).toMatch(/tile_baselines/);
    expect(validateTileBaselines({}).join()).toMatch(/no tile_baselines/);
  });
  // A ring box at [4, 4, 32, 22] on a 40 x 30 canvas: a 2 px core inside it, a 2 px halo outside it.
  const ringPng = (core: [number, number, number] | null, halo: [number, number, number] | null): Buffer => {
    const p = new PNG({ width: 40, height: 30 });
    for (let y = 0; y < 30; y++) for (let x = 0; x < 40; x++) {
      const inside = (m: number) => x >= 4 - m && x < 36 + m && y >= 4 - m && y < 26 + m;
      const c = core && inside(0) && !inside(-2) ? core : halo && inside(2) && !inside(0) ? halo : [200, 210, 220];
      const i = (y * 40 + x) * 4;
      p.data[i] = c[0]; p.data[i + 1] = c[1]; p.data[i + 2] = c[2]; p.data[i + 3] = 255;
    }
    return PNG.sync.write(p);
  };
  it("the painted ring: core and halo colours along every straight edge; a hidden ring or a missing halo fails", () => {
    const core: Rgba4 = [24, 39, 45, 1], halo: Rgba4 = [255, 255, 255, 1];
    expect(ringPaintMisses(ringPng([24, 39, 45], [255, 255, 255]), [4, 4, 32, 22], 9, core, halo)).toEqual([]);
    expect(ringPaintMisses(ringPng(null, null), [4, 4, 32, 22], 9, core, halo).join()).toMatch(/core/);
    expect(ringPaintMisses(ringPng([24, 39, 45], null), [4, 4, 32, 22], 9, core, halo).join()).toMatch(/halo/);
  });
  it("component growth: content past the pinned specimen box fails beyond the recorded positive text delta", () => {
    expect(overflowMisses({ left: 0, top: 0, right: 0.27, bottom: 0, scrollW: 0, scrollH: 0 }, 0.27)).toEqual([]);
    expect(overflowMisses({ left: 0, top: 0, right: 4.84, bottom: 0, scrollW: 5, scrollH: 0 }, 0).join()).toMatch(/right 4\.84/);
    // A Figma text box that itself lies past the frame edge (futures strip bracket label, Figma y -2.88) explains that much on its side.
    const lim = allowedOverflow(entry([run({ figma: [254, -2.88, 60, 16], delta_w: -0.8 })]), 360, 109);
    expect(lim.top).toBeCloseTo(2.88);
    expect(overflowMisses({ left: 0, top: 2.88, right: 0, bottom: 0, scrollW: 0, scrollH: 0 }, lim)).toEqual([]);
    expect(overflowMisses({ left: 0, top: 2.88, right: 0, bottom: 3, scrollW: 0, scrollH: 0 }, lim).join()).toMatch(/bottom 3/);
    expect(overflowMisses({ left: 0, top: 0, right: 0, bottom: 0, scrollW: 0, scrollH: 2 }, 0).join()).toMatch(/scroll/);
  });
  it("size change: a component is its recorded Figma box plus the recorded text delta; a padding change that cancels the delta fails", () => {
    const e = { ...entry([run({ delta_w: -1 })]), box: { w: 294.5, h: 30.5, auto: true, src: "t", label: "estimate" as const } };
    expect(rootSizeMisses({ w: 293.5, h: 30.5 }, e)).toEqual([]);
    expect(rootSizeMisses({ w: 294.5, h: 30.5 }, e).join()).toMatch(/component box 294\.50x30\.50/);
    expect(rootSizeMisses({ w: 293.5, h: 32.5 }, e).join()).toMatch(/component box/);
    expect(rootSizeMisses({ w: 18, h: 18 }, { ...e, box: { ...e.box, w: 18, h: 18, auto: false } })).toEqual([]);
    expect(rootSizeMisses({ w: 520, h: 240 }, entry([run()]))).toEqual([]);
    expect(validateTextWidths({ text_widths: [e] })).toEqual([]);
    expect(validateTextWidths({ text_widths: [{ ...e, box: { w: 1, h: 1 } }] }).join()).toMatch(/box must be/);
  });
  it("focus-all derives its rules from the production :focus-visible rules (no CSS copy)", () => {
    expect(focusAllSelector(":focus-visible")).toBe('[data-figma-state="focus-all"] [data-focus-specimen]');
    expect(focusAllSelector(":is(.btn,.stamp):focus-visible::after")).toBe('[data-figma-state="focus-all"] :is(.btn,.stamp)[data-focus-specimen]::after');
    expect(focusAllSelector(".a:hover, .b:focus-visible")).toBe('[data-figma-state="focus-all"] .b[data-focus-specimen]');
    expect(focusAllSelector(".a:hover")).toBeNull();
  });
});

// F1 run 13 (bug 1): the edge strips hide the edge they move, so a border colour or corner radius error there passed. Each element's border
// sides and SVG strokes are now checked against its own Figma node (allowances.json component_paints strokes), and its corner radii
// against the Figma cornerRadius of that node.
describe("own-node strokes and radii (F1 run 13, bug 1)", () => {
  const entry: ComponentPaints = { target: "component:tier-chip--tier-3", theme: "light", src: "t", paints: [
    { rgba: [255, 255, 255, 1], token: "bg/surface", nodes: ["fill 13:51"] }, { rgba: [201, 211, 216, 1], token: "line/strong", nodes: ["stroke 13:51"] },
    { rgba: [174, 187, 195, 1], token: "tier/3", nodes: ["fill 13:52"] }, { rgba: [128, 143, 151, 1], token: "line/control", nodes: ["stroke 13:52"] }],
  strokes: [{ el: "span.tierchip", nodes: ["13:51"], radius: 6 }, { el: "i", nodes: ["13:52"], radius: 3 }] };
  const sides = (el: string, c: string, over: Record<string, string> = {}) => ["top", "right", "bottom", "left"].map((s) => ({ el, prop: `border-${s}-color`, value: over[s] ?? c, opacity: 1 }));
  const good = [...sides("span.tierchip.t-3", "rgb(201, 211, 216)"), ...sides("i", "rgb(128, 143, 151)")];
  it("the approved build passes; a transparent border on a row-less element is fine, a visible one is not", () => {
    expect(strokeMisses(entry, good)).toEqual([]);
    expect(strokeMisses(entry, [...good, ...sides("button.btn.ghost", "rgba(0, 0, 0, 0)")])).toEqual([]);
    expect(strokeMisses(entry, [...good, ...sides("button.btn.ghost", "rgb(1, 2, 3)")]).join()).toMatch(/button\.btn\.ghost/);
  });
  it("plant: .tierchip.t-3{border-right-color: bg-surface} fails (a Figma paint of the case, but not the stroke of its node)", () => {
    const planted = [...sides("span.tierchip.t-3", "rgb(201, 211, 216)", { right: "rgb(255, 255, 255)" }), ...sides("i", "rgb(128, 143, 151)")];
    expect(strokeMisses(entry, planted).join()).toMatch(/span\.tierchip\.t-3 border-right-color/);
  });
  it("plant: the same with line-control (the stroke of the swatch, not of the chip) fails", () => {
    const planted = [...sides("span.tierchip.t-3", "rgb(201, 211, 216)", { right: "rgb(128, 143, 151)" }), ...sides("i", "rgb(128, 143, 151)")];
    expect(strokeMisses(entry, planted).join()).toMatch(/span\.tierchip\.t-3 border-right-color/);
  });
  it("plant: a transparent side, a missing side, or a missing stroke fails", () => {
    expect(strokeMisses(entry, [...sides("span.tierchip.t-3", "rgb(201, 211, 216)", { left: "rgba(0, 0, 0, 0)" }), ...sides("i", "rgb(128, 143, 151)")]).join()).toMatch(/border-left-color/);
    expect(strokeMisses(entry, [...sides("span.tierchip.t-3", "rgb(201, 211, 216)").slice(0, 3), ...sides("i", "rgb(128, 143, 151)")]).join()).toMatch(/4 sides|sides/);
    expect(strokeMisses(entry, sides("i", "rgb(128, 143, 151)")).join()).toMatch(/span\.tierchip/);
  });
  it("the longest row wins (trace-step.end has its own stroke)", () => {
    const e: ComponentPaints = { ...entry, paints: [...entry.paints, { rgba: [0, 92, 83, 1], token: "accent/text", nodes: ["stroke 14:91"] }], strokes: [{ el: "div.trace-step", nodes: ["13:51"], radius: 10 }, { el: "div.trace-step.end", nodes: ["14:91"], radius: 10 }] };
    const step = sides("div.trace-step", "rgb(201, 211, 216)");
    expect(strokeMisses(e, [...step, ...sides("div.trace-step.end", "rgb(0, 92, 83)")])).toEqual([]);
    expect(strokeMisses(e, [...step, ...sides("div.trace-step.end", "rgb(201, 211, 216)")]).join()).toMatch(/trace-step\.end/);
    expect(strokeMisses(e, [...sides("div.trace-step", "rgb(0, 92, 83)"), ...sides("div.trace-step.end", "rgb(0, 92, 83)")]).join()).toMatch(/trace-step border/);
  });
  it("SVG strokes are checked per element name too (the stamp edge rect against its own node)", () => {
    const e: ComponentPaints = { target: "component:stamp--kind-passed", theme: "light", src: "t", paints: [{ rgba: [23, 102, 63, 1], token: "status/good-text", nodes: ["stroke 13:7"] }, { rgba: [142, 162, 173, 1], token: "stamp/line", nodes: ["stroke 13:2"] }], strokes: [{ el: "rect", nodes: ["13:7"], radius: 6 }] };
    expect(strokeMisses(e, [{ el: "rect", prop: "stroke", value: "rgb(23, 102, 63)", opacity: 1 }])).toEqual([]);
    expect(strokeMisses(e, [{ el: "rect", prop: "stroke", value: "rgb(142, 162, 173)", opacity: 1 }]).join()).toMatch(/rect stroke/);
    expect(strokeMisses(e, []).join()).toMatch(/no stroke/);
  });
  const r = (el: string, v: number[], w = 100, h = 28, kind: BuildRadius["kind"] = "css"): BuildRadius => ({ el, kind, r: v, w, h });
  it("radii: all four corners must be the Figma cornerRadius (clamped to half the box)", () => {
    expect(radiusMisses(entry, [r("span.tierchip.t-3", [6, 6, 6, 6]), r("i", [3, 3, 3, 3], 12, 12)])).toEqual([]);
    expect(radiusMisses(entry, [r("span.tierchip.t-3", [999, 999, 999, 999])]).join()).toMatch(/radius/);
    expect(radiusMisses({ ...entry, strokes: [{ el: "span.srcmark", nodes: [], radius: 9 }] }, [r("span.srcmark", [9, 9, 9, 9], 18, 18)])).toEqual([]);
    expect(radiusMisses({ ...entry, strokes: [{ el: "span.srcmark", nodes: [], radius: 9 }] }, [r("span.srcmark", [100, 100, 100, 100], 18, 18)])).toEqual([]);
  });
  it("plant: .btn.secondary.m right radii 12 (Figma 10) fails; one corner of 13 fails; an element with no row is not constrained", () => {
    const e: ComponentPaints = { ...entry, strokes: [{ el: "button.btn.secondary", nodes: [], radius: 10 }] };
    expect(radiusMisses(e, [r("button.btn.secondary.m", [10, 12, 12, 10], 100, 36)]).join()).toMatch(/top-right.*12/);
    expect(radiusMisses(e, [r("button.btn.secondary.m", [10, 10, 13, 10], 100, 36)]).join()).toMatch(/bottom-right.*13/);
    expect(radiusMisses(e, [r("button.btn.secondary.m", [10, 10, 10, 10], 100, 36), r("span", [0, 0, 0, 0])])).toEqual([]);
  });
  it("radii: a clip-path round radius and an SVG rect radius (rx + half the stroke) are held to the Figma radius too", () => {
    const e: ComponentPaints = { ...entry, strokes: [{ el: "rect", nodes: ["13:51"], radius: 6 }] };
    expect(radiusMisses(e, [r("rect", [6, 6, 6, 6], 50, 30, "svg")])).toEqual([]);
    expect(radiusMisses(e, [r("rect", [8, 8, 8, 8], 50, 30, "svg")]).join()).toMatch(/radius/);
    expect(radiusMisses(e, [r("svg", [6, 6, 6, 6], 50, 30, "clip")])).toEqual([]);
    expect(radiusMisses(e, [r("svg", [3, 3, 3, 3], 50, 30, "clip")]).join()).toMatch(/clip/);
  });
  it("schema: a strokes row names an el, lists only stroke nodes of the entry, and gives a numeric radius", () => {
    const f = (strokes: unknown) => validateComponentPaints({ component_paints: [{ ...entry, strokes }] }).join();
    expect(f(entry.strokes)).toBe("");
    expect(f([{ el: "i", nodes: ["99:9"], radius: 3 }])).toMatch(/99:9/);
    expect(f([{ nodes: ["13:51"] }])).toMatch(/el or node/);
    expect(f([{ el: "i", nodes: [], radius: "3" }])).toMatch(/radius/);
  });
  it("the committed allowances.json: every gated non-icon case has strokes rows that pass the schema", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(validateComponentPaints(file)).toEqual([]);
    for (const e of file.component_paints as ComponentPaints[]) expect(Array.isArray(e.strokes), `${e.target} ${e.theme}`).toBe(true);
  });
  // The frame gate: a keyed element is held to the stroke of its own Figma node (keys/ id), not to any paint of the frame.
  const fe: ComponentPaints = { target: "frame:spec-focus-states", theme: "light", src: "t", paints: [
    { rgba: [0, 117, 106, 1], token: "accent/default", nodes: ["stroke 62:2879"] }, { rgba: [255, 255, 255, 1], token: "bg/surface", nodes: ["fill 62:2883"] },
    { rgba: [128, 143, 151, 1], token: "line/control", nodes: ["stroke 62:2883"] }, { rgba: [142, 162, 173, 1], token: "stamp/line", nodes: ["stroke 62:2890"] },
    { rgba: [62, 76, 85, 1], token: "stamp/text", nodes: ["stroke I62:2890;13:3;12:66"] }],
  strokes: [{ node: "62:2883", radius: 10 }, { node: "62:2890", radius: 6 }] };
  const ids: Record<string, string> = { "f/btn": "62:2883", "f/stamp": "62:2890", "f/ghost": "62:2886" };
  const colours = (c: string, over: Record<string, string> = {}) => ["top", "right", "bottom", "left"].map((s) => ({ prop: `border-${s}-color`, value: over[s] ?? c }));
  const item = (key: string, cols: Array<{ prop: string; value: string }>, radii?: number[]) => ({ key, colours: cols, radii, box: [0, 0, 100, 44] as Rect });
  const run13 = (items: ReturnType<typeof item>[], ring = new Set<string>()) => frameStrokeMisses(fe, items, (k) => ids[k], (k) => (k === "f/stamp" ? ["I62:2890;13:3;12:66"] : []), ring);
  it("frame: the keyed button passes with its own stroke; plant: right border bg-surface fails; a transparent border where Figma strokes fails", () => {
    expect(run13([item("f/btn", colours("rgb(128, 143, 151)"), [10, 10, 10, 10])])).toEqual([]);
    expect(run13([item("f/btn", colours("rgb(128, 143, 151)", { right: "rgb(255, 255, 255)" }))]).join()).toMatch(/f\/btn border-right-color/);
    expect(run13([item("f/btn", colours("rgba(0, 0, 0, 0)"))]).join()).toMatch(/f\/btn/);
    expect(run13([item("f/ghost", colours("rgba(0, 0, 0, 0)"))])).toEqual([]);
    expect(run13([item("f/ghost", colours("rgb(128, 143, 151)"))]).join()).toMatch(/f\/ghost/);
  });
  it("frame: plant: button bottom radii 13 fails; a stamp whose edge stroke is removed fails; a ring key is left to its mask", () => {
    expect(run13([item("f/btn", colours("rgb(128, 143, 151)"), [10, 10, 13, 13])]).join()).toMatch(/bottom-right.*13/);
    const stamp = [{ prop: "stroke", value: "rgb(142, 162, 173)" }, { prop: "stroke", value: "rgb(62, 76, 85)" }];
    expect(run13([item("f/stamp", stamp, [6, 6, 6, 6])])).toEqual([]);
    expect(run13([item("f/stamp", stamp.slice(1), [6, 6, 6, 6])]).join()).toMatch(/f\/stamp.*no stroke/);
    expect(run13([item("f/stamp", [{ prop: "stroke", value: "rgb(23, 102, 63)" }, ...stamp])]).join()).toMatch(/f\/stamp stroke/);
    expect(run13([item("f/btn", colours("rgb(1, 2, 3)"))], new Set(["f/btn"]))).toEqual([]);
  });
});

describe("frame tile check: ring corners and drawn strokes (F1 run 13, bug 2)", () => {
  it("ringCornerRects: the four corner arcs of a ring box of radius 13 (band 3 px inside to 3.5 px outside), nothing on the straight edges or the control", () => {
    const rects = ringCornerRects([32, 72, 251, 54], 13);
    expect(rects.length).toBeGreaterThan(40);
    const covered = (px: number, py: number) => rects.some(([x, y, w, h]) => px >= x && px < x + w && py >= y && py < y + h);
    expect(covered(33, 73)).toBe(true);
    expect(covered(281, 124)).toBe(true);
    expect(covered(150, 72)).toBe(false);
    expect(covered(37 + 10, 77 + 10)).toBe(false);
    expect(covered(37 + 3, 77 + 3)).toBe(false);
  });
});

// F3 run 10, harness fix H1 (lead ruling "F3 lead rulings", 2026-11-09): the 1.4.10 loss-of-function walk compares the controls the wide
// layout reaches with the 320 px walk by role and name, where the D2 desk link and the M3 phone button that open "Why this number" are one
// activation control, and an expanded disclosure whose visible label carries its state matches the collapsed control it ends with.
describe("unreachableControls (H1, 1.4.10 walk)", () => {
  const c = (role: string, name: string, expanded?: boolean) => ({ role, name, expanded });
  it("an identical role and name is reachable, counted per occurrence", () => {
    expect(unreachableControls([c("button", "Copy"), c("button", "Copy")], [c("button", "Copy"), c("button", "Copy")])).toEqual([]);
    expect(unreachableControls([c("button", "Copy"), c("button", "Copy")], [c("button", "Copy")])).toEqual(['button "Copy" (x1)']);
  });
  it("plant: a control missing at 320 px fails", () => {
    expect(unreachableControls([c("link", "Why this number: clause, rule, engine")], [c("button", "Map"), c("link", "Table")])).toEqual(['link "Why this number: clause, rule, engine" (x1)']);
  });
  it("plant: a renamed control fails, also across link and button", () => {
    expect(unreachableControls([c("button", "Download CSV")], [c("button", "Download data")])).toEqual(['button "Download CSV" (x1)']);
    expect(unreachableControls([c("link", "Why this number")], [c("button", "Why this figure")])).toEqual(['link "Why this number" (x1)']);
  });
  it("a link at the wide width and a button of the same name at 320 px are one activation control (either way)", () => {
    expect(unreachableControls([c("link", "Why this number: clause, rule, engine")], [c("button", "Why this number: clause, rule, engine")])).toEqual([]);
    expect(unreachableControls([c("button", "Open")], [c("link", "Open")])).toEqual([]);
  });
  it("plant: other roles never stand in for each other", () => {
    expect(unreachableControls([c("checkbox", "Map")], [c("button", "Map")])).toEqual(['checkbox "Map" (x1)']);
    expect(unreachableControls([c("link", "Map")], [c("tab", "Map")])).toEqual(['link "Map" (x1)']);
  });
  it("an expanded disclosure (Showing: why this number) matches the collapsed one its name ends with, case-insensitive", () => {
    expect(unreachableControls([c("button", "Showing: why this number", true)], [c("button", "Why this number", false)])).toEqual([]);
  });
  it("plant: the suffix rule needs the wide control expanded, a whole-word suffix, and is never used when an exact match is free", () => {
    expect(unreachableControls([c("button", "Showing: why this number", false)], [c("button", "Why this number")])).toEqual(['button "Showing: why this number" (x1)']);
    expect(unreachableControls([c("button", "Showing: why this number", undefined)], [c("button", "Why this number")])).toEqual(['button "Showing: why this number" (x1)']);
    expect(unreachableControls([c("button", "Open filters", true)], [c("button", "ilters")])).toEqual(['button "Open filters" (x1)']);
    expect(unreachableControls([c("button", "Why this number"), c("button", "Showing: why this number", true)], [c("button", "Why this number")])).toEqual(['button "Showing: why this number" (x1)']);
  });
  it("parses the role-and-name line of an aria snapshot", () => {
    expect(parseControl('link "Why this number: clause, rule, engine"')).toEqual({ role: "link", name: "Why this number: clause, rule, engine" });
    expect(parseControl("separator")).toEqual({ role: "separator", name: "" });
  });
});

// F3 run 10, harness fix H2 (lead ruling "F3 lead rulings", 2026-11-09): the component gate's viewport is sized to the Figma PNG, so a
// specimen larger than 1280 x 720 (map-florida-counties light 1000 x 979) is captured whole instead of cut at the viewport edge.
describe("specimenViewport (H2)", () => {
  it("keeps 1280 x 720 for every specimen that fits", () => {
    expect(specimenViewport({ width: 24, height: 24 })).toEqual({ width: 1280, height: 720 });
    expect(specimenViewport({ width: 840, height: 720 })).toEqual({ width: 1280, height: 720 });
  });
  it("plant: a 1000 x 979 PNG gets a viewport at least that tall, and a wide one at least that wide", () => {
    expect(specimenViewport({ width: 1000, height: 979 })).toEqual({ width: 1280, height: 979 });
    expect(specimenViewport({ width: 1500, height: 300 })).toEqual({ width: 1500, height: 720 });
  });
  it("reads the PNG size from the IHDR chunk", () => {
    expect(pngSize(png(37, 11, [0, 0, 0]))).toEqual({ width: 37, height: 11 });
  });
});

// F3 run 10, harness fix H3 (lead ruling "F3 lead rulings", 2026-11-09; BN-3 approved): the D3 "What we could not check" paragraphs take
// their lines from Figure.cannot_say with a 12 px stack gap, while Figma's are 57 px fixed-height template boxes. Only the runs whose keys a
// mask exempts with geometry.y (BN-3) may sit off their Figma y: the run record names the mask (y_exempt), the centre-y check skips them, and
// the text mask adds their build rows. Every other run keeps the y check, and geometry.h joins geometry.x and geometry.y as an exemption.
describe("BN-3 geometry band (H3)", () => {
  const mk = (text: string, y: number, extra: Partial<TextWidthRun> = {}): TextWidthRun => ({ text, line: 0, figma: [1011, y, 364, 57], build_w: 364, delta_w: 0, dx: 0, dy: 0, size: 14, weight: 400, method: "box", label: "estimate", fill: [{ text, rgba: [18, 28, 34, 1], token: "text/primary" }], fill_src: "test", ...extra });
  const entry: TextWidthEntry = {
    id: "TW-d3-light", kind: "text-width", target: "frame:d3", theme: "light", tol_px: 0.25, label: "estimate",
    runs: [mk("Time saved is not modelled.", 996, { dy: -12.5, y_exempt: "BN-3-light" }), mk("What we could not check", 900)],
    strips: [], measured: "m", reason: "r", approved_by: "team lead", approved_date: "2026-11-09",
  };
  const build = (bandY: number, otherY: number): TextRun[] => [
    { text: "Time saved is not modelled.", line: 0, box: [1011, bandY, 364, 32], size: 14, weight: 400, colours: [{ text: "Time saved is not modelled.", rgba: [18, 28, 34, 1] }] },
    { text: "What we could not check", line: 0, box: [1011, otherY, 364, 57], size: 14, weight: 400, colours: [{ text: "What we could not check", rgba: [18, 28, 34, 1] }] },
  ];
  const band = new Set(["Time saved is not modelled."]);
  it("skipAxes reads geometry.h for a TEXT node only (FU1)", () => {
    expect([...skipAxes(new Set(["type.string", "geometry.y", "geometry.h"]), true)].sort()).toEqual([1, 3]);
    expect([...skipAxes(new Set(["type.string", "geometry.y", "geometry.h"]))]).toEqual([1]);
  });
  it("schema: dy past 0.75 only on a run that names its exempting mask", () => {
    expect(validateTextWidths({ text_widths: [entry] })).toEqual([]);
    expect(validateTextWidths({ text_widths: [{ ...entry, runs: [{ ...entry.runs[0], y_exempt: undefined }, entry.runs[1]] }] }).join()).toMatch(/dy -12.5 is more than 0.75/);
    expect(validateTextWidths({ text_widths: [{ ...entry, runs: [{ ...entry.runs[0], y_exempt: "" }, entry.runs[1]] }] }).join()).toMatch(/y_exempt/);
  });
  it("a BN-3 run anywhere in the band passes the y check; the others keep it", () => {
    expect(textRunMisses(entry, build(977, 900), band)).toEqual([]);
    expect(textRunMisses(entry, build(1040, 900), band)).toEqual([]);
  });
  it("plant: a shift outside BN-3 still fails", () => {
    expect(textRunMisses(entry, build(977, 904), band).join()).toMatch(/"What we could not check" line 0: centre y/);
  });
  it("plant: a run claiming y_exempt without an exempting mask key fails", () => {
    expect(textRunMisses(entry, build(977, 900), new Set()).join()).toMatch(/y_exempt BN-3-light but no geometry.y mask key holds this run/);
  });
  it("the text mask adds the build rows of BN-3 runs only", () => {
    const base = textMaskRects(entry, build(977, 904));
    const withBand = textMaskRects(entry, build(977, 904), band);
    expect(withBand.length).toBe(base.length + 1);
    expect(withBand.at(-1)).toEqual([1011, 977, 364, 32]);
    expect(textMaskRects(entry, build(977, 904), new Set())).toEqual(base);
  });
});

// F3 run 10, harness fix H4 (lead ruling STATUS "F3 masks" and "F3 masks round 2", 2026-11-09): a per-frame mask cap override read from
// allowances.json mask_caps, for one frame and theme only, up to its own cap_pct, refused while PENDING.
describe("mask cap override (H4)", () => {
  const big = (frame = "d2b"): MaskEntry => ({ ...ok, frame, rect: [0, 0, 100, 7] }); // 7% of a 100 x 100 frame
  const caps = [{ frame: "d2b", theme: "light" as const, cap_pct: 7.1, reason: "STATUS F3 masks: BN-1/BN-2", approved_by: "project lead 2026-11-09", approved_date: "2026-11-09" }];
  it("schema: frame, theme, cap_pct over 0 and at most 10 (or the frame's own ceiling above 10), reason, approved_by not PENDING, date, one row per frame and theme", () => {
    expect(validateMaskCaps({ mask_caps: caps })).toEqual([]);
    expect(validateMaskCaps({})).toEqual([]);
    expect(validateMaskCaps({ mask_caps: [{ ...caps[0], approved_by: "PENDING" }] }).join()).toMatch(/PENDING/);
    expect(validateMaskCaps({ mask_caps: [{ ...caps[0], approved_date: null }] }).join()).toMatch(/approved_date/);
    expect(validateMaskCaps({ mask_caps: [{ ...caps[0], reason: "" }] }).join()).toMatch(/reason/);
    expect(validateMaskCaps({ mask_caps: [{ ...caps[0], cap_pct: 12.6 }] }).join()).toMatch(/cap_pct/);
    expect(validateMaskCaps({ mask_caps: [caps[0], caps[0]] }).join()).toMatch(/twice/);
  });
  it("an approved frame within its own cap passes", () => {
    expect(maskGateErrors([big()], 100, 100, undefined, maskCapFor(caps, "d2b", "light"))).toEqual([]);
  });
  it("plant: an unapproved frame over 5% still fails", () => {
    expect(maskCapFor(caps, "d2c", "light")).toBe(MASK_CAP_PCT);
    expect(maskGateErrors([big("d2c")], 100, 100, undefined, maskCapFor(caps, "d2c", "light")).join()).toMatch(/over the 5% cap/);
    expect(maskGateErrors([big()], 100, 100, undefined, maskCapFor(caps, "d2b", "dark")).join()).toMatch(/over the 5% cap/);
  });
  it("plant: an approved frame over its own cap_pct fails", () => {
    const m: MaskEntry = { ...ok, frame: "d2b", rect: [0, 0, 100, 8] };
    expect(maskGateErrors([m], 100, 100, undefined, maskCapFor(caps, "d2b", "light")).join()).toMatch(/over the 7.1% cap/);
  });
  it("plant: a PENDING override is refused (the 5% cap stays)", () => {
    expect(maskCapFor([{ ...caps[0], approved_by: "PENDING" }], "d2b", "light")).toBe(MASK_CAP_PCT);
  });
  it("the committed allowances.json mask_caps pass the schema and name only d2, d2-loading, d2b and w6", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "allowances.json"), "utf8"));
    expect(validateMaskCaps(file)).toEqual([]);
    for (const c of file.mask_caps ?? []) expect(["d2", "d2-loading", "d2b", "w6", "w6-rerunning"]).toContain(c.frame);
    // F6 step 3 (project lead 2026-11-22): w6 carries its ceiling in both themes
    expect((file.mask_caps ?? []).filter((c: { frame: string }) => c.frame === "w6").map((c: { theme: string; cap_pct: number }) => [c.theme, c.cap_pct]).sort()).toEqual([["dark", 12.5], ["light", 12.5]]);
  });
});

// Session FU1 (WP1, STATUS "F3 follow-ups" 1-3 and 5, "F2 LOW follow-ups" 2): tightening only; each case below fails on main.
describe("FU1 (b): per-frame mask cap ceilings (F3 follow-up 2)", () => {
  const row = (frame: string, cap_pct: number, theme: "light" | "dark" = "light") => ({ frame, theme, cap_pct, reason: "STATUS F3 masks", approved_by: "project lead 2026-11-09", approved_date: "2026-11-09" });
  it("the ceilings are d2 and d2-loading 5.2, d2b 7.1, w6 12.5, each under the outer bound", () => {
    expect(MASK_CAP_CEILINGS).toEqual({ d2: 5.2, "d2-loading": 5.2, d2b: 7.1, w6: 12.5, "w6-rerunning": 12.5 });
    expect(validateMaskCaps({ mask_caps: [row("d2", 5.2), row("d2", 5.2, "dark"), row("d2-loading", 5.2), row("d2b", 7.1)] })).toEqual([]);
  });
  it("plant: a d2 cap of 5.3 fails and is never applied", () => {
    expect(validateMaskCaps({ mask_caps: [row("d2", 5.3)] }).join()).toMatch(/over the approved ceiling 5.2 for d2/);
    expect(maskCapFor([row("d2", 5.3)], "d2", "light")).toBe(MASK_CAP_PCT);
    expect(validateMaskCaps({ mask_caps: [row("d2b", 7.2, "dark")] }).join()).toMatch(/ceiling 7.1/);
  });
  it("w6 (F6 step 3, project lead 2026-11-22): 12.46% of masks pass under its 12.5% cap; a 12.6% cap or 12.6% of masks fails", () => {
    const caps = [row("w6", 12.5), row("w6", 12.5, "dark")];
    expect(validateMaskCaps({ mask_caps: caps })).toEqual([]);
    const area = (pct: number): MaskEntry => ({ ...ok, frame: "w6", rect: [0, 0, 100, pct * 100] }); // pct% of a 100 x 10000 frame
    expect(maskGateErrors([area(12.46)], 100, 10000, undefined, maskCapFor(caps, "w6", "light"))).toEqual([]);
    expect(maskGateErrors([area(12.6)], 100, 10000, undefined, maskCapFor(caps, "w6", "dark")).join()).toMatch(/over the 12.5% cap/);
    expect(validateMaskCaps({ mask_caps: [row("w6", 12.6)] }).join()).toMatch(/cap_pct|ceiling 12.5/);
    expect(maskCapFor([row("w6", 12.6)], "w6", "light")).toBe(MASK_CAP_PCT);
  });
  it("the outer bound stays 10: only a frame whose own ceiling is above 10 (w6) may go past it; a non-w6 row at 11 fails", () => {
    expect(MASK_CAP_OVERRIDE_MAX).toBe(10);
    for (const frame of ["d1", "d2b"]) {
      expect(validateMaskCaps({ mask_caps: [row(frame, 11)] }).join()).toMatch(/at most 10|no approved cap ceiling/);
      expect(maskCapFor([row(frame, 11)], frame, "light")).toBe(MASK_CAP_PCT);
    }
    expect(validateMaskCaps({ mask_caps: [row("d2b", 11)] }).join()).toMatch(/cap_pct must be over 0 and at most 10/);
    expect(maskCapFor([row("w6", 12.5)], "w6", "light")).toBe(12.5);
  });
  it("plant: an override on m3 (no approved ceiling) fails and is never applied", () => {
    expect(validateMaskCaps({ mask_caps: [row("m3", 5.1)] }).join()).toMatch(/no approved cap ceiling for frame m3/);
    expect(maskCapFor([row("m3", 5.1)], "m3", "light")).toBe(MASK_CAP_PCT);
  });
});

describe("FU1 (c): geometry.h only for TEXT keys of non-PENDING masks (F3 follow-up 3)", () => {
  const node = (key: string, box: number[], type = "FRAME"): FigmaNode => ({ key, type, visible: true, box, hasVisibleFill: false, hasVisibleStroke: false, isIconRoot: false });
  const nodes = [node("f", [0, 0, 400, 300]), node("f/Card[0]", [10, 10, 100, 40]), node("f/Para[0]", [10, 100, 200, 57], "TEXT")];
  const dom = (cardH: number, paraH: number) => [
    { key: "f", box: [0, 0, 400, 300] as Rect },
    { key: "f/Card[0]", box: [10, 10, 100, cardH] as Rect },
    { key: "f/Para[0]", box: [10, 100, 200, paraH] as Rect, textBox: [10, 101, 200, paraH - 2] as Rect, lines: 1 },
  ];
  const mask = (keys: string[], approved_by = "project lead 2026-11-09"): MaskEntry => ({ ...ok, id: "BN-x", frame: "f", rect: undefined, keys, exempt: ["type.string", "geometry.y", "geometry.h"], approved_by });
  it("a TEXT key under an approved geometry.h mask may change height", () => {
    expect(geometryCheck(nodes, dom(40, 32), [0, 0, 400, 300], maskExemptions([mask(["f/Para[0]"])])).misses).toEqual([]);
  });
  it("plant: a geometry.h shift on a non-TEXT key fails even under a geometry.h mask", () => {
    expect(geometryCheck(nodes, dom(48, 57), [0, 0, 400, 300], maskExemptions([mask(["f/Card[0]"])])).misses.join()).toMatch(/f\/Card\[0\]: want/);
  });
  it("plant: a geometry.h shift on a key outside an approved mask (PENDING) fails", () => {
    expect([...(maskExemptions([mask(["f/Para[0]"], "PENDING")]).get("f/Para[0]") ?? [])]).not.toContain("geometry.h");
    expect(geometryCheck(nodes, dom(40, 32), [0, 0, 400, 300], maskExemptions([mask(["f/Para[0]"], "PENDING")])).misses.join()).toMatch(/f\/Para\[0\]: want/);
    expect(geometryCheck(nodes, dom(40, 32), [0, 0, 400, 300], new Map()).misses.join()).toMatch(/f\/Para\[0\]: want/);
  });
});

describe("FU1 (d): F3 half-pixel row masks name the project lead's ruling (F3 follow-up 5)", () => {
  it("the 10 F3-halfrow masks cite F3 lead rulings; rect, reason and exempt unchanged", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "masks.json"), "utf8")) as { masks: MaskEntry[] };
    const rows = file.masks.filter((m) => m.id?.startsWith("F3-halfrow-"));
    expect(rows).toHaveLength(10);
    for (const m of rows) {
      expect(m.approved_by).toBe("project lead 2026-11-09 (F3 lead rulings: half-pixel row masks)");
      expect(m.exempt).toBeUndefined();
      expect(m.rect?.[3]).toBe(1);
      expect(m.reason).toMatch(/^Fractional Figma frame height/);
    }
  });
});

describe("FU1 (f): geometry-only exempt value for keyed county masks (F2 LOW follow-up 2)", () => {
  it("\"geometry\" skips all four box axes, nothing else", () => {
    expect([...skipAxes(new Set(["geometry"]))].sort()).toEqual([0, 1, 2, 3]);
    const ex = maskExemptions([{ ...ok, keys: ["c"], exempt: ["geometry"] }]).get("c");
    expect(ex?.has("all")).toBe(false);
    expect(ex?.has("colour")).toBe(false);
  });
  it("plant: a county key under a geometry-only mask is geometry-free but still coverage-required", () => {
    const node = (key: string, box: number[]): FigmaNode => ({ key, type: "FRAME", visible: true, box, hasVisibleFill: true, hasVisibleStroke: false, isIconRoot: false });
    const nodes = [node("m", [0, 0, 100, 100]), node("m/c12033[0]", [10, 10, 10, 12])];
    const ex = maskExemptions([{ ...ok, keys: ["m/c12033[0]"], exempt: ["geometry"] }]);
    const shifted = [{ key: "m", box: [0, 0, 100, 100] as Rect }, { key: "m/c12033[0]", box: [11, 9, 9, 13] as Rect }];
    expect(geometryCheck(nodes, shifted, [0, 0, 100, 100], ex).misses).toEqual([]);
    const r = geometryCheck(nodes, [shifted[0]], [0, 0, 100, 100], ex);
    expect(r.unmatched).toEqual(["m/c12033[0] (0 elements)"]);
  });
  it("the six committed c12033, c12057, c12087 masks are geometry-only (colour checks 5/5b run there)", () => {
    const file = JSON.parse(readFileSync(join(__dirname, "..", "masks.json"), "utf8")) as { masks: (MaskEntry & { detail?: string })[] };
    const rows = file.masks.filter((m) => /^F2-map-c120(33|57|87)-(light|dark)$/.test(m.id ?? ""));
    expect(rows).toHaveLength(6);
    for (const m of rows) {
      expect(m.exempt).toEqual(["geometry"]);
      expect(m.detail).toMatch(/exempt from geometry only/);
      expect(m.detail).toMatch(/colour checks 5 and 5b still run/);
    }
  });
});
