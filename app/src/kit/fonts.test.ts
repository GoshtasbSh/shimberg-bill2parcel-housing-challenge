// Tests for the font setup (decision D4 "Inter everywhere"): app/e2e/figma/fonts.ts maps each Figma family to the @font-face family the installed package really declares, and tokens.css loads those packages.
// The font audit checks that every code point in the design strings is covered by a shipped Inter or JetBrains Mono file; it skips with a notice when docs/design/figma-v2 is absent.
// Session F1 made it (WP1); the F1 resume run applied decisions D1 (wght-only Inter) and D5 (the four uncovered glyphs drawn as icons).
// Session F3 (run 10, lead ruling "F3 lead rulings") added the U+2192 Inter file that tokens.css declares itself (src/kit/fonts/).
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import * as fontkit from "fontkit";
import { describe, expect, it } from "vitest";
import { FIGMA_FONTS } from "../../e2e/figma/fonts";
import { GLYPH_ICONS } from "./glyphIcons";
import { FIGMA_ICONS } from "./figma-icons";

const APP = process.cwd();
const PACK = join(APP, "..", "docs/design/figma-v2");
const HAS_STRINGS = existsSync(join(PACK, "strings"));
const css = readFileSync(join(APP, "src/kit/tokens.css"), "utf8");
const pkg = JSON.parse(readFileSync(join(APP, "package.json"), "utf8")) as { dependencies: Record<string, string> };
const req = createRequire(join(APP, "package.json"));

type Face = { family: string; display: string; file: string; range: Array<[number, number]> };

/** The @font-face rules of every package stylesheet tokens.css imports. */
function importedFaces(): Face[] {
  const faces: Face[] = [];
  for (const m of css.matchAll(/@import\s+"(@fontsource[^"]+)"/g)) {
    const cssFile = req.resolve(m[1]);
    const text = readFileSync(cssFile, "utf8");
    for (const f of text.matchAll(/@font-face\s*\{([^}]*)\}/g)) {
      const body = f[1];
      const family = /font-family:\s*'([^']+)'/.exec(body)?.[1] ?? "";
      const display = /font-display:\s*([a-z]+)/.exec(body)?.[1] ?? "";
      const url = /url\(([^)]+\.woff2)\)/.exec(body)?.[1] ?? "";
      const range = (/unicode-range:\s*([^;]+)/.exec(body)?.[1] ?? "U+0-10FFFF").split(",").map((r) => {
        const [a, b] = r.trim().replace(/^U\+/i, "").split("-");
        return [parseInt(a, 16), parseInt(b ?? a, 16)] as [number, number];
      });
      faces.push({ family, display, file: join(dirname(cssFile), url), range });
    }
  }
  return faces;
}

/** F3 run 10: the @font-face rules tokens.css declares itself (the additive U+2192 Inter file in src/kit/fonts/). */
function ownFaces(): Face[] {
  return [...css.matchAll(/@font-face\s*\{([^}]*)\}/g)].map((f) => {
    const body = f[1];
    const range = (/unicode-range:\s*([^;]+)/.exec(body)?.[1] ?? "U+0-10FFFF").split(",").map((r) => {
      const [a, b] = r.trim().replace(/^U\+/i, "").split("-");
      return [parseInt(a, 16), parseInt(b ?? a, 16)] as [number, number];
    });
    return { family: /font-family:\s*'([^']+)'/.exec(body)?.[1] ?? "", display: /font-display:\s*([a-z]+)/.exec(body)?.[1] ?? "", file: join(APP, "src/kit", /url\(([^)]+\.woff2)\)/.exec(body)?.[1] ?? ""), range };
  });
}

function jsonFiles(dir: string): string[] {
  const out: string[] = [];
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) out.push(...jsonFiles(p));
    else if (n.endsWith(".json")) out.push(p);
  }
  return out;
}

type Run = { family: string; text: string };

/** Text runs per Figma family, with per-range font overrides applied. */
function stringRuns(): Run[] {
  const runs: Run[] = [];
  for (const f of jsonFiles(join(PACK, "strings"))) {
    const doc = JSON.parse(readFileSync(f, "utf8")) as { texts: Array<{ characters: string; style: { fontFamily: string }; overrides?: Array<{ start: number; end: number; fontFamily?: string }> }> };
    for (const t of doc.texts) {
      const chars = Array.from(t.characters);
      chars.forEach((ch, i) => {
        const ov = (t.overrides ?? []).find((o) => o.fontFamily && o.start <= i && i < o.end);
        runs.push({ family: ov?.fontFamily ?? t.style.fontFamily, text: ch });
      });
    }
  }
  return runs;
}

const gaps = JSON.parse(readFileSync(join(APP, "src/kit/font-coverage-gaps.json"), "utf8")) as { gaps: unknown[] };

