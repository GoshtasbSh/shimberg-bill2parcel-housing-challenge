// Funnel chart: one horizontal bar per stage on a log scale, with the value printed inside the bar.
// A missing or negative value draws no bar and reads No estimate; the last stage is the dark accent. Session 09.
import { ChartFrame, NoData } from "./ChartFrame";
import { compact, fmt, ok, trunc } from "./chartUtil";

export type Stage = { label: string; value: number };

const good = (s: Stage) => ok(s.value) && s.value >= 0;

export function Funnel({ stages }: { stages: Stage[] }): React.JSX.Element {
  const table = { columns: ["Stage", "Value"], rows: stages.map((s) => [s.label, good(s) ? s.value : NaN]) };
  const left = 190, right = 600, rowH = 34, top = 30;
  const pos = stages.filter((s) => good(s) && s.value > 0).map((s) => s.value);
  const loExp = pos.length ? Math.ceil(Math.log10(Math.min(...pos))) - 1 : 0;
  const hiExp = pos.length ? Math.max(loExp + 1, Math.ceil(Math.log10(Math.max(...pos)))) : 1;
  const px = (v: number) => (v > 0 ? Math.max(0, ((Math.log10(v) - loExp) / (hiExp - loExp)) * (right - left)) : 0);
  const decades = Array.from({ length: hiExp - loExp + 1 }, (_, i) => loExp + i);
  const step = decades.length > 6 ? 2 : 1;
  const shown = decades.filter((_, i) => i % step === 0);
  const H = top + stages.length * rowH + 28;
  const last = stages.length - 1;
  return (
    <ChartFrame
      title="Funnel by stage"
      subtitle="value at each stage, log scale"
      table={table}
      intervalNote="Counts are simulation medians. 80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of draws"
    >
      {stages.length === 0 ? (
        <NoData />
      ) : (
        <svg className="chart" viewBox={`0 0 640 ${H}`} role="img" aria-label="Funnel by stage">
          <g className="grid">{shown.map((d) => <line key={d} x1={left + px(10 ** d)} y1={20} x2={left + px(10 ** d)} y2={H - 28} />)}</g>
          {shown.map((d) => <text key={d} x={left + px(10 ** d)} y={H - 10} textAnchor="middle">{compact(10 ** d)}</text>)}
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
                <text className="val" x={inside ? left + 6 : left + w + 6} y={y + 16} style={inside ? { fill: "var(--accent-text)" } : undefined}>
                  {good(s) ? fmt(s.value) : "No estimate"}
                </text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartFrame>
  );
}
