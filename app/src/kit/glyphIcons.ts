// The four design-string glyphs no shipped Inter or JetBrains Mono file draws (team lead decision D5, 2026-11-02: no new font), each
// mapped to the existing generated icon (app/src/kit/figma-icons/) that draws it instead. Session F1 made it (resume run).
// GlyphText.tsx renders text with these code points replaced by the icon; the pixel harness and the font audit read this map too.

/** Code point -> FIGMA_ICONS name of the generated icon that stands in for the glyph. */
export const GLYPH_ICONS: Readonly<Record<number, "arrow-right" | "external" | "command" | "chevron-right">> = {
  0x2192: "arrow-right", // RIGHTWARDS ARROW (Inter)
  0x2197: "external", // NORTH EAST ARROW (Inter)
  0x2318: "command", // PLACE OF INTEREST SIGN (JetBrains Mono)
  0x25b8: "chevron-right", // BLACK RIGHT-POINTING SMALL TRIANGLE (JetBrains Mono)
};

const GLYPHS = new RegExp(`[${Object.keys(GLYPH_ICONS).map((c) => `\\u{${Number(c).toString(16)}}`).join("")}]`, "gu");

/** Splits text into plain runs and glyph code points that have an icon. */
export function splitGlyphs(text: string): Array<{ text: string } | { glyph: number }> {
  const out: Array<{ text: string } | { glyph: number }> = [];
  let last = 0;
  for (const m of text.matchAll(GLYPHS)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index) });
    out.push({ glyph: m[0].codePointAt(0)! });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

/** The text a rendered GlyphText exposes as its string: the glyphs dropped and the spacing around them collapsed. */
export function normaliseGlyphs(text: string): string {
  return text.replace(GLYPHS, " ").replace(/\s+/g, " ").trim();
}
