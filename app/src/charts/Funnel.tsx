// Funnel chart: one horizontal bar per stage on a linear scale (ARCH-21; V30 B4 replaced the log scale), with the value printed inside the bar.
// A missing or negative value draws no bar and reads the vocab "no value" label; the last stage is the dark accent. Session 09; V30 (B4).
import { ChartFrame, INTERVAL_NOTE, NoData } from "./ChartFrame";
import { vocabLabel } from "../api/vocab";
import { compact, fmt, ok, ticks, trunc } from "./chartUtil";

export type Stage = { label: string; value: number };

const good = (s: Stage) => ok(s.value) && s.value >= 0;

export function Funnel({ stages }: { stages: Stage[] }): React.JSX.Element {
  const table = { columns: ["Stage", "Value"], rows: stages.map((s) => [s.label, good(s) ? s.value : NaN]) };
  const left = 190, right = 600, rowH = 34, top = 30;
  const max = Math.max(0, ...stages.filter(good).map((s) => s.value));
  // Linear: bar length is proportional to the count. A positive stage keeps at least 2 px so it never reads as empty; zero draws no bar.
  const span = right - left;
  const px = (v: number) => (v > 0 && max > 0 ? Math.max(2, (v / max) * span) : 0);
  const shown = max > 0 ? ticks(0, max, 4).filter((t) => t >= 0 && t <= max) : [];
  const H = top + stages.length * rowH + 28;
  const last = stages.length - 1;
  return (
    <ChartFrame
      title="Funnel by stage"
      subtitle="value at each stage, linear scale"
      table={table}
      intervalNote={`Counts are simulation medians. ${INTERVAL_NOTE}`}
    >
      {stages.length === 0 ? (
        <NoData />
      ) : (
        <svg className="chart" viewBox={`0 0 640 ${H}`} role="img" aria-label="Funnel by stage">
          <g className="grid">{shown.map((t) => <line key={t} x1={left + (t / max) * span} y1={20} x2={left + (t / max) * span} y2={H - 28} />)}</g>
          {shown.map((t) => <text key={t} x={left + (t / max) * span} y={H - 10} textAnchor="middle">{compact(t)}</text>)}
          {stages.map((s, i) => {
            const y = top + i * rowH;
            const w = good(s) ? px(s.value) : 0;
            const inside = w > 70;
            return (
              <g key={i}>
                <text className="lab" x={left - 10} y={y + 16} textAnchor="end">
                  {trunc(s.label, 24)}
                  <title>{s.label}</title>
                </text>
                {good(s) ? (
                  <rect data-mark="stage" x={left} y={y} width={w} height={24} rx="4" fill={i === last && i > 0 ? "var(--accent-dark)" : "var(--ramp-5)"}>
                    <title>{`${s.label}: ${fmt(s.value)}`}</title>
                  </rect>
                ) : null}
                <text className="val" x={inside ? left + 6 : left + w + 6} y={y + 16} style={inside ? { fill: "var(--accent-on)" } : undefined}>
                  {good(s) ? fmt(s.value) : vocabLabel("empty_value", "no_value")}
                </text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
