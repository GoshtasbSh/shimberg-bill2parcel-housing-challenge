// The Stamp: a 30.5 px status badge in the six Figma page-04 kinds (Not passed, Passed, Not backtested, Estimate, Proxy, Illustrative).
// Session F1 made it (WP2), visual only. logic: V30 (which kind a figure gets, and the gloss it opens, are V30's).
// The F1 resume run (B1) draws the 1.25 px Figma edge as an SVG rect (components.css .stamp .edge), since Chromium floors border widths.
// The dashed kinds add a full-box fill rect under the gaps and fit whole dashes per side (stampDash.ts), as the page-04 PNGs draw them.
// Session F2 (WP1) imports each icon file directly (no behaviour change), so pages using the Stamp do not pull every icon.
// V30 (WP2) adds stampFor: which kind and vocab text a Figure's stamp id gets.
import { vocabLabel } from "../api/vocab";
import { fk, type FigmaKeyed } from "./figmaKey";
import { watchDashes } from "./stampDash";
import { IconCheckCircle } from "./figma-icons/check-circle";
import { IconCircleDashed } from "./figma-icons/circle-dashed";
import { IconCircleSlash } from "./figma-icons/circle-slash";
import { IconInfo } from "./figma-icons/info";
import { IconLayers } from "./figma-icons/layers";
import { IconSparkles } from "./figma-icons/sparkles";

export const STAMP_KINDS = ["not-passed", "passed", "not-backtested", "estimate", "proxy", "illustrative"] as const;
export type StampKind = (typeof STAMP_KINDS)[number];

const ICON = { "not-passed": IconCircleSlash, passed: IconCheckCircle, "not-backtested": IconCircleDashed, estimate: IconInfo, proxy: IconLayers, illustrative: IconSparkles } as const;
const ICON_LAYER = { "not-passed": "circle-slash", passed: "check-circle", "not-backtested": "circle-dashed", estimate: "info", proxy: "layers", illustrative: "sparkles" } as const;
const DASHED = new Set<StampKind>(["not-backtested", "proxy", "illustrative"]);

/** V30 (WP2, D-3.17): the stamp a Figure's stamp id gets, with its exported vocab text (D-3.12); null (no backtest has run, V26) gets no
 * Stamp, so the face never claims a backtest that did not happen (lead, 2026-11-16). */
export type StampId = "backtest_passed" | "backtest_not_passed" | "builder_response_not_backtested" | "method_variant_not_backtested";
const STAMP_OF: Record<StampId, StampKind> = {
  backtest_passed: "passed",
  backtest_not_passed: "not-passed",
  builder_response_not_backtested: "not-backtested",
  method_variant_not_backtested: "not-backtested",
};
export function stampFor(id: StampId | null | undefined): { kind: StampKind; label: string } | null {
  return id ? { kind: STAMP_OF[id], label: vocabLabel("stamp", id) } : null;
}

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
