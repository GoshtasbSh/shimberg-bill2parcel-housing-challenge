// W6 static results (/workbench/projects/:id/runs/:run): GET /runs/{id} (state[] per scenario; scenario names from manifest.scenarios),
// then /counties?scenario= and /funnel?scenario=. The bill-effect band is the engine's own median, p10 and p90 from state[] and the county
// rows; the page never subtracts two percentiles and makes no diff call. Session F5 made it (WP3). The slider levers, the exact-point chip
// and the between-points job are F6 (masked in the pixel gate, figma mode only); Publish stays locked (V28 owns the unlock).
import { Fragment, useId, useState } from "react";
import { useParams } from "react-router";
import { vocabLabel } from "../api/vocab";
import { isPartial, partialPrefix } from "../data/partial";
import type { CountyResult, FunnelStage, RunDetail, StateResult } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { backtestStampKind, backtestText as runBacktestText, runBacktestState } from "../data/backtest";
import { Stamp } from "../kit/Stamp";
import { designOr, FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NEW_COPY, RUN_FIGMA } from "./copy";
import { sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor } from "./Shell";
import { Empty, ErrorBox, ErrorState, Pending } from "./states";
import { TierMap } from "./TierMap";
import "./workbench.css";

const C = "Main[0]/Content[0]";
const FIG = `${C}/Frame[0]/Figure (live)[0]`;

/** A whole number as the engine sent it, grouped ("1,234", "-56"); formatting only, no arithmetic on two values. */
export const num = (n: number): string => Math.round(n).toLocaleString("en-US");

export function headline(s: StateResult): string {
  return partialPrefix(s) + NEW_COPY.headline(num(Math.abs(s.median)), num(s.p10), num(s.p90), s.median < 0);
}

/**
 * The W6 strip (build condition, final-approval.md:35 and :105): drawn from this run's own p10, median and p90 with value ticks at 0 and
 * at each of the three, never D2's strip. Positions only scale each value on its own axis; no value is derived from two others.
 */
export function RunStrip({ s, figmaKey }: { s: StateResult; figmaKey?: string }): React.JSX.Element {
  const W = 360;
  const lo = Math.min(0, s.p10);
  const hi = Math.max(0, s.p90);
  const span = hi - lo || 1;
  const x = (v: number) => 16 + ((v - lo) / span) * (W - 32);
  const ticks = [...new Set([0, s.p10, s.median, s.p90])].sort((a, b) => a - b);
  return (
    <svg className="wb-strip" width={W} height={108} viewBox={`0 0 ${W} 108`} role="img" aria-label={NEW_COPY.stripLabel(num(s.p10), num(s.median), num(s.p90))} {...fk(figmaKey)}>
      <text x={x(s.p10)} y={14} className="wb-strip-lab">{RUN_FIGMA.inTen}</text>
      <rect x={x(s.p10)} y={22} width={Math.max(1, x(s.p90) - x(s.p10))} height={2} className="wb-strip-br" />
      <rect x={x(s.p10)} y={50} width={Math.max(1, x(s.p90) - x(s.p10))} height={14} rx={7} className="wb-strip-band" />
      <circle cx={x(s.median)} cy={57} r={7} className="wb-strip-med" />
      <rect x={0} y={78} width={W} height={1} className="wb-strip-axis" />
      {ticks.map((v) => (
        <Fragment key={v}>
          <rect x={x(v) - 0.5} y={72} width={1} height={12} className="wb-strip-tick" />
          <text x={x(v)} y={100} textAnchor="middle" className="wb-strip-val">{num(v)}</text>
        </Fragment>
      ))}
    </svg>
  );
}

const backtestText = (b: boolean | null): string => (b === null ? vocabLabel("terms", "not_backtested") : b ? vocabLabel("stamp", "backtest_passed") : vocabLabel("stamp", "backtest_not_passed"));