describe("fonts (D4 Inter everywhere)", () => {
  it("Albert Sans is gone and Inter variable is pinned exactly", () => {
    expect(pkg.dependencies["@fontsource/albert-sans"]).toBeUndefined();
    expect(pkg.dependencies["@fontsource-variable/inter"]).toMatch(/^\d+\.\d+\.\d+$/);
    expect(pkg.dependencies["@fontsource/jetbrains-mono"]).toMatch(/^\d+\.\d+\.\d+$/);
    expect(css).not.toMatch(/albert/i);
  });

  it("tokens.css declares --font-sans and --font-mono with the packaged family first", () => {
    expect(css).toMatch(/--font-sans:"Inter Variable",/);
    expect(css).toMatch(/--font-mono:"JetBrains Mono",/);
    // Team lead decision D1 (2026-11-02): the wght-only Inter file, Figma opsz fixed at 14; it overrides the opsz rule for F1 to F7.
    expect(css).toContain('@import "@fontsource-variable/inter/wght.css"');
    expect(css).not.toContain("inter/opsz.css");
  });

  it("each fonts.ts family is the font-family the installed package CSS declares, with font-display swap", () => {
    const faces = importedFaces();
    for (const [figma, f] of Object.entries(FIGMA_FONTS)) {
      const mine = faces.filter((x) => x.family === f.cssFamily);
      expect(mine.length, `${figma} -> ${f.cssFamily} has no @font-face`).toBeGreaterThan(0);
      for (const face of mine) expect(face.display, face.file).toBe("swap");
    }
    expect(new Set(faces.map((x) => x.family))).toEqual(new Set(Object.values(FIGMA_FONTS).map((f) => f.cssFamily)));
  });

  it("D1: the packaged Inter is the wght-only file (no opsz axis), fonts.ts records opsz null and Figma opsz 14", () => {
    const latin = importedFaces().find((x) => x.family === FIGMA_FONTS.Inter.cssFamily && x.file.includes("-latin-wght-normal"));
    expect(latin).toBeDefined();
    const font = fontkit.openSync(latin!.file) as unknown as { variationAxes: Record<string, { min: number; max: number }> };
    expect(font.variationAxes.opsz).toBeUndefined();
    expect(font.variationAxes.wght).toBeDefined();
    expect(FIGMA_FONTS.Inter.opsz).toBeNull();
    expect(FIGMA_FONTS.Inter.figmaOpsz).toBe(14);
    expect(FIGMA_FONTS["JetBrains Mono"].opsz).toBeNull();
    expect(importedFaces().some((x) => /-opsz-/.test(x.file))).toBe(false);
  });

  it("F3 run 10: U+2192 ships in its own Inter Variable file (unicode-range U+2192 only), named like the latin file, OFL and source recorded", () => {
    const own = ownFaces();
    expect(own).toHaveLength(1);
    const [arrow] = own;
    expect(arrow.family).toBe(FIGMA_FONTS.Inter.cssFamily);
    expect(arrow.display).toBe("swap");
    expect(arrow.range).toEqual([[0x2192, 0x2192]]);
    const font = fontkit.openSync(arrow.file) as unknown as { familyName: string; postscriptName: string; hasGlyphForCodePoint: (c: number) => boolean; variationAxes: Record<string, unknown>; characterSet: number[] };
    const latin = importedFaces().find((x) => x.family === FIGMA_FONTS.Inter.cssFamily && x.file.includes("-latin-wght-normal"))!;
    const ref = fontkit.openSync(latin.file) as unknown as { familyName: string; postscriptName: string; hasGlyphForCodePoint: (c: number) => boolean };
    expect(ref.hasGlyphForCodePoint(0x2192)).toBe(false);
    expect(font.hasGlyphForCodePoint(0x2192)).toBe(true);
    // fontkit lists U+FFFF, the cmap format 4 end segment, which maps no glyph.
    expect(font.characterSet.filter((c) => c !== 0xffff)).toEqual([0x2192]);
    expect([font.familyName, font.postscriptName]).toEqual([ref.familyName, ref.postscriptName]);
    expect(Object.keys(font.variationAxes)).toEqual(["wght"]);
    expect(statSync(arrow.file).size).toBeLessThan(4096);
    const src = JSON.parse(readFileSync(join(APP, "src/kit/fonts/SOURCE.json"), "utf8")) as { licence: string; url: string; sha256: string };
    expect(src.licence).toBe("OFL-1.1");
    expect(src.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(readFileSync(join(APP, "src/kit/fonts/OFL.txt"), "utf8")).toContain("SIL Open Font License, Version 1.1");
  });

  it("D5: every glyph mapped in glyphIcons.ts has a generated icon component, and the gaps list is empty", () => {
    expect(Object.keys(GLYPH_ICONS).map(Number).sort()).toEqual([0x2192, 0x2197, 0x2318, 0x25b8]);
    for (const [cp, name] of Object.entries(GLYPH_ICONS)) expect(FIGMA_ICONS[name], `U+${Number(cp).toString(16)} -> ${name}`).toBeTypeOf("function");
    expect(gaps.gaps).toEqual([]);
  });

  it.skipIf(!HAS_STRINGS)("every code point in the design strings is covered by a shipped file of its family or by a glyphIcons.ts icon", () => {
    const faces = [...importedFaces(), ...ownFaces()];
    const fonts = new Map<string, { hasGlyphForCodePoint: (c: number) => boolean }>();
    const covered = (family: string, cp: number): boolean => {
      const css = FIGMA_FONTS[family as keyof typeof FIGMA_FONTS]?.cssFamily;
      return faces.some((f) => {
        if (f.family !== css || !f.range.some(([a, b]) => cp >= a && cp <= b)) return false;
        if (!fonts.has(f.file)) fonts.set(f.file, fontkit.openSync(f.file) as unknown as { hasGlyphForCodePoint: (c: number) => boolean });
        return fonts.get(f.file)!.hasGlyphForCodePoint(cp);
      });
    };
    const seen = new Set<string>();
    const missing: string[] = [];
    const byIcon: string[] = [];
    for (const r of stringRuns()) {
      const cp = r.text.codePointAt(0)!;
      const k = `${r.family}|${cp}`;
      if (seen.has(k) || cp < 0x20) continue;
      seen.add(k);
      if (covered(r.family, cp)) continue;
      const name = `${r.family}|U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
      const icon = GLYPH_ICONS[cp];
      if (icon && FIGMA_ICONS[icon]) byIcon.push(name);
      else missing.push(name);
    }
    expect(missing, "uncovered code points (no shipped glyph and no glyphIcons.ts icon)").toEqual([]);
    expect(byIcon.length).toBeGreaterThan(0);
  });
});
