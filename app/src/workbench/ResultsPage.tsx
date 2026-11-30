// W6 static results (/workbench/projects/:id/runs/:run): GET /runs/{id} (state[] per scenario; scenario names from manifest.scenarios),
// then /counties?scenario= and /funnel?scenario=. The bill-effect band is the engine's own median, p10 and p90 from state[] and the county
// rows; the page never subtracts two percentiles and makes no diff call. Session F5 made it (WP3); Publish stays locked (V28 owns the unlock).
// Session V27 (F6): the lever sliders (GET levers, V25 evaluate, saved points, the job lane; one lever moves at a time and the figure shows
// the shown point), the exact-point chip (hidden while re-running) and the D-3.2 re-running line. The between-points job stays figma only.
// Live test 2026-11-30 (J6, BUG-31 and BUG-32): Not modeled scenarios, the legacy stamp, the never-blank levers tab, missing-input reasons,
// the baseline level beside the Census BPS permits the run read, the tier legend and county names.
import { Fragment, useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, useParams, useNavigate } from "react-router";
import { vocabLabel } from "../api/vocab";
import { isPartial, partialPrefix } from "../data/partial";
import type { CountyResult, FunnelStage, RunDetail, StateResult } from "../api/workbench";
import { Button } from "../kit/Controls";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { backtestStampKind, backtestText as runBacktestText, runBacktestState } from "../data/backtest";
import { Stamp } from "../kit/Stamp";
import { type JobState, jobText as jobTextFor, useLiveRegion } from "../kit/LiveRegion";
import { nearestIndex } from "../kit/GridSlider";
import { loadValidator } from "../data/source";
import type { LeverOut, WorkbenchApi } from "../api/workbench";
import { ApiError } from "../api/workbench";
import { createLiveLever, type LiveLever, type LiveState } from "./liveLever";
import { barHeights, formatLevel, type LeverPoint, pointOf } from "./levers";
import { type LeverCardData, LeverPanel } from "./LeverPanel";
import { designOr, FIGMA, keyer, useApi, useLoad } from "./client";
import { COPY, NEW_COPY, RUN_FIGMA, RUN_FIGMA_RERUNNING } from "./copy";
import { sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor } from "./Shell";
import { Empty, ErrorBox, ErrorState, Pending } from "./states";
import { TierLegend, TierMap } from "./TierMap";
import { countyTotal, MapCanvas, PlaceCard, PlaceRank, usePlaceMap } from "./PlaceMap";
import "./workbench.css";

const C = "Main[0]/Content[0]";
const EXACT = vocabLabel("source_status", "exact_point");
const FIG = `${C}/Frame[0]/Figure (live)[0]`;

/** A whole number as the engine sent it, grouped ("1,234", "-56"); formatting only, no arithmetic on two values. */
export const num = (n: number): string => Math.round(n).toLocaleString("en-US");

/**
 * J6: RunDetail and county fields the API sends since job J3 (api/b2p_api/runs.py), read through these local types so the page compiles
 * before and after the OpenAPI types are regenerated (types.ts is generated, never hand-edited).
 */
type NotModeled = { scenario: string; approved: number; clauses: Array<{ id: string; field: string; clause: string }> };
type BpsAnchor = { county_fips: string; first_year: number; last_year: number; units: number; per_year: number; ceiling_per_year: number; ceiling_binding: string; source_urls: string[] };
type RunExtras = {
  legacy_model?: string | null;
  not_modeled?: NotModeled[];
  missing_inputs?: Array<{ scenario: string; field: string; parcels: number }>;
  bps_anchors?: BpsAnchor[];
  // F2 (J-SIM heavy tail): per scenario, the mean of the state's today and bill level draws, read by the API from outcome_draws.parquet.
  level_means?: Record<string, { today: number; bill: number }>;
};
const extras = (run: RunDetail): RunExtras => run as RunExtras;
const countyName = (r: CountyResult): string | null => r.county_name ?? null;
const MISSING_TOP = 5;
/** J6 BUG-31: the scenario's not-modeled row (no approved clause reaches the model), or null; figma mode draws none. */
const notModeledOf = (run: RunDetail, scenario: string): NotModeled | null => (FIGMA ? null : ((extras(run).not_modeled ?? []).find((n) => n.scenario === scenario) ?? null));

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

