// Unit tests for the FIGMA PIXEL GATE check helpers: masks.json schema and gate rules, pixel and region diff, colour tokens, geometry coverage.
// Images are drawn in memory with pngjs and node lists are hand-written, so no design-pack file is read here.
// Session F1 made them (WP3); the F1 resume run added the opsz (D1), full-geometry (B5), mask exemption and glyph (D5) cases; F1 resume 3
// the icon-only anti-aliasing allowance (allowances.json, team lead 2026-11-06) with its guard plants.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { PNG } from "pngjs";
import { describe, expect, it } from "vitest";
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
    expect(a).toMatchObject({ match: "icon-*", cap_pct: 2, max_ink_diff: 8, ink_ratio: [0.95, 1.05], approved_by: "team lead", approved_date: "2026-11-06" });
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
