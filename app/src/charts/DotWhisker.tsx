// Dot and whisker chart: one row per item, a dot at the median and a line from the 10th to the 90th percentile.
// Uses the single teal hue with text labels on every row. Session 09.
import { ChartFrame, NoData, fmt, scale } from "./ChartFrame";

export type DotRow = { label: string; median: number; p10: number; p90: number };

export function DotWhisker({ rows }: { rows: DotRow[] }): React.JSX.Element {
  const table = {
    columns: ["Item", "Median", "10th percentile", "90th percentile"],
    rows: rows.map((r) => [r.label, r.median, r.p10, r.p90]),
  };
  const W = 640, rowH = 40, top = 8, left = 150, right = 20;
  const H = top + rows.length * rowH + 28;
  const lo = Math.min(...rows.map((r) => r.p10));
  const hi = Math.max(...rows.map((r) => r.p90));
  const x = scale(lo, hi, left, W - right);
  return (
    <ChartFrame title="Median with 80% interval" table={table}>
      {rows.length === 0 ? (
        <NoData />
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Median with 80 percent interval by item" style={{ display: "block" }}>
          <line x1={left} x2={W - right} y1={H - 22} y2={H - 22} stroke="var(--line-2)" />
          <text x={left} y={H - 6} fontSize="12" fill="var(--text-2)">{fmt(lo)}</text>
          <text x={W - right} y={H - 6} fontSize="12" fill="var(--text-2)" textAnchor="end">{fmt(hi)}</text>
          {rows.map((r, i) => {
            const y = top + i * rowH + rowH / 2;
            return (
              <g key={r.label}>
                <text x={0} y={y + 4} fontSize="13" fill="var(--text)">{r.label}</text>
                <line data-mark="whisker" x1={x(r.p10)} x2={x(r.p90)} y1={y} y2={y} stroke="var(--accent)" strokeWidth="2" strokeLinecap="round">
                  <title>{`${r.label}: 10th to 90th percentile ${fmt(r.p10)} to ${fmt(r.p90)}`}</title>
                </line>
                <circle data-mark="median" cx={x(r.median)} cy={y} r="6" fill="var(--accent-dark)" stroke="var(--surface)" strokeWidth="2">
                  <title>{`${r.label}: median ${fmt(r.median)}`}</title>
                </circle>
                <text x={x(r.median)} y={y - 12} fontSize="12" fontWeight="600" fill="var(--text)" textAnchor="middle">{fmt(r.median)}</text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
