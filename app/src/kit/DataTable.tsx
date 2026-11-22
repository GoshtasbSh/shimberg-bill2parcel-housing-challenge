// Data table with tabular right-aligned numbers and the inline range bar for an 80% interval.
// Session 09; range bar positions are clamped to the track so out-of-range inputs never overflow or give NaN.
// Session F1 (WP2) redrew the range bar as the Figma page-04 Range bar (SVG, so fractional Figma boxes antialias like Figma).
import { vocabGloss, vocabLabel } from "../api/vocab";
import { formatCount } from "./Panel";

export interface Column {
  key: string;
  label: string;
  numeric?: boolean;
}

export type Cell = React.ReactNode;

export function DataTable({ columns, rows, caption }: { columns: Column[]; rows: Record<string, Cell>[]; caption: string }): React.JSX.Element {
  return (
    <div className="tablewrap">
      <table>
        <caption className="sr">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.numeric ? "num" : undefined} scope="col">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => {
                const v = row[c.key];
                const text = c.numeric && (typeof v === "number" || v === null || v === undefined) ? formatCount(v ?? null) : v;
                return (
                  <td key={c.key} className={c.numeric ? "num" : undefined}>
                    {text}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface RangeBarProps {
  min: number;
  p10: number;
  median: number;
  p90: number;
  max: number;
  /** Drawn size in px; the Figma node is 96 x 6.4 and scales (page 04: 240 x 16, D3: 360 x 24). */
  width?: number;
  height?: number;
  figmaKey?: string;
}

const PCT = (n: number): string => `${Math.round(n * 1000) / 1000}%`;

/** Figma Range bar: track bg/inset (2.4 of 6.4 high, centred), p10 to p90 data/seq-5, median bg/inverse (1/96 wide, full height). */
export function RangeBar({ min, p10, median, p90, max, width = 96, height = 6.4, figmaKey }: RangeBarProps): React.JSX.Element {
  if (![min, p10, median, p90, max].every(Number.isFinite)) return <span className="muted" title={vocabGloss("empty_value", "no_value")}>{vocabLabel("empty_value", "no_value")}</span>;
  const span = max - min || 1;
  const pct = (v: number): number => Math.min(100, Math.max(0, ((v - min) / span) * 100));
  const lo = pct(p10);
  const hi = pct(p90);
  const label = `80% interval ${formatCount(p10)} to ${formatCount(p90)}, median ${formatCount(median)}`;
  const ty = (height * 2) / 6.4;
  const th = (height * 2.4) / 6.4;
  return (
    <svg className="rb" width={width} height={height} role="img" aria-label={label} {...(figmaKey ? { "data-figma-key": figmaKey } : {})}>
      <rect className="rb-track" x="0" y={ty} width="100%" height={th} {...(figmaKey ? { "data-figma-key": `${figmaKey}/Rectangle[0]` } : {})} />
      <rect className="rb-bar" x={PCT(lo)} y={ty} width={PCT(Math.max(0, hi - lo))} height={th} {...(figmaKey ? { "data-figma-key": `${figmaKey}/p10 to p90[0]` } : {})} />
      <rect className="rb-med" x={PCT(pct(median))} y="0" width={width / 96} height={height} {...(figmaKey ? { "data-figma-key": `${figmaKey}/median[0]` } : {})} />
    </svg>
  );
}
