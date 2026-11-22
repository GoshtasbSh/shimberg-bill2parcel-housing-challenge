// Shared frame for every chart: a panel with the title, the chart, a toggle that swaps it for a table of the same numbers, and the interval note.
// The toggle is a button with aria-pressed so it stays keyboard operable and returns focus to itself. Session 09.
import { useRef, useState } from "react";
import { Icon } from "../kit/Icons";
import { vocabGloss, vocabLabel } from "../api/vocab";
import { Panel } from "../kit/Panel";
import { fmt } from "./chartUtil";
import "./charts.css";

// Session V09 (D-3.12): user copy says "simulated futures" (from the vocabulary), never bare "draws".
export const INTERVAL_NOTE = `80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of ${vocabLabel("terms", "simulated_futures")}`;

/** V30 (WP2, D-3.17): the interval definition plus what the band holds, from the Figure's band_basis, in vocab words (editable there). */
export type BandBasis = "count_predictive" | "parameter_uncertainty_only";
export function intervalNote(basis: BandBasis): string {
  return `${INTERVAL_NOTE}. Band: ${vocabLabel("band_basis", basis)}; ${vocabGloss("band_basis", basis)}.`;
}

export type ChartTable = { columns: string[]; rows: (string | number)[][] };

export function NoData(): React.JSX.Element {
  return <p className="chart-empty" style={{ color: "var(--text-2)", margin: 0 }}>No data</p>;
}

type Props = { title: string; subtitle?: string; intervalNote?: string; bandBasis?: BandBasis; table: ChartTable; children: React.ReactNode };

export function ChartFrame({ title, subtitle, intervalNote: given, bandBasis, table, children }: Props): React.JSX.Element {
  const note = given ?? (bandBasis ? intervalNote(bandBasis) : INTERVAL_NOTE);
  const [showTable, setShowTable] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const toggle = () => {
    setShowTable((s) => !s);
    btn.current?.focus();
  };
  return (
    <Panel>
      <div className="chart-frame">
        <h3>
          {title}
          {subtitle ? <span className="chart-sub">{` \u00b7 ${subtitle}`}</span> : null}
        </h3>
        {showTable ? (
          <table className="chart-table">
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr>
                {table.columns.map((c, j) => (
                  <th key={j} scope="col" className={j === 0 ? undefined : "num"}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i}>
                  {r.map((cell, j) => (
                    <td key={j} className={j === 0 ? undefined : "num"}>
                      {typeof cell === "string" ? cell : fmt(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          children
        )}
        <button ref={btn} type="button" className="astable-toggle" aria-pressed={showTable} onClick={toggle}>
          <Icon name={showTable ? "chart" : "list"} size={16} />
          {showTable ? "Show as chart" : "Show as table"}
        </button>
        <p className="chart-note">{note}</p>
      </div>
    </Panel>
  );
}
