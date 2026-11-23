// Session F4. logic: V30. V30 (WP3, D-3.16(e)) adds the benchmark ranking across builder response on V20's registered beta rule (beta point 0
// plus a labelled sweep on [0, beta_cap]): a table of each scenario's rank at each point, marking where the order changes. Until V20 merges
// the sweep arrives planted and the table says so; with no sweep the page says the ranking is not computed, never a made-up order.
import type { StateFigure } from "../api/figure";
import { vocabLabel } from "../api/vocab";
import { IconInfo } from "../kit/figma-icons/info";
import { about } from "./chartUtil";

export type RankRow = Pick<StateFigure, "scenario" | "median" | "p10" | "p90" | "no_value_reason">;
type KeyedText = { key: string; value: string };
export type RankFixtureRow = {
  key: string;
  label: KeyedText;
  value: KeyedText;
  trackPath: string;
  intervalX: number;
  intervalWidth: number;
  dotX: number;
  pillX?: number;
  pillWidth?: number;
  benchmark?: KeyedText;
  probability?: KeyedText;
  driver: KeyedText;
  bill: boolean;
};

/** One point of the beta rule: its label, its beta and each scenario's median there (null: no value). */
export type BetaPoint = { label: string; beta: number; medians: Readonly<Record<string, number | null>> };
/** V20's beta rule (STATUS "e0 denominator and beta"): point 0 first, then the labelled sweep on [0, beta_cap]. planted marks test data. */
export type BetaSweep = { rule: string; betaCap: number; planted: boolean; points: readonly BetaPoint[] };

/** Each point's ranks over the union of scenario names across every point (first seen first): rank = 1 + the number of scenarios with a
 * higher median there, so ties share a rank; a scenario with no value at a point has no rank there (null), never 0. order lists the names
 * by rank (no value last, ties in union order); changed marks a point whose order differs from the point before. */
export function ranksAcrossBeta(sweep: BetaSweep): { label: string; beta: number; order: string[]; rank: Record<string, number | null>; changed: boolean }[] {
  const [first] = sweep.points;
  if (!first || first.beta !== 0) throw new Error("ranksAcrossBeta: the rule starts at beta point 0");
  if (sweep.points.some((p) => p.beta < 0 || p.beta > sweep.betaCap)) throw new Error("ranksAcrossBeta: every point lies on [0, beta_cap]");
  const names = [...new Set(sweep.points.flatMap((p) => Object.keys(p.medians)))];
  let prev: string[] | null = null;
  return sweep.points.map((p) => {
    const value = (n: string): number | null => p.medians[n] ?? null;
    const rank: Record<string, number | null> = {};
    for (const n of names) {
      const v = value(n);
      rank[n] = v === null ? null : 1 + names.filter((m) => (value(m) ?? -Infinity) > v).length;
    }
    const order = names
      .map((n, i) => ({ n, i, r: rank[n] }))
      .sort((x, y) => (x.r === null) !== (y.r === null) ? (x.r === null ? 1 : -1) : x.r === null || y.r === null || x.r === y.r ? x.i - y.i : x.r - y.r)
      .map((x) => x.n);
    const changed = prev !== null && prev.join("\u0000") !== order.join("\u0000");
    prev = order;
    return { label: p.label, beta: p.beta, order, rank, changed };
  });
}

const ACROSS = "Ranking across builder response";