function Counties({ rows, notModeled = false }: { rows: CountyResult[]; notModeled?: boolean }): React.JSX.Element {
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
              <th scope="row">{countyName(r) ? `${countyName(r)} (${r.county_fips})` : r.county_fips}</th>
              <td>{notModeled ? NEW_COPY.notModeledCell : r.median === null ? (r.no_estimate_reason ?? "") : num(r.median)}</td>
              <td>{notModeled || r.p10 === null || r.p90 === null ? "" : `${num(r.p10)} to ${num(r.p90)}`}</td>
              <td>{vocabLabel("coverage_tier", r.coverage_tier)}</td>
              <td>{backtestText(r.backtest_pass)}</td>
              <td>{notModeled ? "" : num(r.parcels_affected)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Lead walk 2026-11-23: one county's ADU line (adu.json, D-1.41) in words; ADUs are never part of the permits change above it. */
function aduLine(r: NonNullable<RunDetail["adu"]>[number]): string {
  if (r.median === null || r.p10 === null || r.p90 === null) return `${r.units_basis}: no estimate (${r.no_estimate_reason ?? ""}). ${r.label}.`;
  const whole = (x: number): number => Math.round(x) || 0; // || 0: a small negative rounds to -0, never printed
  const m = whole(r.median);
  const dir = m < 0 ? `about ${num(-m)} fewer` : `about ${num(m)} more`;
  return `${r.units_basis}: ${dir}; in 8 of 10 futures between ${num(whole(r.p10))} and ${num(whole(r.p90))}. ${r.label}.`;
}

/** J6 BUG-32 (2): the top NOT FOUND fields behind "missing inputs" with their parcel counts, largest first; "" when the run sent none. */
function missingWhy(run: RunDetail, scenario: string): string {
  const rows = (extras(run).missing_inputs ?? []).filter((r) => r.scenario === scenario);
  const top = [...rows].sort((a, b) => b.parcels - a.parcels).slice(0, MISSING_TOP);
  return top.length ? NEW_COPY.missingWhy(top.map((r) => `${r.field} ${num(r.parcels)}`).join("; ")) : "";
}

function Funnel({ stages, why }: { stages: FunnelStage[]; why: string }): React.JSX.Element {
  const head = useId();
  return (
    <section className="wb-card wb-funnel" aria-labelledby={head}>
      <h2 id={head}>{NEW_COPY.funnel}</h2>
      <ul>{stages.map((f) => <li key={f.name}><span>{f.name}</span><strong>{num(f.count)}</strong></li>)}</ul>
      {why ? <p className="wb-fnote">{why}</p> : null}
    </section>
  );
}

/**
 * J6 BUG-32 (4): the baseline level (homes permitted without the bill, the engine's today band) with its calibration state, and each
 * Census BPS anchor the run's demand ceiling read with its source files. Values as the API sent them; none derived from two others.
 */
function Baseline({ run, s, names, notModeled }: { run: RunDetail; s: StateResult; names: Map<string, string>; notModeled: boolean }): React.JSX.Element | null {
  const x = extras(run);
  const anchors = x.bps_anchors ?? [];
  const bill = notModeled ? null : (s.bill ?? null); // round 2: a not-modeled scenario's bill level is no tested effect
  if (!s.today && !bill && !anchors.length && !x.legacy_model) return null;
  const mean = x.level_means?.[s.scenario]?.today;
  const billMean = x.level_means?.[s.scenario]?.bill;
  const calib = x.legacy_model ? NEW_COPY.uncalibrated : anchors.length ? NEW_COPY.calibrated : NEW_COPY.noBps;
  return (
    <>
      {s.today ? <p className="wb-fnote">{NEW_COPY.baselineLevel(num(s.today.median), num(s.today.p10), num(s.today.p90), run.manifest.horizon_years, mean === undefined ? undefined : num(mean))}</p> : null}
      {bill ? <p className="wb-fnote">{NEW_COPY.billLevel(num(bill.median), num(bill.p10), num(bill.p90), run.manifest.horizon_years, billMean === undefined ? undefined : num(billMean))}</p> : null}
      <p className="wb-fnote">{calib}</p>
      {anchors.map((a) => (
        <p key={a.county_fips} className="wb-fnote">
          {NEW_COPY.bpsAnchor(names.get(a.county_fips) ?? a.county_fips, a.first_year, a.last_year, num(a.units), num(a.per_year))} {NEW_COPY.bpsCeiling(num(a.ceiling_per_year), a.ceiling_binding)}
          {a.source_urls.map((u) => (
            <Fragment key={u}>
              {" "}
              <a href={u} target="_blank" rel="noreferrer">{/co(\d{4})a\.txt/.exec(u)?.[1] ?? NEW_COPY.bpsSource}</a>
            </Fragment>
          ))}
        </p>
      ))}
    </>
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
              <td>{String(Number(r.beta.toPrecision(3)))}</td>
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
/** What the lever panel lays over the figure: the shown point (null: the run itself), the re-running line, the chip and the reset row. */
type LiveView = { shown: LeverPoint | null; busy: boolean; busyText: string; reset: (() => void) | null };

function useScenario({ projectId, run, scenario, k, frame, live }: { projectId: string; run: RunDetail; scenario: string; k: (p?: string) => string | undefined; frame: string; live: LiveView }): { figure: React.ReactNode; map: React.ReactNode; tables: React.ReactNode; sweep: React.ReactNode; countiesEl: React.ReactNode; funnelEl: React.ReactNode; county: string; navigate: ReturnType<typeof useNavigate> } {
  const api = useApi();
  const counties = useLoad(() => api.runCounties(projectId, run.manifest.run_id, scenario), [api, projectId, run.manifest.run_id, scenario]);
  const funnel = useLoad(() => api.runFunnel(projectId, run.manifest.run_id, scenario), [api, projectId, run.manifest.run_id, scenario]);
  const navigate = useNavigate();
  const rows = counties.state === "ready" ? counties.data : [];
  const names = new Map(rows.flatMap((r) => (countyName(r) ? [[r.county_fips, countyName(r) as string] as const] : [])));
  const s0 = run.state.find((x) => x.scenario === scenario) ?? null;
  // F6: a settled point other than the run's own replaces the run's median and range (each value as the engine sent it for that point).
  const s = s0 && live.shown && live.shown.median !== null && live.shown.p10 !== null && live.shown.p90 !== null ? { ...s0, median: live.shown.median, p10: live.shown.p10, p90: live.shown.p90 } : s0;
  // J6 BUG-31: no approved clause of this scenario reaches the model, so its 0 is no tested effect: no range, strip or exact chip.
  const nm = notModeledOf(run, scenario);
  const o = live.busy ? 1 : 0; // the re-running frame puts its line first, so the overline and reset rows move down one
  const Undo = FIGMA_ICONS.undo;
  const over = FIGMA ? RUN_FIGMA.overline : NEW_COPY.overline(run.manifest.horizon_years);
  const head = nm ? (nm.approved === 0 ? NEW_COPY.notModeledNone : NEW_COPY.notModeled(nm.clauses.length, nm.approved)) : s ? designOr(frame, FIG, headline(s)) : "";
  const resetText = FIGMA ? designOr(frame, `${FIG}/Frame[${o + 1}]`, "") : s0 ? NEW_COPY.leverReset(num(s0.median)) : "";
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
      {(run.adu ?? []).filter((r) => r.scenario === scenario).map((r) => <p key={r.county_fips} className="wb-fnote">{aduLine(r)}</p>)}
      {live.busy ? (
        <p className="wb-fbusy" role="status" {...fk(k(`${FIG}/Frame[0]`))}>
          <span {...fk(k(`${FIG}/Frame[0]/${live.busyText}[0]`))}>{live.busyText}</span>
        </p>
      ) : null}
      <div className="wb-fover" {...fk(k(`${FIG}/Frame[${o}]`))}>
        <span className="wb-over" {...fk(k(`${FIG}/Frame[${o}]/${over}[0]`))}>{over}</span>
        <span className="wb-fline" aria-hidden="true" {...fk(k(`${FIG}/Frame[${o}]/Frame[0]`))} />
        {live.busy || nm ? null : (
          <span className="wb-fchip" {...fk(k(`${FIG}/Frame[${o}]/Frame[1]`))}>
            <span {...fk(k(`${FIG}/Frame[${o}]/Frame[1]/${EXACT}[0]`))}>{EXACT}</span>
          </span>
        )}
      </div>
      <p className="wb-rhead" {...fk(k(`${FIG}/${head}[0]`))}>{head}</p>
      {nm && nm.clauses.length ? (
        <ul className="wb-fnote" aria-label={NEW_COPY.notModeledList}>
          {nm.clauses.map((c) => <li key={c.id}>{`${c.field}: ${c.clause}`}</li>)}
        </ul>
      ) : null}
      {FIGMA || live.reset ? (
        <p className="wb-freset" {...fk(k(`${FIG}/Frame[${o + 1}]`))}>
          <Undo size={14} {...fk(k(`${FIG}/Frame[${o + 1}]/Icon/undo[0]`))} />
          {live.reset ? (
            <button type="button" className="wb-linkbtn" onClick={live.reset}>{resetText}</button>
          ) : (
            <span {...fk(k(`${FIG}/Frame[${o + 1}]/${resetText}[0]`))}>{resetText}</span>
          )}
        </p>
      ) : null}
      {nm ? null : <RunStrip s={s} figmaKey={k(`${FIG}/Futures strip (20 dots)[0]`)} />}
      {FIGMA ? null : <Baseline run={run} s={s0 ?? s} names={names} notModeled={nm !== null} />}
      {FIGMA ? <SweepBlock run={run} scenario={scenario} /> : null}
      {FIGMA ? <p className="wb-fnote" {...fk(k(`${FIG}/${RUN_FIGMA.holds}[0]`))}>{RUN_FIGMA.holds}</p> : null}
    </>
  ) : (
    <Empty text={NEW_COPY.emptyResults} />
  );
  const map = <TierMap rows={rows} figmaKey={k(`${C}/Frame[1]/Frame[0]/Map/Florida counties[0]`)} />;
  const tables = FIGMA ? null : (
    <>
      {counties.state === "error" ? <ErrorBox error={counties.error} /> : counties.state === "pending" ? <Pending /> : <Counties rows={rows} />}
      {funnel.state === "error" ? <ErrorBox error={funnel.error} /> : funnel.state === "ready" && funnel.data.length ? <Funnel stages={funnel.data} why="" /> : null}
    </>
  );
  const sweep = <SweepBlock run={run} scenario={scenario} />;
  const countiesEl = counties.state === "error" ? <ErrorBox error={counties.error} /> : counties.state === "pending" ? <Pending /> : <Counties rows={rows} notModeled={nm !== null} />;
  const funnelEl = funnel.state === "error" ? <ErrorBox error={funnel.error} /> : funnel.state === "ready" && funnel.data.length ? <Funnel stages={funnel.data} why={missingWhy(run, scenario)} /> : <p className="wb-fnote">No funnel for this scenario.</p>;
  return { figure, map, tables, sweep, countiesEl, funnelEl, county: countyLabel(rows), navigate };
}

/** The county the place map names: the run's only county, else "the run's counties". */
function countyLabel(rows: CountyResult[]): string {
  const names: Record<string, string> = { "12001": "Alachua" };
  return rows.length === 1 ? (countyName(rows[0]) ?? names[rows[0].county_fips] ?? `county ${rows[0].county_fips}`) : "the run's counties";
}

const HOLDS = vocabLabel("terms", "no_feedback");
const BAR_MAX = 75.7; // px: the tallest bar of the frame's lever cards
const POLL_MS = 500;
// Lead 2026-11-23: the levers that act through the builder response, so at beta 0 they move nothing.
const BETA_BOUND = new Set(["cost_scale", "fee_multiplier", "rent_scale"]);

/** Follow a job to its end over GET /jobs/{id}, reporting each state it passes through. */
async function followJob(api: WorkbenchApi, jobId: string, onState: (state: string) => void): Promise<"done" | "failed" | "cancelled"> {
  for (;;) {
    const j = await api.getJob(jobId);
    onState(j.state);
    if (j.state === "done" || j.state === "failed" || j.state === "cancelled") return j.state;
    await new Promise((r) => setTimeout(r, POLL_MS));
  }
}

/**
 * F6: the lever panel's data and the one live lever. Levers and bars come from GET levers and the saved points; a move asks V25's evaluate
 * through the controller (liveLever.ts), so the panel shows the previous values busy until the point settles. One lever moves at a time
 * (a point moves one lever, the others stay at the run's own value). Figma mode reads the drawn level of each lever from its chip.
 */
function useLevers({ api, projectId, run, scenario, frame, k }: { api: WorkbenchApi; projectId: string; run: RunDetail; scenario: string; frame: string; k: (p?: string) => string | undefined }) {
  const rid = run.manifest.run_id;
  const runHash = run.manifest.run_hash ?? rid;
  const levers = useLoad(() => api.listLevers(projectId, rid), [api, projectId, rid]);
  const list: LeverOut[] = levers.state === "ready" ? levers.data : [];
  const want = useCallback((lever: string, level: number) => ({ runHash, lever, level, scenario, holds: HOLDS }), [runHash, scenario]);
  const bars = useLoad(async () => {
    if (!list.length) return [] as Array<Array<number | null>>;
    const v = await loadValidator();
    return Promise.all(list.map((l) => Promise.all(l.levels.map(async (lv) => {
      const body = await api.readPoint(projectId, rid, l.id, lv).catch(() => null);
      if (body === null) return null;
      try {
        return pointOf(v, body, want(l.id, lv)).median;
      } catch {
        return null; // a point that fails its checks draws no bar
      }
    }))));
  }, [api, projectId, rid, levers.state, want]); // prettier-ignore
  const s0 = run.state.find((x) => x.scenario === scenario) ?? null;
  const live = useLiveRegion();
  const [active, setActive] = useState<{ lever: string; ctl: LiveLever<LeverPoint> } | null>(null);
  const [st, setSt] = useState<LiveState<LeverPoint> | null>(null);
  const said = useRef("");
  useEffect(() => {
    setActive(null);
    setSt(null);
  }, [scenario, rid]);
  const onMove = useCallback((leverId: string, index: number) => {
    const l = list.find((x) => x.id === leverId);
    if (!l || !s0) return;
    let a = active;
    if (!a || a.lever !== leverId) {
      const initial: LeverPoint = { level: l.default, run_hash: runHash, median: s0.median, p10: s0.p10, p90: s0.p90 };
      const ctl = createLiveLever<LeverPoint>({
        evaluate: async (level) => {
          const r = await api.evaluate(projectId, rid, leverId, level);
          return r.kind === "job" ? r : { kind: "point", point: pointOf(await loadValidator(), r.point, want(leverId, level)) };
        },
        follow: (jobId, onState) => followJob(api, jobId, (state) => {
          onState(state);
          if (["queued", "running", "done", "failed", "cancelled"].includes(state)) live.job(state as JobState);
        }),
        read: async (level) => {
          const body = await api.readPoint(projectId, rid, leverId, level);
          return body === null ? null : pointOf(await loadValidator(), body, want(leverId, level));
        },
        check: () => null, // pointOf checked the run, lever, level, validator and the no-feedback line
        summary: (p) => (p.median === null || p.p10 === null || p.p90 === null ? "" : NEW_COPY.leverSummary(num(p.median), num(p.p10), num(p.p90))),
      }, initial);
      ctl.subscribe(setSt);
      a = { lever: leverId, ctl };
      setActive(a);
      setSt(ctl.state());
    }
    void a.ctl.move(l.levels[index]);
  }, [active, api, list, live, projectId, rid, runHash, s0, want]); // prettier-ignore
  useEffect(() => {
    if (st?.announce && st.announce !== said.current) {
      said.current = st.announce;
      live.result(st.announce);
    }
  }, [st?.announce, live]);
  const figmaBusy = FIGMA && frame === "w6-rerunning";
  const busy = figmaBusy || Boolean(st?.busy);
  const B = `${C}/Frame[0]/Frame[0]`;
  const heights = bars.state === "ready" ? barHeights(bars.data, BAR_MAX) : list.map((l) => l.levels.map(() => 0));
  const cards: LeverCardData[] = list.map((l, j) => {
    const K = `${B}/Lever: ${l.label}[0]`;
    const drawn = FIGMA ? Number(designOr(frame, `${K}/Frame[0]/Frame[1]`, "").replace(/[^\d.]/g, "")) : NaN;
    const level = active?.lever === l.id && st ? st.level : Number.isFinite(drawn) ? l.levels[nearestIndex(l.levels, drawn)] : l.default;
    return {
      id: l.id,
      label: l.label,
      unit: l.unit,
      levels: l.levels,
      index: Math.max(0, l.levels.indexOf(level)),
      bars: heights[j] ?? l.levels.map(() => 0),
      medians: bars.state === "ready" ? (bars.data[j] ?? []) : l.levels.map(() => null),
      // Figma: the frame's caption (a data string), or its copy note where the frame's note is copy (RUN_FIGMA.leverNotes).
      why:
        !FIGMA && BETA_BOUND.has(l.id) && bars.state === "ready" && s0 !== null && (bars.data[j] ?? []).length === l.levels.length && (bars.data[j] ?? []).every((m) => m !== null && m === s0.median)
          ? NEW_COPY.leverFlat
          : null,
      note: FIGMA ? designOr(frame, K, "") || (RUN_FIGMA.leverNotes[(RUN_FIGMA.levers as readonly string[]).indexOf(l.label)] ?? "") : NEW_COPY.leverNote(formatLevel(l.unit, l.default)),
    };
  });
  const moved = active && st && !st.busy && st.shown.level !== list.find((x) => x.id === active.lever)?.default ? st.shown : null;
  const busyText = import.meta.env.MODE === "figma" ? RUN_FIGMA_RERUNNING : st ? NEW_COPY.leverBusy(st.shownRunHash) : "";
  const view: LiveView = {
    shown: moved,
    busy,
    busyText: st?.job ? `${busyText} ${jobTextOf(st.job.state)}` : busyText,
    reset: moved ? () => { setActive(null); setSt(null); } : null, // prettier-ignore
  };
  const error = levers.state === "error" && !(levers.error instanceof ApiError && levers.error.status === 404) ? levers.error : st?.error ?? null;
  const panel = (
    <>
      <LeverPanel levers={cards} busy={busy} onMove={onMove} k={(p) => k(`${B}${p}`)} />
      {error ? <p className="wb-fnote" role="alert">{error instanceof Error ? error.message : String(error)}</p> : null}
      {live.region}
    </>
  );
  // J6 BUG-32 (1): settled once the levers answered (a 404 is a run with no levers route).
  const settled = levers.state === "ready" || (levers.state === "error" && levers.error instanceof ApiError && levers.error.status === 404);
  return { view, panel, has: cards.length > 0, settled };
}

const jobTextOf = (state: string): string => (["queued", "running", "done", "failed", "cancelled"].includes(state) ? jobTextFor(state as JobState) : state);

function Results({ projectId, run, k, frame }: { projectId: string; run: RunDetail; k: (p?: string) => string | undefined; frame: string }): React.JSX.Element {
  const api = useApi();
  const [scenario, setScenario] = useState(run.manifest.scenarios[0] ?? "");
  const pick = useId();
  const levers = useLevers({ api, projectId, run, scenario, frame, k });
  const sc = useScenario({ projectId, run, scenario, k, frame, live: levers.view });
  const { figure, map, tables } = sc;
  const title = FIGMA ? RUN_FIGMA.w6Title : NEW_COPY.resultsTitle;
  const select =
    !FIGMA && run.manifest.scenarios.length > 1 ? (
      <p className="wb-scen">
        <label htmlFor={pick}>{NEW_COPY.scenario}</label>
        <select id={pick} value={scenario} onChange={(e) => setScenario(e.target.value)}>
          {run.manifest.scenarios.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </p>
    ) : null;
  if (!FIGMA) return <LiveResults projectId={projectId} run={run} scenario={scenario} select={select} levers={levers} sc={sc} title={title} />;
  return (
    <>
      <div className="wb-col wb-results" {...fk(k(`${C}/Frame[0]`))}>
        <h1 className="wb-h1"><span {...fk(k(`${C}/Frame[0]/${title}[0]`))}>{title}</span></h1>
        <p className="wb-lead wb-rlead" {...fk(k(`${C}/Frame[0]/${RUN_FIGMA.w6Lead}[0]`))}>{RUN_FIGMA.w6Lead}</p>
        <section className="wb-card wb-figure" aria-label={NEW_COPY.resultsTitle} data-busy={levers.view.busy ? "" : undefined} {...fk(k(FIG))}>
          {levers.view.busy ? <svg className="wb-fstale" aria-hidden="true"><rect rx="12" ry="12" /></svg> : null}
          {figure}
        </section>
        {levers.panel}
        {tables}
      </div>
      <div className="wb-aside wb-raside" {...fk(k(`${C}/Frame[1]`))}>
        <div className="wb-mapcard" {...fk(k(`${C}/Frame[1]/Frame[0]`))}>
          {map}
          <p {...fk(k(`${C}/Frame[1]/Frame[0]/${COPY.tierNote}[0]`))}>{COPY.tierNote}</p>
        </div>
        <Between k={k} />
      </div>
    </>
  );
}

type Tab = "levers" | "funnel" | "counties";
/** The map layer button's label, capitalised from the vocabulary term. */
const CHANGE_TERM = vocabLabel("terms", "change_in_homes");
const CHANGE_CAP = CHANGE_TERM.charAt(0).toUpperCase() + CHANGE_TERM.slice(1);
const TABS: Array<[Tab, string]> = [
  ["levers", "Sensitivity and levers"],
  ["funnel", "Eligibility funnel"],
  ["counties", "Counties"],
];

/** Team lead 2026-11-25 (Figma R1a, approved): the answer and the map on the first screen, the place list beside the map, a card for
 *  the picked place, and the deeper tables in tabs underneath, so nothing needs a long scroll. */
function LiveResults({ projectId, run, scenario, select, levers, sc, title }: { projectId: string; run: RunDetail; scenario: string; select: React.ReactNode; levers: ReturnType<typeof useLevers>; sc: ReturnType<typeof useScenario>; title: string }): React.JSX.Element {
  const rid = run.manifest.run_id;
  const pm = usePlaceMap(projectId, rid, scenario);
  const [picked, setPicked] = useState<string | null>(null);
  const [layer, setLayer] = useState<"change" | "tier">("change");
  const [tab, setTab] = useState<Tab>("levers");
  const tabIds = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  // J6 round 2: a not-modeled scenario has no per-place change, so no rank, change layer or place card; the tier map and a note stay.
  const nm = notModeledOf(run, scenario);
  const ready = !nm && pm.state === "ready" && pm.data.shapes.length > 0 ? pm.data : null;
  const shape = ready?.shapes.find((s) => s.id === picked) ?? null;
  const parcels = (city?: string) => `/workbench/projects/${encodeURIComponent(projectId)}/parcels${city ? `?q=${encodeURIComponent(city)}` : ""}`;
  const review = `/workbench/projects/${encodeURIComponent(projectId)}/review`;
  const layerSwitch = ready ? (
    <span className="seg" role="group" aria-label="Map layer">
      <button type="button" aria-pressed={layer === "change"} onClick={() => setLayer("change")}>{CHANGE_CAP}</button>
      <button type="button" aria-pressed={layer === "tier"} onClick={() => setLayer("tier")}>Coverage tier</button>
    </span>
  ) : null;
  const onTabKey = (e: React.KeyboardEvent, i: number): void => {
    const n = e.key === "ArrowRight" ? (i + 1) % TABS.length : e.key === "ArrowLeft" ? (i + TABS.length - 1) % TABS.length : -1;
    if (n < 0) return;
    e.preventDefault();
    setTab(TABS[n][0]);
    tabRefs.current[n]?.focus();
  };
  const assumptions = (run.manifest.assumptions as { version?: string } | undefined)?.version;
  const legacy = extras(run).legacy_model ?? null;
  const noSweep = run.beta_sweep_status === "not_applicable";
  return (
    <div className="rr">
      {legacy ? (
        <div className="wb-err" role="alert">
          <p className="wb-err-head">{legacy}</p>
        </div>
      ) : null}
      <header className="rr-head">
        <div className="rr-title">
          <h1 className="wb-h1 rr-h1">{title}</h1>
          <p className="rr-chips">
            <span className="chip mono">run {rid.slice(0, 8)}</span>
            <span className="chip mono">{run.manifest.draws.toLocaleString("en-US")} futures</span>
            {assumptions ? <span className="chip mono">assumptions {assumptions}</span> : null}
            <span className="chip mono">data {run.manifest.data_snapshot_date}</span>
          </p>
        </div>
        {select}
        <Link className="btn secondary m" to={parcels()}>Open parcel lookup</Link>
      </header>
      <div className="rr-hero">
        <section className="wb-card rr-answer wb-figure" aria-label={NEW_COPY.resultsTitle} data-busy={levers.view.busy ? "" : undefined}>
          {levers.view.busy ? <svg className="wb-fstale" aria-hidden="true"><rect rx="12" ry="12" /></svg> : null}
          {sc.figure}
          {ready ? (
            <div className="rr-places">
              <h2 className="rr-h2">Where the change lands <span>median · 5 years</span></h2>
              <PlaceRank map={ready} county={sc.county} picked={picked} onPick={(id) => { setPicked(id); setLayer("change"); }} />
              <p className="wb-fnote">New subdivisions are counted in the county total only.</p>
            </div>
          ) : null}
        </section>
        <section className="rr-map" aria-label="Map">
          {ready && layer === "change" ? (
            <MapCanvas map={ready} county={sc.county} picked={picked} onPick={setPicked} controls={layerSwitch}>
              {shape ? (
                <PlaceCard shape={shape} county={sc.county} total={countyTotal(ready)} onClose={() => setPicked(null)} onFind={(city) => sc.navigate(parcels(city))} onRules={() => sc.navigate(review)} />
              ) : null}
            </MapCanvas>
          ) : (
            <div className="rr-tier">
              {layerSwitch ? <div className="rr-tier-top">{layerSwitch}</div> : null}
              {nm ? <p className="wb-fnote">{NEW_COPY.notModeledMap}</p> : null}
              {sc.map}
              <TierLegend />
              <p className="wb-fnote">{COPY.tierNote}</p>
            </div>
          )}
        </section>
      </div>
      <section className="wb-card rr-tabs">
        <div className="rr-tablist" role="tablist" aria-label="More about this run">
          {TABS.map(([id, label], i) => (
            <button
              key={id}
              ref={(el) => { tabRefs.current[i] = el; }}
              type="button"
              role="tab"
              id={`${tabIds}-t-${id}`}
              aria-controls={`${tabIds}-p-${id}`}
              aria-selected={tab === id}
              tabIndex={tab === id ? 0 : -1}
              onClick={() => setTab(id)}
              onKeyDown={(e) => onTabKey(e, i)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="rr-panel" role="tabpanel" id={`${tabIds}-p-${tab}`} aria-labelledby={`${tabIds}-t-${tab}`}>
          {tab === "levers" ? (
            <>
              {sc.sweep}
              {noSweep ? <p className="wb-fnote">{NEW_COPY.sweepNone(Boolean(legacy))}</p> : null}
              {levers.panel}
              {levers.settled && !levers.has ? <p className="wb-fnote">{NEW_COPY.leversNone(Boolean(legacy))}</p> : null}
            </>
          ) : tab === "funnel" ? (
            sc.funnelEl
          ) : (
            sc.countiesEl
          )}
        </div>
      </section>
    </div>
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
  const frame = FIGMA && new URLSearchParams(window.location.search).get("figma-state") === "re-running" ? "w6-rerunning" : "w6";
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
      <Results key={run.data.manifest.run_id} projectId={d.project.id} run={run.data} k={k} frame={frame} />
    </Shell>
  );
}