function Counties({ rows }: { rows: CountyResult[] }): React.JSX.Element {
  const cap = useId();
  if (!rows.length) return <Empty text={NEW_COPY.emptyCounties} />;
  return (
    <div className="wb-card wb-tablewrap" tabIndex={0} role="region" aria-labelledby={cap}>
      <table className="wb-rtable">
        <caption id={cap}>{NEW_COPY.counties}</caption>
        <thead>
          <tr>{[NEW_COPY.county, NEW_COPY.median, NEW_COPY.range, NEW_COPY.tier, NEW_COPY.backtest, NEW_COPY.parcels].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.county_fips}>
              <th scope="row">{r.county_fips}</th>
              <td>{r.median === null ? (r.no_estimate_reason ?? "") : num(r.median)}</td>
              <td>{r.p10 === null || r.p90 === null ? "" : `${num(r.p10)} to ${num(r.p90)}`}</td>
              <td>{vocabLabel("coverage_tier", r.coverage_tier)}</td>
              <td>{backtestText(r.backtest_pass)}</td>
              <td>{num(r.parcels_affected)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Funnel({ stages }: { stages: FunnelStage[] }): React.JSX.Element {
  const head = useId();
  return (
    <section className="wb-card wb-funnel" aria-labelledby={head}>
      <h2 id={head}>{NEW_COPY.funnel}</h2>
      <ul>{stages.map((f) => <li key={f.name}><span>{f.name}</span><strong>{num(f.count)}</strong></li>)}</ul>
    </section>
  );
}

/**
 * V21 3b (lead decision (c)): a 2.x run's sensitivity to beta beside the headline. "computing" until the sweep job wrote it (never a
 * blank); then the state band at each sweep beta with the engine's own note; a 1.x run has none. Numbers only as the engine sent them.
 */
export function SweepBlock({ run, scenario }: { run: RunDetail; scenario: string }): React.JSX.Element | null {
  if (run.beta_sweep_status !== "computing" && run.beta_sweep_status !== "ready") return null;
  if (run.beta_sweep_status === "computing" || !run.beta_sweep) return <p className="wb-fnote">{NEW_COPY.sweepComputing}</p>;
  const rows = run.beta_sweep.filter((r) => r.scenario === scenario && r.level === "state");
  const note = rows[0]?.note ?? null;
  return (
    <>
      <table className="wb-table" aria-label={NEW_COPY.sweepTitle}>
        <caption>{NEW_COPY.sweepTitle}</caption>
        <thead>
          <tr>{NEW_COPY.sweepHead.map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.beta}>
              <td>{String(r.beta)}</td>
              <td>{r.median === null ? (r.no_estimate_reason ?? "") : num(r.median)}</td>
              <td>{r.p10 === null || r.p90 === null ? "" : `${num(r.p10)} to ${num(r.p90)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {note ? <p className="wb-fnote">{note}</p> : null}
    </>
  );
}

/** One scenario's figure: the band, the strip, the county rows (map and table) and the funnel; counties and funnel load per scenario. */
function useScenario({ projectId, run, scenario, k }: { projectId: string; run: RunDetail; scenario: string; k: (p?: string) => string | undefined }): { figure: React.ReactNode; map: React.ReactNode; tables: React.ReactNode } {
  const api = useApi();
  const counties = useLoad(() => api.runCounties(projectId, run.manifest.run_id, scenario), [api, projectId, run.manifest.run_id, scenario]);
  const funnel = useLoad(() => api.runFunnel(projectId, run.manifest.run_id, scenario), [api, projectId, run.manifest.run_id, scenario]);
  const s = run.state.find((x) => x.scenario === scenario) ?? null;
  const Undo = FIGMA_ICONS.undo;
  const over = FIGMA ? RUN_FIGMA.overline : NEW_COPY.overline(run.manifest.horizon_years);
  const head = s ? designOr("w6", FIG, headline(s)) : "";
  // V30 (LEAD DECISION 2026-11-16): "not passed" only for a backtest that ran; pooled false with no county result is "not run yet".
  const runBt = runBacktestState(s?.pooled_gate_passed, counties.state === "ready" ? counties.data.map((r) => r.backtest_pass) : []);
  const figure = s ? (
    <>
      <div className="wb-stamps">
        <Stamp kind="not-backtested" figmaKey={k(`${FIG}/Stamp[0]`)}>{vocabLabel("stamp", "builder_response_not_backtested")}</Stamp>
        {FIGMA ? null : <Stamp kind={backtestStampKind(runBt)}>{runBacktestText(runBt)}</Stamp>}
        {isPartial(s) ? <Stamp kind="estimate">{vocabLabel("source_status", "partial")}</Stamp> : null}
      </div>
      {isPartial(s) && s.partial_label ? <p className="wb-fnote">{s.partial_label}</p> : null}
      {(run.fit_notes ?? []).map((n) => <p key={n} className="wb-fnote">{n}</p>)}
      <div className="wb-fover" {...fk(k(`${FIG}/Frame[0]`))}>
        <span className="wb-over" {...fk(k(`${FIG}/Frame[0]/${over}[0]`))}>{over}</span>
      </div>
      <p className="wb-rhead" {...fk(k(`${FIG}/${head}[0]`))}>{head}</p>
      {FIGMA ? (
        <p className="wb-freset" {...fk(k(`${FIG}/Frame[1]`))}>
          <Undo size={14} {...fk(k(`${FIG}/Frame[1]/Icon/undo[0]`))} />
          <span {...fk(k(`${FIG}/Frame[1]/${designOr("w6", `${FIG}/Frame[1]`, "")}[0]`))}>{designOr("w6", `${FIG}/Frame[1]`, "")}</span>
        </p>
      ) : null}
      <RunStrip s={s} figmaKey={k(`${FIG}/Futures strip (20 dots)[0]`)} />
      <SweepBlock run={run} scenario={scenario} />
      {FIGMA ? <p className="wb-fnote" {...fk(k(`${FIG}/${RUN_FIGMA.holds}[0]`))}>{RUN_FIGMA.holds}</p> : null}
    </>
  ) : (
    <Empty text={NEW_COPY.emptyResults} />
  );
  const rows = counties.state === "ready" ? counties.data : [];
  const map = <TierMap rows={rows} figmaKey={k(`${C}/Frame[1]/Frame[0]/Map/Florida counties[0]`)} />;
  const tables = FIGMA ? null : (
    <>
      {counties.state === "error" ? <ErrorBox error={counties.error} /> : counties.state === "pending" ? <Pending /> : <Counties rows={rows} />}
      {funnel.state === "error" ? <ErrorBox error={funnel.error} /> : funnel.state === "ready" && funnel.data.length ? <Funnel stages={funnel.data} /> : null}
    </>
  );
  return { figure, map, tables };
}

function Results({ projectId, run, k }: { projectId: string; run: RunDetail; k: (p?: string) => string | undefined }): React.JSX.Element {
  const [scenario, setScenario] = useState(run.manifest.scenarios[0] ?? "");
  const pick = useId();
  const { figure, map, tables } = useScenario({ projectId, run, scenario, k });
  const title = FIGMA ? RUN_FIGMA.w6Title : NEW_COPY.resultsTitle;
  return (
    <>
      <div className="wb-col wb-results" {...fk(k(`${C}/Frame[0]`))}>
        <h1 className="wb-h1"><span {...fk(k(`${C}/Frame[0]/${title}[0]`))}>{title}</span></h1>
        {FIGMA ? <p className="wb-lead wb-rlead" {...fk(k(`${C}/Frame[0]/${RUN_FIGMA.w6Lead}[0]`))}>{RUN_FIGMA.w6Lead}</p> : null}
        {!FIGMA && run.manifest.scenarios.length > 1 ? (
          <p className="wb-scen">
            <label htmlFor={pick}>{NEW_COPY.scenario}</label>
            <select id={pick} value={scenario} onChange={(e) => setScenario(e.target.value)}>
              {run.manifest.scenarios.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </p>
        ) : null}
        <section className="wb-card wb-figure" aria-label={NEW_COPY.resultsTitle} {...fk(k(FIG))}>{figure}</section>
        {FIGMA ? <div className="wb-f6slot" aria-hidden="true" {...fk(k(`${C}/Frame[0]/Frame[0]`))} /> : null}
        {tables}
      </div>
      <div className="wb-aside wb-raside" {...fk(k(`${C}/Frame[1]`))}>
        <div className="wb-mapcard" {...fk(k(`${C}/Frame[1]/Frame[0]`))}>
          {map}
          <p {...fk(k(`${C}/Frame[1]/Frame[0]/${COPY.tierNote}[0]`))}>{COPY.tierNote}</p>
        </div>
        {FIGMA ? <Between k={k} /> : null}
      </div>
    </>
  );
}

/** Figma mode only: the "Need a value between points?" card (the job it offers is F6/V25). */
function Between({ k }: { k: (p?: string) => string | undefined }): React.JSX.Element {
  const B = `${C}/Frame[1]/Frame[1]`;
  const body = designOr("w6", B, "");
  const label = designOr("w6", `${B}/Button[0]`, "");
  return (
    <section className="wb-card wb-between" {...fk(k(B))}>
      <h2><span {...fk(k(`${B}/${RUN_FIGMA.between}[0]`))}>{RUN_FIGMA.between}</span></h2>
      <p {...fk(k(`${B}/${body}[0]`))}>{body}</p>
      <Button kind="secondary" size="m" figmaKey={k(`${B}/Button[0]`)}><span {...fk(k(`${B}/Button[0]/Label[0]`))}>{label}</span></Button>
    </section>
  );
}

export default function ResultsPage(): React.JSX.Element {
  const { id = "", run: runId = "" } = useParams();
  const api = useApi();
  const load = useProjectData(id);
  const run = useLoad<RunDetail>(() => api.getRun(id, runId), [api, id, runId]);
  const frame = "w6";
  const k = keyer(frame);
  const top = designOr(frame, "Main[0]/Workbench top bar[0]", NEW_COPY.resultsTop(runId));
  if (load.state !== "ready" || run.state !== "ready") {
    const error = load.state === "error" ? load.error : run.state === "error" ? run.error : null;
    return (
      <Shell frame={frame} active="results" project={load.state === "ready" ? load.data.project : null} side={load.state === "ready" ? sideState(load.data) : {}} title={top} tray={trayFor(load.state === "ready" ? load.data.jobs : null)}>
        {error ? <ErrorState error={error} /> : <Pending />}
      </Shell>
    );
  }
  const d = load.data;
  return (
    <Shell frame={frame} active="results" project={d.project} side={sideState(d)} title={top} tray={trayFor(d.jobs)}>
      <Results key={run.data.manifest.run_id} projectId={d.project.id} run={run.data} k={k} />
    </Shell>
  );
}
