// Tests for the font setup (decision D4 "Inter everywhere"): app/e2e/figma/fonts.ts maps each Figma family to the @font-face family the installed package really declares, and tokens.css loads those packages.
// The font audit checks that every code point in the design strings is covered by a shipped Inter or JetBrains Mono file; it skips with a notice when docs/design/figma-v2 is absent.
// Session F1 made it (WP1).
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import * as fontkit from "fontkit";
import { describe, expect, it } from "vitest";
import { FIGMA_FONTS } from "../../e2e/figma/fonts";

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

const gaps = JSON.parse(readFileSync(join(APP, "src/kit/font-coverage-gaps.json"), "utf8")) as { gaps: Array<{ family: string; code_point: string; status: string }> };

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
    expect(css).toMatch(/font-optical-sizing:auto/);
    // Session prompt rule: opsz+wght files with font-optical-sizing:auto (Display sizes of 28 px and more in type.json).
    expect(css).toContain('@import "@fontsource-variable/inter/opsz.css"');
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

  it("fonts.ts opsz equals the axis in the packaged Inter woff2 (opsz+wght file)", () => {
    const latin = importedFaces().find((x) => x.family === FIGMA_FONTS.Inter.cssFamily && x.file.includes("-latin-opsz-normal"));
    expect(latin).toBeDefined();
    const font = fontkit.openSync(latin!.file) as unknown as { variationAxes: Record<string, { min: number; max: number }> };
    const axis = font.variationAxes.opsz;
    expect(axis).toBeDefined();
    expect(FIGMA_FONTS.Inter.opsz).toEqual({ min: axis.min, max: axis.max });
    expect(font.variationAxes.wght).toBeDefined();
    expect(FIGMA_FONTS["JetBrains Mono"].opsz).toBeNull();
  });

  it.skipIf(!HAS_STRINGS)("every code point in the design strings is covered by a shipped file of its family (or is a listed TEAM NOTE gap)", () => {
    const faces = importedFaces();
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
    for (const r of stringRuns()) {
      const cp = r.text.codePointAt(0)!;
      const k = `${r.family}|${cp}`;
      if (seen.has(k) || cp < 0x20) continue;
      seen.add(k);
      if (!covered(r.family, cp)) missing.push(`${r.family}|U+${cp.toString(16).toUpperCase().padStart(4, "0")}`);
    }
    const listed = new Set(gaps.gaps.map((g) => `${g.family}|${g.code_point}`));
    const unlisted = missing.filter((m) => !listed.has(m));
    const stale = [...listed].filter((l) => !missing.includes(l));
    if (missing.length) console.warn(`font audit: ${missing.length} code point(s) with no shipped glyph (TEAM NOTE v3-e pending): ${missing.join(", ")}`);
    expect(unlisted, "new uncovered code points").toEqual([]);
    expect(stale, "listed gaps that are now covered; remove them").toEqual([]);
    for (const g of gaps.gaps) expect(g.status).toBe("TEAM NOTE v3-e pending");
  });
});
