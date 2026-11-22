// Tornado chart: one bar per input from its low to its high result, split at a dashed base line and sorted by swing size.
// Bars with a missing number sort last and read the vocab "no value" label; end values are printed so meaning never rests on color. Session 09; V30 (B3) puts each end value's direction ("low input" / "high input") in text and shows a pending state, not bars, until the V26 group Sobol job feeds it.
import { ChartFrame, INTERVAL_NOTE, NoData } from "./ChartFrame";
import { vocabLabel } from "../api/vocab";
import { compact, fmt, ok, scale, ticks, trunc } from "./chartUtil";

export type TornadoBar = { label: string; low: number; high: number; base: number };
/** Where the bars come from. On the 2.x path only the V26 group Sobol job feeds real bars. Until it does, a caller passes "pending_v26" and the
 * chart shows the pending state with no bars and no numbers (lead, 2026-11-16); "fixture" is for labelled illustrative bars (the gallery). */
export type TornadoSource = "group_sobol" | "pending_v26" | "fixture";
export const SOBOL_PENDING = "sensitivity bars will come from the group Sobol job (V26)";
export const SOBOL_PENDING_STATE = `Status: ${vocabLabel("source_status", "not_computed")}; ${SOBOL_PENDING}. No bars or numbers until it runs.`;
const COLUMNS = ["Input", "Low input", "High input", "Base"];

const good = (b: TornadoBar) => ok(b.low) && ok(b.high) && ok(b.base);

type TornadoSpecimen = {
  figmaKey: string;
  rows: ReadonlyArray<{ label: string; leftWidth: number; rightWidth: number }>;
};

export function Tornado(props: { bars: TornadoBar[]; source: TornadoSource } | { specimen: TornadoSpecimen }): React.JSX.Element {
  if ("specimen" in props) return <Specimen {...props.specimen} />;
  return <TornadoChart bars={props.bars} source={props.source} />;
}

// D4 design-review marks are layout measurements, not simulated results. V30 owns runtime sensitivity.
function Specimen({ figmaKey, rows }: TornadoSpecimen): React.JSX.Element {
  const title = "Which input moves the bill's answer most";
  const note = "Bars: change in the median when each input moves across its cited range, others held at their central value.";
  const legend = `${figmaKey}/Tornado legend[0]`;
  return (
    <section className="compare-tornado" data-figma-key={figmaKey}>
      <h2 className="t-heading-h2" data-figma-key={`${figmaKey}/${title}[0]`}>{title}</h2>
      <div className="compare-tornado-legend">
        {["low end of cited range", "high end"].map((label, i) => (
          <span key={label}>
            <i aria-hidden="true" data-figma-key={`${legend}/Rectangle[${i}]`} />
            <span data-figma-key={`${legend}/${label}[0]`}>{label}</span>
          </span>
        ))}
      </div>
      <ul aria-label="Sensitivity inputs">
        {rows.map(({ label, leftWidth, rightWidth }, i) => {
          const path = `${figmaKey}/Frame[${i}]`;
          return (
            <li key={label} aria-label={`${label}. Low end lowers the median (${leftWidth}-pixel illustrated bar). High end raises the median (${rightWidth}-pixel illustrated bar).`}>
              <span data-figma-key={`${path}/${label}[0]`}>{label}</span>
              <div className="compare-tornado-track" aria-hidden="true">
                <i data-figma-key={`${path}/Frame[0]/Rectangle[0]`} />
                <i data-figma-key={`${path}/Frame[0]/Rectangle[1]`} style={{ width: `${leftWidth / 2}%` }} />
                <i data-figma-key={`${path}/Frame[0]/Rectangle[2]`} style={{ width: `${rightWidth / 2}%` }} />
              </div>
            </li>
          );
        })}
      </ul>
      <p data-figma-key={`${figmaKey}/${note}[0]`}>{note}</p>
    </section>
  );
}

function TornadoChart({ bars: given, source }: { bars: TornadoBar[]; source: TornadoSource }): React.JSX.Element {
  // The V26 group Sobol job has not fed this chart yet: show the pending state and draw nothing, never placeholder bars (lead, 2026-11-16).
  const pending = source === "pending_v26";
  const bars = pending ? [] : given;
  const swing = (b: TornadoBar) => Math.abs(b.high - b.low);
  const sorted = [...bars].sort((a, b) => (good(a) === good(b) ? (good(a) ? swing(b) - swing(a) : 0) : good(a) ? -1 : 1));
  const table = { columns: COLUMNS, rows: sorted.map((b) => [b.label, b.low, b.high, b.base]) };
  const drawn = sorted.filter(good);
  // V30 WP3: the halves are ramp-5 and ramp-6, the steps that clear 3:1 data-ink contrast in light and dark (ramp-3 was 1.94:1 in light).
  // V30 B3: wider frame so each end value carries its direction word ("low input" / "high input") in text (ARCH-21, WCAG 1.4.1).
  const W = 760, rowH = 32, top = 20, left = 330, right = 640;
  const H = top + sorted.length * rowH + 40;
  const axisY = top + sorted.length * rowH + 4;
  const lo = Math.min(...drawn.map((b) => Math.min(b.low, b.high, b.base)));
  const hi = Math.max(...drawn.map((b) => Math.max(b.low, b.high, b.base)));
  const base = drawn[0]?.base;
  const tk = drawn.length ? ticks(lo, hi, 4) : [];
  const x = scale(tk[0] ?? 0, tk[tk.length - 1] ?? 1, left, right);
  const xb = base === undefined ? 0 : x(base);
  return (
    <ChartFrame
      title="Sensitivity"
      subtitle="swing in the result, widest first"
      table={table}
      intervalNote={source === "fixture" ? `${INTERVAL_NOTE} Note: illustrative fixture bars.` : INTERVAL_NOTE}
    >
      {pending ? (
        <p className="chart-pending" role="note">{SOBOL_PENDING_STATE}</p>
      ) : sorted.length === 0 ? (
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
              <text className="lab" x={left - 110} y={y + 20} textAnchor="end">
                {trunc(b.label, 26)}
                <title>{b.label}</title>
              </text>
            );
            if (!good(b)) {
              return <g key={i}>{label}<text className="val" x={left - 104} y={y + 20}>{vocabLabel("empty_value", "no_value")}</text></g>;
            }
            const x0 = x(b.low), x1 = x(b.high);
            return (
              <g key={i} data-mark="swing" data-label={b.label}>
                <title>{`${b.label}: low input ${fmt(b.low)}, high input ${fmt(b.high)}, base ${fmt(b.base)}`}</title>
                {label}
                <rect x={Math.min(x0, xb)} y={y + 5} width={Math.abs(xb - x0)} height={22} fill="var(--ramp-5)" />
                <rect x={Math.min(x1, xb)} y={y + 5} width={Math.abs(x1 - xb)} height={22} fill="var(--ramp-6)" />
                <text className="val" x={Math.min(x0, x1) - 6} y={y + 20} textAnchor="end">{x0 <= x1 ? `low input ${fmt(b.low)}` : `high input ${fmt(b.high)}`}</text>
                <text className="val" x={Math.max(x0, x1) + 6} y={y + 20}>{x0 <= x1 ? `high input ${fmt(b.high)}` : `low input ${fmt(b.low)}`}</text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
