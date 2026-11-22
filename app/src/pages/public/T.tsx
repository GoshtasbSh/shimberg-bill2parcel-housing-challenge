// Small render helpers of the WP2 pages: T places one text element with its data-figma-key (figma mode only; the page passes undefined
// elsewhere) and key() spreads a key onto any element. Session F2 made it (WP2). An h1 gets tabIndex -1 (focus to h1, ARCH-18).
import { IconExternal } from "../../kit/figma-icons/external";

type Tag = "p" | "h1" | "h2" | "h3" | "span" | "div" | "code" | "li" | "dt" | "dd" | "th" | "td";

export const key = (k: string | undefined): { "data-figma-key"?: string } => (k ? { "data-figma-key": k } : {});

export function T({ as: Tag = "p", cls, k, id, children }: { as?: Tag; cls?: string; k?: string; id?: string; children: React.ReactNode }): React.JSX.Element {
  return <Tag className={cls} id={id} {...key(k)} {...(Tag === "h1" ? { tabIndex: -1 } : {})}>{children}</Tag>;
}

/** True when k is a direct child layer of parent ("<parent>/<name>[i]"); a layer name may itself hold "/" (a URL), never "[". */
export function isChild(k: string, parent: string): boolean {
  return k.startsWith(`${parent}/`) && /^[^[]*\[\d+\]$/.test(k.slice(parent.length + 1));
}

/** A text ending in U+2197, which no shipped font draws (decision D5): the keyed element holds the words, and the generated external
 *  icon follows it outside the key (as GlyphText draws it, without the icon barrel), so the text node keeps one platform font. */
export function GlyphT({ as: Tag = "p", cls, k, text }: { as?: Tag; cls?: string; k?: string; text: string }): React.JSX.Element {
  const at = text.indexOf("\u2197");
  if (at < 0) return <T as={Tag} cls={cls} k={k}>{text}</T>;
  const Outer = Tag === "td" || Tag === "th" ? Tag : "span";
  return (
    <Outer className={`${cls ?? ""} pg-glyph`.trim()}>
      <span {...key(k)}>{text.slice(0, at)}</span>
      <IconExternal data-glyph="2197" aria-hidden="true" />
    </Outer>
  );
}
