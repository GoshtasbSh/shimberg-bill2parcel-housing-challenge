// Waterfall chart on per-draw sums (ARCH-21, 06-DESIGN D-3.6): each step's bar runs between the medians of the per-draw running totals,
// so the last bar is the median of the per-draw total, never a sum of step medians. Each change is printed with its sign in text, and a
// caveat line (for the $/unit view, "no price feedback") sits under it. Session V30 (WP2) made it; it is the one new chart and loads lazily.
import { vocabLabel } from "../api/vocab";
import { ChartFrame, NoData } from "./ChartFrame";
import { compact, fmt, scale, ticks, trunc } from "./chartUtil";

export type WaterfallStep = { label: string; draws: readonly number[] };
export type WaterfallBar = { label: string; from: number; to: number; delta: number; p10: number; p90: number };

const TOTAL = "Total";

function quantile(sorted: readonly number[], q: number): number {
  if (sorted.length === 1) return sorted[0];
  const h = (sorted.length - 1) * q;
  const lo = Math.floor(h);
  return sorted[lo] + (h - lo) * (sorted[Math.min(lo + 1, sorted.length - 1)] - sorted[lo]);
}

/** The bars of a waterfall: per draw, the running total after each step; each bar spans the medians of consecutive running totals; the
 * last bar ("Total") spans 0 to the median per-draw total. p10 and p90 are of the running total at that bar. Draw counts must agree. */
export function waterfallSteps(steps: readonly WaterfallStep[]): WaterfallBar[] {
  if (steps.length === 0) return [];
  const n = steps[0].draws.length;
  if (n === 0 || steps.some((s) => s.draws.length !== n)) throw new Error("waterfallSteps: every step needs the same non-zero length");
  const running = new Float64Array(n);
  const bars: WaterfallBar[] = [];
  let prev = 0;
  for (const s of steps) {
    for (let d = 0; d < n; d++) running[d] += s.draws[d];
    const sorted = Array.from(running).sort((a, b) => a - b);
    const to = quantile(sorted, 0.5);
    bars.push({ label: s.label, from: prev, to, delta: to - prev, p10: quantile(sorted, 0.1), p90: quantile(sorted, 0.9) });
    prev = to;
  }
  const last = bars[bars.length - 1];
  bars.push({ label: TOTAL, from: 0, to: last.to, delta: last.to, p10: last.p10, p90: last.p90 });
  return bars;
}

const signed = (v: number) => (v > 0 ? `+${fmt(v)}` : fmt(v));

export function Waterfall({ title, unit, steps, caveat }: { title: string; unit: string; steps: readonly WaterfallStep[]; caveat?: string }): React.JSX.Element {
  const bars = waterfallSteps(steps);
  const table = {
    columns: ["Step", `Change (${unit})`, "Running total, median", "Running total, p10", "Running total, p90"],
    rows: bars.map((b) => [b.label, b.delta, b.to, b.p10, b.p90]),
  };
  const W = 640, left = 190, right = 600, rowH = 32, top = 20;
  const H = top + bars.length * rowH + 30;
  const lo = Math.min(0, ...bars.map((b) => Math.min(b.from, b.to)));
  const hi = Math.max(0, ...bars.map((b) => Math.max(b.from, b.to)));
  const tk = bars.length ? ticks(lo, hi === lo ? lo + 1 : hi, 4) : [];
  const x = scale(tk[0] ?? 0, tk[tk.length - 1] ?? 1, left, right);
  return (
    <ChartFrame title={title} subtitle={`${unit}, median running total over the ${vocabLabel("terms", "simulated_futures")}`} table={table}>
      {bars.length === 0 ? (
        <NoData />
      ) : (
        <>
          <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}, step by step`}>
            <g className="grid">{tk.map((t) => <line key={t} x1={x(t)} y1={top} x2={x(t)} y2={H - 30} />)}</g>
            {tk.map((t) => <text key={t} x={x(t)} y={H - 12} textAnchor="middle">{compact(t)}</text>)}
            {bars.map((b, i) => {
              const y = top + i * rowH;
              const x0 = x(Math.min(b.from, b.to)), x1 = x(Math.max(b.from, b.to));
              const total = b.label === TOTAL && i === bars.length - 1;
              return (
                <g key={i} data-mark="step" data-label={b.label}>
                  <title>{`${b.label}: ${total ? fmt(b.to) : signed(b.delta)} ${unit}; running total ${fmt(b.to)}`}</title>
                  <text className="lab" x={left - 10} y={y + 17} textAnchor="end">{trunc(b.label, 24)}</text>
                  <rect x={x0} y={y + 4} width={Math.max(x1 - x0, b.delta === 0 ? 0 : 1)} height={22} fill={total ? "var(--accent-dark)" : b.delta < 0 ? "var(--ramp-6)" : "var(--ramp-5)"} />
                  <text className="val" x={x1 + 6} y={y + 19}>{total ? fmt(b.to) : signed(b.delta)}</text>
                </g>
              );
            })}
          </svg>
          {caveat ? <p className="chart-note">{caveat}</p> : null}
        </>
      )}
    </ChartFrame>
  );
}
