// The Futures strip (20 dots): one dot per simulated future, stacked in value columns, hollow below the threshold T, with the bracket
// that spans the middle 8 in 10 futures. Session F1 made it (WP2), visual only, drawn at the Figma page-04 geometry (360 x 108).
// Session F2 (WP1, add-only) added the optional scale prop: the frames draw the strip at 0.72 (D1 card) and 0.86 (M1), text included;
// with no scale the output is unchanged. figmaBoxes (add-only, default off) keys each below-T dot on a group that also holds
// an unpainted 13 px box, so the keyed box equals the Figma ellipse box (the stroke sits inside it); no pixel changes.
import { fk, type FigmaKeyed } from "./figmaKey";

export type FuturesColumn = { n: number; below?: boolean };

/** The page-04 specimen layout: two futures below T, then columns of 2, 3, 4, 3, 3, 2, 1. */
export const PAGE04_COLUMNS: FuturesColumn[] = [{ n: 1, below: true }, { n: 1, below: true }, { n: 2 }, { n: 3 }, { n: 4 }, { n: 3 }, { n: 3 }, { n: 2 }, { n: 1 }];

type Props = FigmaKeyed & { columns?: FuturesColumn[]; bracketLabel?: string; zeroLabel?: string; thresholdLabel?: string; /** Drawing scale (frames: 0.72, 0.86); default 1. */ scale?: number; /** Key the below-T dots by their full Figma box (frames); default off. */ figmaBoxes?: boolean };

const BELOW_X = [8, 30];
const ABOVE_X0 = 64;
const STEP = 34;
const ROW = 15;
const D = 13;

/** Inline sizes for a scaled strip: box, label position and type; nothing when unscaled (the page-04 CSS applies). */
function scaled(s: number | undefined, left: number, top: number, size?: number, line?: number): React.CSSProperties {
  if (s === undefined || s === 1) return { left, top };
  // F2r (add-only, scaled labels only): at 8.64 and 10.32 px Chrome puts the baseline on a whole pixel above Figma's; the label's Range
  // centre measured 0.99 to 1.01 px above the Figma box centre on D1 and M1 (macOS, 2026-11-08, estimate), so the label starts 1 px lower.
  return { left: left * s, top: top * s, ...(size ? { fontSize: size * s, lineHeight: `${(line ?? size) * s}px`, paddingTop: 1 } : {}) };
}

export function FuturesStrip({ columns = PAGE04_COLUMNS, bracketLabel = "8 in 10 futures", zeroLabel = "0", thresholdLabel = "T", figmaKey, scale, figmaBoxes }: Props): React.JSX.Element {
  let below = 0;
  let above = 0;
  const dots: Array<{ x: number; y: number; below: boolean }> = [];
  for (const c of columns) {
    const x = c.below ? (BELOW_X[below++] ?? 8) : ABOVE_X0 + STEP * above++;
    for (let i = 0; i < c.n; i++) dots.push({ x, y: 65 - ROW * i, below: !!c.below });
  }
  const total = dots.length;
  const nBelow = dots.filter((d) => d.below).length;
  return (
    <div className="futures" role="img" aria-label={`${total} futures: ${nBelow} below the threshold T, ${total - nBelow} above; ${bracketLabel}`} style={scale && scale !== 1 ? { width: 360 * scale, height: 108 * scale } : undefined} {...fk(figmaKey)}>
      <svg width={360 * (scale ?? 1)} height={108 * (scale ?? 1)} viewBox="0 0 360 108" aria-hidden="true">
        <rect className="f-axis" x="0" y="80" width="360" height="1" {...fk(figmaKey, "Rectangle[0]")} />
        {dots.map((d, i) =>
          figmaBoxes && d.below ? (
            <g key={i} fill="none" {...fk(figmaKey, `future ${i + 1}[0]`)}>
              <rect x={d.x} y={d.y} width={D} height={D} fill="none" stroke="none" />
              <circle className="f-dot below" cx={d.x + D / 2} cy={d.y + D / 2} r={D / 2 - 0.75} />
            </g>
          ) : (
            <circle key={i} className={`f-dot${d.below ? " below" : ""}`} cx={d.x + D / 2} cy={d.y + D / 2} r={d.below ? D / 2 - 0.75 : D / 2} {...fk(figmaKey, `future ${i + 1}[0]`)} />
          ),
        )}
        <rect className="f-ink" x="52" y="38" width="1.5" height="46" {...fk(figmaKey, "T line[0]")} />
        <rect className="f-ink" x="64" y="4" width="182" height="2" {...fk(figmaKey, "8 of 10 bracket[0]")} />
        <rect className="f-ink" x="64" y="4" width="1.5" height="8" {...fk(figmaKey, "bracket end[0]")} />
        <rect className="f-ink" x="244.5" y="4" width="1.5" height="8" {...fk(figmaKey, "bracket end[1]")} />
      </svg>
      <span className="f-zero" aria-hidden="true" style={scaled(scale, 0, 86, 12, 16)} {...fk(figmaKey, "0[0]")}>{zeroLabel}</span>
      <span className="f-t" aria-hidden="true" style={scaled(scale, 49, 86, 13, 18)} {...fk(figmaKey, "T[0]")}>{thresholdLabel}</span>
      <span aria-hidden="true" style={scaled(scale, 254, -3, 12, 16)} {...fk(figmaKey, "8 in 10 futures[0]")}>{bracketLabel}</span>
    </div>
  );
}
