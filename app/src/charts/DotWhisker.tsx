// Dot and whisker chart: one row per item, a dot at the median and a line from the 10th to the 90th percentile.
// Rows with a missing number keep their label and show the vocab "no value" label instead of drawing marks. Session 09.
import { ChartFrame, NoData, type BandBasis } from "./ChartFrame";
import { vocabLabel } from "../api/vocab";
import { compact, fmt, ok, scale, ticks, trunc } from "./chartUtil";

export type DotRow = { label: string; median: number; p10: number; p90: number };

const good = (r: DotRow) => ok(r.median) && ok(r.p10) && ok(r.p90);

export function DotWhisker({ rows, bandBasis }: { rows: DotRow[]; bandBasis?: BandBasis }): React.JSX.Element {
  const table = {
    columns: ["Item", "Median", "10th percentile", "90th percentile"],
    rows: rows.map((r) => [r.label, r.median, r.p10, r.p90]),
  };
  const W = 640, rowH = 32, top = 20, left = 150, right = 580;
  const H = top + rows.length * rowH + 40;
  const axisY = top + rows.length * rowH + 2;
  const drawn = rows.filter(good);
  const lo = Math.min(0, ...drawn.map((r) => r.p10));
  const tk = ticks(lo, Math.max(0, ...drawn.map((r) => r.p90)));
  const x = scale(tk[0], tk[tk.length - 1], left, right);
  return (
    <ChartFrame title="Median with 80% interval" table={table} bandBasis={bandBasis}>
      {rows.length === 0 ? (
        <NoData />
      ) : (
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Median with 80 percent interval by item">
          <g className="grid">{tk.map((t) => <line key={t} x1={x(t)} y1={top} x2={x(t)} y2={axisY} />)}</g>
          <line className="axis" x1={left} y1={axisY} x2={right} y2={axisY} />
          <g>{tk.map((t) => <text key={t} x={x(t)} y={axisY + 18} textAnchor="middle">{compact(t)}</text>)}</g>
          <g>
            {rows.map((r, i) => {
              const y = top + i * rowH + rowH / 2;
              const label = (
                <text className="lab" x={left - 10} y={y + 4} textAnchor="end">
                  {trunc(r.label, 20)}
                  <title>{r.label}</title>
                </text>
              );
              if (!good(r)) {
                return <g key={i}>{label}<text className="val" x={left + 8} y={y + 4}>{vocabLabel("empty_value", "no_value")}</text></g>;
              }
              return (
                <g key={i}>
                  {label}
                  <line data-mark="whisker" x1={x(r.p10)} x2={x(r.p90)} y1={y} y2={y} stroke="var(--accent-dark)" strokeWidth="2" strokeLinecap="round">
                    <title>{`${r.label}: 10th to 90th percentile ${fmt(r.p10)} to ${fmt(r.p90)}`}</title>
                  </line>
                  <circle data-mark="median" cx={x(r.median)} cy={y} r="6" fill="var(--accent-dark)" stroke="var(--accent-dark)" strokeWidth="2">
                    <title>{`${r.label}: median ${fmt(r.median)}`}</title>
                  </circle>
                  <text className="val" x={x(r.p90) + 8} y={y + 4}>{fmt(r.median)}</text>
                </g>
              );
            })}
          </g>
        </svg>
      )}
    </ChartFrame>
  );
}