function SweepTable({ sweep }: { sweep: BetaSweep }): React.JSX.Element {
  const ranks = ranksAcrossBeta(sweep);
  const names = ranks[0].order;
  return (
    <div className="compare-rank-sweep">
      <table className="chart-table">
        <caption>{`${ACROSS} (${sweep.rule})`}</caption>
        <thead>
          <tr>
            <th scope="col">Scenario</th>
            {ranks.map((r) => <th key={r.label} scope="col">{`${r.label}${r.changed ? ", order changes" : ""}`}</th>)}
          </tr>
        </thead>
        <tbody>
          {names.map((n) => (
            <tr key={n}>
              <th scope="row">{n}</th>
              {ranks.map((r) => <td key={r.label} className="num">{r.rank[n] ?? vocabLabel("source_status", "not_computed")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {sweep.planted ? <p className="chart-note">Planted sweep: V20's beta rule is not merged yet, so these ranks are test data.</p> : null}
    </div>
  );
}

type RankProps = {
  rows: readonly RankRow[];
  /** The benchmark medians at each point of V20's beta rule (D-3.16(e)); absent until a run carries them. */
  sweep?: BetaSweep;
  /** V27: the sweep unit is still loading (the note waits; it never says not computed early). */
  sweepPending?: boolean;
  /** V27 (lead fix 2): the run published a sweep and it failed its check: say so, never "not computed". */
  sweepFailed?: boolean;
  fixture?: { phone: boolean; rows: readonly RankFixtureRow[]; figmaKey?: string; axis: readonly KeyedText[]; legend?: KeyedText };
};

const HEADINGS = ["Scenario", `${vocabLabel("terms", "change_in_homes").replace(/^./, (first) => first.toUpperCase())} over five years (median, 8 in 10 range)`, "Above T", "What drives it"];

export function RankAcrossBeta({ rows, fixture, sweep, sweepPending, sweepFailed }: RankProps): React.JSX.Element {
  if (fixture) {
    const { phone, figmaKey } = fixture;
    return (
      <section className={`compare-rank-fixture ${phone ? "compare-rank-phone" : "compare-rank-desk"}`} aria-label="Scenarios" data-figma-key={figmaKey}>
        {phone ? null : (
          <div className="compare-rank-header t-label-overline" aria-hidden="true">
            {HEADINGS.map((text) => <span key={text} data-figma-key={`${figmaKey}/Frame[0]/${text}[0]`}>{text}</span>)}
          </div>
        )}
        <ul className="compare-rank">
          {fixture.rows.map((row) => <FixtureRankRow key={row.key} row={row} phone={phone} />)}
        </ul>
        {phone ? null : (
          <>
            <div className="compare-desk-axis">
              {fixture.axis.map((node) => <span key={node.key} data-figma-key={node.key}>{node.value}</span>)}
            </div>
            {fixture.legend ? (
              <div className="compare-desk-legend">
                <IconInfo size={14} data-figma-key={`${figmaKey}/Frame[8]/Icon/info[0]`} />
                <p data-figma-key={fixture.legend.key}>{fixture.legend.value}</p>
              </div>
            ) : null}
          </>
        )}
      </section>
    );
  }
  return (
    <>
    <ul className="compare-rank compare-rank-runtime" aria-label="Scenarios">
      {rows.map(({ scenario, median, p10, p90, no_value_reason }) => (
        <li key={scenario}>
          <span>{scenario}</span>
          {/* V23: the results pages' rounding; the exact numbers are in the CSV and PDF downloads */}
          <strong>{median === null ? (no_value_reason ?? vocabLabel("empty_value", "no_value")) : `about ${about(median)}`}</strong>
          {p10 !== null && p90 !== null ? <span>{`${about(p10)} to ${about(p90)}`}</span> : null}
        </li>
      ))}
    </ul>
    {sweep ? <SweepTable sweep={sweep} /> : sweepPending ? null : sweepFailed ? (
      <p className="chart-note" data-page-state="refused">{`${ACROSS}: the published beta sweep failed its check, so no ranking is shown.`}</p>
    ) : <p className="chart-note">{`${ACROSS}: ${vocabLabel("source_status", "not_computed")} (it needs the beta sweep of the run).`}</p>}
    </>
  );
}

function FixtureRankRow({ row, phone }: { row: RankFixtureRow; phone: boolean }): React.JSX.Element {
  const { value, label, benchmark, probability, driver, trackPath, intervalX, intervalWidth, dotX, pillX, pillWidth, bill } = row;
  const percent = (px: number) => `${100 * px / (phone ? 326 : 480)}%`;
  return (
    <li className={bill ? "compare-rank-bill" : undefined} data-figma-key={row.key}>
      <div className="compare-rank-name">
        <span data-figma-key={label.key}>{label.value}</span>
        {phone ? <strong data-figma-key={value.key}>{value.value}</strong> :
          benchmark ? <small data-figma-key={benchmark.key}>{benchmark.value}</small> : null}
      </div>
      <div className="compare-rank-track">
        <i className="compare-rank-threshold" aria-hidden="true" data-figma-key={`${trackPath}/Rectangle[${phone ? 0 : 1}]`} />
        {phone ? null : <i className="compare-rank-zero" aria-hidden="true" data-figma-key={`${trackPath}/Rectangle[0]`} />}
        <i className="compare-rank-interval" aria-hidden="true" data-figma-key={`${trackPath}/Rectangle[${phone ? 1 : 2}]`}
          style={{ left: percent(intervalX), width: percent(intervalWidth) }} />
        <i className="compare-rank-dot" aria-hidden="true" style={{ left: percent(dotX) }} />
        {phone || pillX === undefined ? null : (
          <span className="compare-rank-pill" style={{ left: percent(pillX), minWidth: pillWidth }} data-figma-key={`${trackPath}/Label pill[0]`}>
            <strong data-figma-key={value.key}>{value.value}</strong>
          </span>
        )}
      </div>
      {phone ? null : (
        <>
          <span className="compare-rank-probability" data-figma-key={probability?.key}>{probability?.value}</span>
          <span className="compare-rank-driver" data-figma-key={driver.key}>{driver.value}</span>
        </>
      )}
    </li>
  );
}
