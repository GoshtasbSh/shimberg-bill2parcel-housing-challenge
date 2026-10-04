// Data table with tabular right-aligned numbers and the inline range bar for an 80% interval.
// Session 09; range bar positions are clamped to the track so out-of-range inputs never overflow or give NaN.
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
}

export function RangeBar({ min, p10, median, p90, max }: RangeBarProps): React.JSX.Element {
  if (![min, p10, median, p90, max].every(Number.isFinite)) return <span className="muted">No estimate</span>;
  const span = max - min || 1;
  const pct = (v: number): number => Math.min(100, Math.max(0, ((v - min) / span) * 100));
  const lo = pct(p10);
  const hi = pct(p90);
  const label = `80% interval ${formatCount(p10)} to ${formatCount(p90)}, median ${formatCount(median)}`;
  return (
    <span className="rb" role="img" aria-label={label}>
      <i style={{ left: `${lo}%`, width: `${Math.max(0, hi - lo)}%` }} />
      <b style={{ left: `${pct(median)}%` }} />
    </span>
  );
}
