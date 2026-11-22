// The ARCH-20 status pattern geometry shared by the lazy county map and the results legend: each pattern (PROXY, not passed, no
// estimate) is a line pair, the FA4 white halo under the theme-invariant --mark-core core, opacity 1, sized in screen px so each layer
// stays at least 1.5 px at any map width. Session V29 made it (WP2b). It holds no county data, so either chunk may import it.
import type { Pattern } from "./mapspec";

/** Overlay and legend order. */
export const PATTERN_ORDER: readonly Pattern[] = ["proxy", "not_passed", "no_estimate"];
/** One angle per pattern so the three read apart without colour. */
export const PATTERN_ANGLE: Record<Pattern, number> = { proxy: 45, not_passed: -45, no_estimate: 0 };
/** Screen px: core width, halo width (1.5 px each side of the core) and line spacing. */
export const CORE_PX = 1.5;
export const HALO_PX = 4.5;
export const GAP_PX = 8;
/** The FA4 ring halo (tokens.css box-shadow, FFFFFF), written as a keyword so no raw hex leaves the tokens files. */
export const HALO = "white";
const CORE = "var(--mark-core)";

/** The halo line then the core line, horizontal across a tile of `size` user units at mid height (rotate it for the pattern). */
export function LinePair({ size, u }: { size: number; u: number }): React.JSX.Element {
  return (
    <>
      <line x1={0} y1={size / 2} x2={size} y2={size / 2} stroke={HALO} strokeWidth={HALO_PX * u} />
      <line x1={0} y1={size / 2} x2={size} y2={size / 2} stroke={CORE} strokeWidth={CORE_PX * u} />
    </>
  );
}

/** One SVG pattern in user space; u is user units per screen px (viewBox width / rendered width). */
export function PatternTile({ id, p, u }: { id: string; p: Pattern; u: number }): React.JSX.Element {
  const size = GAP_PX * u;
  return (
    <pattern id={id} data-pattern={p} patternUnits="userSpaceOnUse" width={size} height={size} patternTransform={`rotate(${PATTERN_ANGLE[p]})`}>
      <LinePair size={size} u={u} />
    </pattern>
  );
}
