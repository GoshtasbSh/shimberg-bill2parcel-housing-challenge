// Tornado chart: one bar per input from its low to its high result around a base line, sorted by swing size.
// Each bar has a title and printed end values so meaning never rests on color. Session 09.
import { ChartFrame, NoData, fmt, scale } from "./ChartFrame";

export type TornadoBar = { label: string; low: number; high: number; base: number };

export function Tornado({ bars }: { bars: TornadoBar[] }): React.JSX.Element {
  const sorted = [...bars].sort((a, b) => b.high - b.low - (a.high - a.low));
  const table = {
    columns: ["Input", "Low", "High", "Base"],
    rows: sorted.map((b) => [b.label, b.low, b.high, b.base]),
  };
  const W = 640, rowH = 40, left = 150, right = 50, top = 24;
  const H = top + sorted.length * rowH + 8;
  const lo = Math.min(...sorted.map((b) => b.low));
  const hi = Math.max(...sorted.map((b) => b.high));
  const x = scale(lo, hi, left + 36, W - right);
  const base = sorted[0]?.base ?? 0;
  return (
    <ChartFrame title="Sensitivity of the result" table={table}>
      {sorted.length === 0 ? (
        <NoData />
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Sensitivity of the result, widest swing first" style={{ display: "block" }}>
          <line x1={x(base)} x2={x(base)} y1={top - 8} y2={H - 4} stroke="var(--text-2)" strokeDasharray="3 3" />
          <text x={x(base)} y={12} fontSize="12" fill="var(--text-2)" textAnchor="middle">{`Base ${fmt(base)}`}</text>
          {sorted.map((b, i) => {
            const y = top + i * rowH;
            const x0 = x(b.low), x1 = x(b.high);
            return (
              <g key={b.label}>
                <text x={0} y={y + 22} fontSize="13" fill="var(--text)">{b.label}</text>
                <rect data-mark="swing" data-label={b.label} x={x0} y={y + 6} width={Math.max(0, x1 - x0)} height={22} rx="4" fill="var(--accent)">
                  <title>{`${b.label}: ${fmt(b.low)} to ${fmt(b.high)}`}</title>
                </rect>
                <text x={x0 - 6} y={y + 22} fontSize="12" fill="var(--text)" textAnchor="end">{fmt(b.low)}</text>
                <text x={x1 + 6} y={y + 22} fontSize="12" fill="var(--text)">{fmt(b.high)}</text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
