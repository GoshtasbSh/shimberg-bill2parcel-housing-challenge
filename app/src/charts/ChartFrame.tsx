// Shared frame for every chart: title, the plain-language interval definition, and a button that swaps the chart for a table of the same numbers.
// Also holds the small scale and number helpers the charts share. Session 09.
import { useRef, useState } from "react";

export const INTERVAL_NOTE =
  "80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of draws";

export type ChartTable = { columns: string[]; rows: (string | number)[][] };

export function fmt(n: number): string {
  return Number.isFinite(n) ? n.toLocaleString("en-US") : "No estimate";
}

/** Linear scale from a data domain to a pixel range; a flat domain maps to the range midpoint. */
export function scale(d0: number, d1: number, r0: number, r1: number): (v: number) => number {
  if (d1 === d0) return () => (r0 + r1) / 2;
  return (v) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
}

export function NoData(): React.JSX.Element {
  return <p className="chart-empty" style={{ color: "var(--text-2)", margin: 0 }}>No data</p>;
}

type Props = { title: string; intervalNote?: string; table: ChartTable; children: React.ReactNode };

export function ChartFrame({ title, intervalNote = INTERVAL_NOTE, table, children }: Props): React.JSX.Element {
  const [showTable, setShowTable] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const toggle = () => {
    setShowTable((s) => !s);
    btn.current?.focus();
  };
  return (
    <figure className="chart-frame" style={{ margin: 0, color: "var(--text)" }}>
      <figcaption style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <strong style={{ fontWeight: 600 }}>{title}</strong>
        <button ref={btn} type="button" className="btn" aria-pressed={showTable} onClick={toggle} style={{ minHeight: 44 }}>
          {showTable ? "Show as chart" : "Show as table"}
        </button>
      </figcaption>
      {showTable ? (
        <table className="chart-table" style={{ width: "100%", borderCollapse: "collapse", fontVariantNumeric: "tabular-nums" }}>
          <caption style={{ position: "absolute", left: -9999 }}>{title}</caption>
          <thead>
            <tr>
              {table.columns.map((c) => (
                <th key={c} scope="col" style={{ textAlign: "left", color: "var(--text-2)", padding: "6px 8px", borderBottom: "1px solid var(--line)" }}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r, i) => (
              <tr key={i}>
                {r.map((cell, j) => (
                  <td key={j} style={{ padding: "6px 8px", borderBottom: "1px solid var(--line)" }}>
                    {typeof cell === "number" ? fmt(cell) : cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        children
      )}
      <p style={{ color: "var(--text-2)", fontSize: 12, margin: "8px 0 0" }}>{intervalNote}</p>
    </figure>
  );
}
