// The Futures strip (20 dots): one dot per simulated future, stacked in value columns, hollow below the threshold T, with the bracket
// that spans the middle 8 in 10 futures. Session F1 made it (WP2), visual only, drawn at the Figma page-04 geometry (360 x 108).
import { fk, type FigmaKeyed } from "./figmaKey";

export type FuturesColumn = { n: number; below?: boolean };

/** The page-04 specimen layout: two futures below T, then columns of 2, 3, 4, 3, 3, 2, 1. */
export const PAGE04_COLUMNS: FuturesColumn[] = [{ n: 1, below: true }, { n: 1, below: true }, { n: 2 }, { n: 3 }, { n: 4 }, { n: 3 }, { n: 3 }, { n: 2 }, { n: 1 }];

type Props = FigmaKeyed & { columns?: FuturesColumn[]; bracketLabel?: string; zeroLabel?: string; thresholdLabel?: string };

const BELOW_X = [8, 30];
const ABOVE_X0 = 64;
const STEP = 34;
const ROW = 15;
const D = 13;

export function FuturesStrip({ columns = PAGE04_COLUMNS, bracketLabel = "8 in 10 futures", zeroLabel = "0", thresholdLabel = "T", figmaKey }: Props): React.JSX.Element {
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
    <div className="futures" role="img" aria-label={`${total} futures: ${nBelow} below the threshold T, ${total - nBelow} above; ${bracketLabel}`} {...fk(figmaKey)}>
      <svg width="360" height="108" viewBox="0 0 360 108" aria-hidden="true">
        <rect className="f-axis" x="0" y="80" width="360" height="1" {...fk(figmaKey, "Rectangle[0]")} />
        {dots.map((d, i) => (
          <circle key={i} className={`f-dot${d.below ? " below" : ""}`} cx={d.x + D / 2} cy={d.y + D / 2} r={d.below ? D / 2 - 0.75 : D / 2} {...fk(figmaKey, `future ${i + 1}[0]`)} />
        ))}
        <rect className="f-ink" x="52" y="38" width="1.5" height="46" {...fk(figmaKey, "T line[0]")} />
        <rect className="f-ink" x="64" y="4" width="182" height="2" {...fk(figmaKey, "8 of 10 bracket[0]")} />
        <rect className="f-ink" x="64" y="4" width="1.5" height="8" {...fk(figmaKey, "bracket end[0]")} />
        <rect className="f-ink" x="244.5" y="4" width="1.5" height="8" {...fk(figmaKey, "bracket end[1]")} />
      </svg>
      <span className="f-zero" aria-hidden="true" style={{ left: 0, top: 86 }} {...fk(figmaKey, "0[0]")}>{zeroLabel}</span>
      <span className="f-t" aria-hidden="true" style={{ left: 49, top: 86 }} {...fk(figmaKey, "T[0]")}>{thresholdLabel}</span>
      <span aria-hidden="true" style={{ left: 254, top: -3 }} {...fk(figmaKey, "8 in 10 futures[0]")}>{bracketLabel}</span>
    </div>
  );
}
