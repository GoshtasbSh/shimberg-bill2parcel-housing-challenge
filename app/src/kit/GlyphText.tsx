// Renders a design string with the four glyphs no shipped font draws (U+2192, U+2197, U+2318, U+25B8) replaced by the mapped
// generated icons (decision D5, 2026-11-02: no new font). Session F1 made it (resume run); glyphIcons.ts holds the map.
// The icon is aria-hidden and sized to 1em in currentColor; a glyph is decorative unless the caller gives it a word in labels.
import { Fragment } from "react";
import { GLYPH_ICONS, splitGlyphs } from "./glyphIcons";
import { FIGMA_ICONS } from "./figma-icons";

const ICON_STYLE = { width: "1em", height: "1em", verticalAlign: "-0.125em", display: "inline-block" } as const;

export function GlyphText({ text, labels = {} }: { text: string; labels?: Readonly<Record<number, string>> }): React.JSX.Element {
  const parts = splitGlyphs(text);
  return (
    <>
      {parts.map((p, i) => {
        if ("text" in p) return <Fragment key={i}>{p.text}</Fragment>;
        const Icon = FIGMA_ICONS[GLYPH_ICONS[p.glyph]];
        const label = labels[p.glyph];
        return (
          <Fragment key={i}>
            <Icon data-glyph={p.glyph.toString(16)} style={ICON_STYLE} />
            {label ? <span className="sr">{label}</span> : null}
          </Fragment>
        );
      })}
    </>
  );
}
