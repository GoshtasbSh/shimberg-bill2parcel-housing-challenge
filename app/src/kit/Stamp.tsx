// The Stamp: a 30.5 px status badge in the six Figma page-04 kinds (Not passed, Passed, Not backtested, Estimate, Proxy, Illustrative).
// Session F1 made it (WP2), visual only. logic: V30 (which kind a figure gets, and the gloss it opens, are V30's).
// The F1 resume run (B1) draws the 1.25 px Figma edge as an SVG rect (components.css .stamp .edge), since Chromium floors border widths.
// The dashed kinds add a full-box fill rect under the gaps and fit whole dashes per side (stampDash.ts), as the page-04 PNGs draw them.
import { fk, type FigmaKeyed } from "./figmaKey";
import { watchDashes } from "./stampDash";
import { IconCheckCircle, IconCircleDashed, IconCircleSlash, IconInfo, IconLayers, IconSparkles } from "./figma-icons";

export const STAMP_KINDS = ["not-passed", "passed", "not-backtested", "estimate", "proxy", "illustrative"] as const;
export type StampKind = (typeof STAMP_KINDS)[number];

const ICON = { "not-passed": IconCircleSlash, passed: IconCheckCircle, "not-backtested": IconCircleDashed, estimate: IconInfo, proxy: IconLayers, illustrative: IconSparkles } as const;
const ICON_LAYER = { "not-passed": "circle-slash", passed: "check-circle", "not-backtested": "circle-dashed", estimate: "info", proxy: "layers", illustrative: "sparkles" } as const;
const DASHED = new Set<StampKind>(["not-backtested", "proxy", "illustrative"]);

type StampProps = FigmaKeyed & { kind: StampKind; children: React.ReactNode } & Omit<React.HTMLAttributes<HTMLSpanElement>, "children">;

export function Stamp({ kind, children, figmaKey, className, ...rest }: StampProps): React.JSX.Element {
  const Glyph = ICON[kind];
  const dashed = DASHED.has(kind);
  const cls = `stamp k-${kind}${dashed ? " dashed" : ""}${className ? ` ${className}` : ""}`;
  return (
    <span className={cls} ref={dashed ? watchDashes : undefined} {...fk(figmaKey)} {...rest}>
      <Glyph size={14} {...fk(figmaKey, `Icon/${ICON_LAYER[kind]}[0]`)} />
      <span {...fk(figmaKey, "Label[0]")}>{children}</span>
      <svg className="edge" aria-hidden="true" focusable="false">{dashed ? <><rect className="bg" /><rect className="line" /></> : <rect />}</svg>
    </span>
  );
}
