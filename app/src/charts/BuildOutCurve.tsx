// Build-out curve: median line over years with a light accent band from the 10th to the 90th percentile.
// Points with a missing number are left out of the drawing; one year of data draws a dot and a vertical interval. Session 09.
import { ChartFrame, NoData, type BandBasis } from "./ChartFrame";
import { compact, fmt, ok, scale, ticks } from "./chartUtil";

type Props = { years: number[]; median: number[]; p10: number[]; p90: number[]; bandBasis?: BandBasis };

export function BuildOutCurve({ years, median, p10, p90, bandBasis }: Props): React.JSX.Element {
  const table = {
    columns: ["Year", "Median", "10th percentile", "90th percentile"],
    rows: years.map((y, i) => [String(y), median[i], p10[i], p90[i]]),
  };
  const idx = years.map((_, i) => i).filter((i) => ok(years[i]) && ok(median[i]) && ok(p10[i]) && ok(p90[i]));
  const W = 640, H = 260, l = 60, r = 40, t = 20, b = 40;
  const tk = ticks(0, Math.max(0, ...idx.map((i) => p90[i])));
  const x = scale(Math.min(...idx.map((i) => years[i])), Math.max(...idx.map((i) => years[i])), l, W - r);
  const y = scale(tk[0], tk[tk.length - 1], H - b, t);
  const pt = (arr: number[]) => idx.map((i) => `${x(years[i])},${y(arr[i])}`);
  const one = idx.length === 1;
  const last = idx[idx.length - 1];
  return (
    <ChartFrame title="Build-out over time" subtitle="cumulative, with 80% band" table={table} bandBasis={bandBasis}>
      {idx.length === 0 ? (
        <NoData />
      ) : (
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Median build-out by year with 80 percent band">
          <g className="grid">{tk.map((v) => <line key={v} x1={l} y1={y(v)} x2={W - r} y2={y(v)} />)}</g>
          <line className="axis" x1={l} y1={H - b} x2={W - r} y2={H - b} />
          <line className="axis" x1={l} y1={t} x2={l} y2={H - b} />
          {tk.map((v) => <text key={v} x={l - 8} y={y(v) + 4} textAnchor="end">{compact(v)}</text>)}
          {idx.map((i, k) => <text key={k} x={x(years[i])} y={H - 18} textAnchor="middle">{years[i]}</text>)}
          {one ? (
            <line data-mark="band" x1={x(years[last])} x2={x(years[last])} y1={y(p10[last])} y2={y(p90[last])} stroke="var(--accent)" strokeOpacity="0.3" strokeWidth="10" strokeLinecap="round">
              <title>{`${years[last]}: 10th to 90th percentile ${fmt(p10[last])} to ${fmt(p90[last])}`}</title>
            </line>
          ) : (
            <>
              <path data-mark="band" d={`M${pt(p90).join("L")}L${pt(p10).reverse().join("L")}Z`} fill="var(--accent)" opacity="0.18">
                <title>{`80% interval band, ${years[idx[0]]} to ${years[last]}`}</title>
              </path>
              <path d={`M${pt(median).join("L")}`} fill="none" stroke="var(--accent-dark)" strokeWidth="2.5" strokeLinejoin="round" />
            </>
          )}
          {idx.map((i, k) => (
            <circle key={k} data-mark="median" cx={x(years[i])} cy={y(median[i])} r="4" fill="var(--accent-dark)" stroke="var(--surface)" strokeWidth="2">
              <title>{`${years[i]}: median ${fmt(median[i])}`}</title>
            </circle>
          ))}
          <text className="val" x={x(years[last]) + 8} y={y(median[last]) + 4}>{compact(median[last])}</text>
        </svg>
      )}
    </ChartFrame>
  );
}
