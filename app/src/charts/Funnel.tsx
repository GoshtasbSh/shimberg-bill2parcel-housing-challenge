// Funnel chart: one horizontal bar per stage, width proportional to its value, with the value written beside it.
// A stage with value 0 still renders a zero-width bar and its label. Session 09.
import { ChartFrame, NoData, fmt, scale } from "./ChartFrame";

export type Stage = { label: string; value: number };

export function Funnel({ stages }: { stages: Stage[] }): React.JSX.Element {
  const table = { columns: ["Stage", "Value"], rows: stages.map((s) => [s.label, s.value]) };
  const W = 640, rowH = 44, left = 150, right = 70;
  const max = Math.max(...stages.map((s) => s.value), 0);
  const w = scale(0, max, 0, W - left - right);
  const H = stages.length * rowH + 8;
  return (
    <ChartFrame title="Funnel by stage" table={table} intervalNote="Counts are simulation medians. 80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of draws">
      {stages.length === 0 ? (
        <NoData />
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Funnel by stage" style={{ display: "block" }}>
          {stages.map((s, i) => {
            const y = 4 + i * rowH;
            const width = Math.max(0, w(Math.max(0, s.value)));
            return (
              <g key={s.label}>
                <text x={0} y={y + 24} fontSize="13" fill="var(--text)">{s.label}</text>
                <rect data-mark="stage" x={left} y={y + 6} width={width} height={26} rx="4" fill="var(--accent)" opacity={1 - i * 0.12}>
                  <title>{`${s.label}: ${fmt(s.value)}`}</title>
                </rect>
                <text x={left + width + 8} y={y + 24} fontSize="13" fontWeight="600" fill="var(--text)">{fmt(s.value)}</text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
