// Tornado chart: one bar per input from its low to its high result, split at a dashed base line and sorted by swing size.
// Bars with a missing number sort last and read No estimate; end values are printed so meaning never rests on color. Session 09.
import { ChartFrame, NoData } from "./ChartFrame";
import { compact, fmt, ok, scale, ticks, trunc } from "./chartUtil";

export type TornadoBar = { label: string; low: number; high: number; base: number };

const good = (b: TornadoBar) => ok(b.low) && ok(b.high) && ok(b.base);

export function Tornado({ bars }: { bars: TornadoBar[] }): React.JSX.Element {
  const swing = (b: TornadoBar) => Math.abs(b.high - b.low);
  const sorted = [...bars].sort((a, b) => (good(a) === good(b) ? (good(a) ? swing(b) - swing(a) : 0) : good(a) ? -1 : 1));
  const table = { columns: ["Input", "Low", "High", "Base"], rows: sorted.map((b) => [b.label, b.low, b.high, b.base]) };
  const drawn = sorted.filter(good);
  const W = 640, rowH = 32, top = 20, left = 240, right = 590;
  const H = top + sorted.length * rowH + 40;
  const axisY = top + sorted.length * rowH + 4;
  const lo = Math.min(...drawn.map((b) => Math.min(b.low, b.high, b.base)));
  const hi = Math.max(...drawn.map((b) => Math.max(b.low, b.high, b.base)));
  const base = drawn[0]?.base;
  const tk = drawn.length ? ticks(lo, hi, 4) : [];
  const x = scale(tk[0] ?? 0, tk[tk.length - 1] ?? 1, left, right);
  const xb = base === undefined ? 0 : x(base);
  return (
    <ChartFrame title="Sensitivity" subtitle="swing in the result, widest first" table={table}>
      {sorted.length === 0 ? (
        <NoData />
      ) : (
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Sensitivity of the result, widest swing first">
          <g className="grid">{tk.map((t) => <line key={t} x1={x(t)} y1={top} x2={x(t)} y2={axisY} />)}</g>
          {base === undefined ? null : <line x1={xb} y1={top} x2={xb} y2={axisY} stroke="var(--accent-dark)" strokeWidth="1.5" strokeDasharray="3 3" />}
          {tk.filter((t) => Math.abs(x(t) - xb) > 40).map((t) => <text key={t} x={x(t)} y={axisY + 16} textAnchor="middle">{compact(t)}</text>)}
          {base === undefined ? null : <text x={xb} y={axisY + 16} textAnchor="middle">{`Base ${compact(base)}`}</text>}
          {sorted.map((b, i) => {
            const y = top + i * rowH;
            const label = (
              <text className="lab" x={left - 40} y={y + 20} textAnchor="end">
                {trunc(b.label, 26)}
                <title>{b.label}</title>
              </text>
            );
            if (!good(b)) {
              return <g key={i}>{label}<text className="val" x={left - 34} y={y + 20}>No estimate</text></g>;
            }
            const x0 = x(b.low), x1 = x(b.high);
            return (
              <g key={i} data-mark="swing" data-label={b.label}>
                <title>{`${b.label}: ${fmt(b.low)} to ${fmt(b.high)}, base ${fmt(b.base)}`}</title>
                {label}
                <rect x={Math.min(x0, xb)} y={y + 5} width={Math.abs(xb - x0)} height={22} fill="var(--ramp-3)" />
                <rect x={Math.min(x1, xb)} y={y + 5} width={Math.abs(x1 - xb)} height={22} fill="var(--ramp-5)" />
                <text className="val" x={Math.min(x0, x1) - 6} y={y + 20} textAnchor="end">{fmt(Math.min(b.low, b.high))}</text>
                <text className="val" x={Math.max(x0, x1) + 6} y={y + 20}>{fmt(Math.max(b.low, b.high))}</text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
