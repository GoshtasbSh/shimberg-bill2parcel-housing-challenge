// Build-out curve: median line over years with a shaded band from the 10th to the 90th percentile.
// One year of data draws a single dot and a vertical interval instead of a path. Session 09.
import { ChartFrame, NoData, fmt, scale } from "./ChartFrame";

type Props = { years: number[]; median: number[]; p10: number[]; p90: number[] };

export function BuildOutCurve({ years, median, p10, p90 }: Props): React.JSX.Element {
  const table = {
    columns: ["Year", "Median", "10th percentile", "90th percentile"],
    rows: years.map((y, i) => [String(y), median[i], p10[i], p90[i]]),
  };
  const W = 640, H = 260, l = 56, r = 24, t = 16, b = 36;
  const hi = Math.max(...p90, 0);
  const x = scale(years[0], years[years.length - 1], l, W - r);
  const y = scale(0, hi, H - b, t);
  const pts = (arr: number[]) => arr.map((v, i) => `${x(years[i])},${y(v)}`);
  const line = (arr: number[]) => "M" + pts(arr).join("L");
  const band = "M" + pts(p90).join("L") + "L" + pts(p10).reverse().join("L") + "Z";
  const one = years.length === 1;
  const last = years.length - 1;
  return (
    <ChartFrame title="Build-out over time" table={table}>
      {years.length === 0 ? (
        <NoData />
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Median build-out by year with 80 percent band" style={{ display: "block" }}>
          <line x1={l} x2={W - r} y1={H - b} y2={H - b} stroke="var(--line-2)" />
          <line x1={l} x2={l} y1={t} y2={H - b} stroke="var(--line-2)" />
          <text x={l - 8} y={y(hi) + 4} fontSize="12" fill="var(--text-2)" textAnchor="end">{fmt(hi)}</text>
          <text x={l - 8} y={H - b + 4} fontSize="12" fill="var(--text-2)" textAnchor="end">0</text>
          {years.map((yr, i) => (
            <text key={yr} x={x(yr)} y={H - 12} fontSize="12" fill="var(--text-2)" textAnchor={one ? "middle" : i === 0 ? "start" : i === last ? "end" : "middle"}>{yr}</text>
          ))}
          {one ? (
            <line data-mark="band" x1={x(years[0])} x2={x(years[0])} y1={y(p10[0])} y2={y(p90[0])} stroke="var(--ramp-3)" strokeWidth="10" strokeLinecap="round">
              <title>{`${years[0]}: 10th to 90th percentile ${fmt(p10[0])} to ${fmt(p90[0])}`}</title>
            </line>
          ) : (
            <>
              <path data-mark="band" d={band} fill="var(--ramp-3)" opacity="0.55">
                <title>{`80% interval band, ${years[0]} to ${years[last]}`}</title>
              </path>
              <path d={line(median)} fill="none" stroke="var(--accent-dark)" strokeWidth="2" strokeLinejoin="round" />
            </>
          )}
          {years.map((yr, i) => (
            <circle key={yr} data-mark="median" cx={x(yr)} cy={y(median[i])} r="4" fill="var(--accent-dark)" stroke="var(--surface)" strokeWidth="2">
              <title>{`${yr}: median ${fmt(median[i])}`}</title>
            </circle>
          ))}
          <text x={x(years[last])} y={y(median[last]) - 10} fontSize="12" fontWeight="600" fill="var(--text)" textAnchor="end">{`Median ${fmt(median[last])}`}</text>
        </svg>
      )}
    </ChartFrame>
  );
}
