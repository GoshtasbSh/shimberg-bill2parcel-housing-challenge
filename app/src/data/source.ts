// The read interface every public page uses (RUNBOOK-v3 F2, ARCH-18): DataSource, its unit types and its one discriminated result type.
// Session F2 made it (WP3). Every method takes the route run_hash first, checks it against the ARCH-4 pattern before any load, loads one
// unit, and passes every Figure through the V09 runtime validator (app/src/api/validate.ts, loaded lazily so it is not in the first-route
// chunk). createSource() holds that logic once; FixtureSource (fixtureSource.ts) and the V28 static and API adapters only supply a
// UnitLoader, so callers never change. No fetch code lives here.
import type { AnswersFile, CountyFigure, Figure, StateFigure } from "../api/figure";
import type { BetaPoint, BetaSweep } from "../charts/RankAcrossBeta";

// ---------------------------------------------------------------------------------------------------------------------------------
// Result: one discriminated union. Narrow on `status` (or on the literal flag of each variant).

/** A unit that loaded and passed the validator. `fixture` is true when the run is a fixture (FIXTURE banner, ARCH-18). */
export type Ok<T> = { status: "ok"; ok: true; figure: T; fixture: boolean };
/** ARCH-17 refusal: the unit failed the V09 validator (or the unit checks). Nothing of it is ever rendered. */
export type Refused = {
  status: "refused";
  refused: true;
  schema_version: string | null;
  run_hash: string | null;
  /** V27: the run publishes no such unit (an unlisted file): pages say "not computed". Without it a published unit failed its check. */
  absent?: true;
};
/** The run_hash is malformed (ARCH-4) or not in this workspace; latest_run_of_bill is the newest run of the bill when known. */
export type UnknownRun = { status: "unknown_run"; unknown_run: true; latest_run_of_bill: string | null };
/** A newer run replaced this one: render read-only with the "superseded by <run>" banner (D-3.3). */
export type Superseded<T> = { status: "superseded"; superseded: true; by: string; figure: T; fixture: boolean };
export type Result<T> = Ok<T> | Refused | UnknownRun | Superseded<T>;
export type ResultStatus = Result<unknown>["status"];

// ---------------------------------------------------------------------------------------------------------------------------------
// Units. Figure-bearing units hold V09 Figure types only (figure.ts); the others are typed here until their schema exists.

/** One place-search entry (RUNBOOK-v3 section 5.0 Actions, place search): a county, or a district only where the run has one. */
export type Place =
  | { kind: "county"; name: string; fips: string }
  | { kind: "district"; id: string; name: string; county_fips: string };

/** The shell: the state Figures plus the place list, the first unit a public page loads (ARCH-18 first view). */
export type ShellUnit = { run_hash: string; schema_version: string; methods_ref: string; state: StateFigure[]; places: Place[]; noteCitation?: string };
/** The Figures of one county (today, bill and difference sides; every Figure has this county_fips). */
export type CountyUnit = { run_hash: string; schema_version: string; methods_ref: string; county_fips: string; figures: CountyFigure[] };
/** One slider grid of one county, loaded lazily when a slider panel opens (ARCH-18). V28 may refine the cell shape. */
export type GridUnit = { run_hash: string; schema_version: string; methods_ref: string; county_fips: string; grid_index: number; figures: Figure[] };
/** The run.json fields D7 shows (run-manifest.schema.json names): run_hash, run_id, data.lock sha, seed and engine version, and
 *  (Session F7, Q2) the registered analyses the run computed ("id@semver", run manifest "analyses"; [] when none or absent). */
export type RunUnit = { run_hash: string; run_id: string; lock_sha: string | null; seed: number; engine_version: string; analyses: string[] };
/** The run's methods map (answers.json carries it once, A2-M2). */
export type MethodsUnit = Pick<AnswersFile, "run_hash" | "methods_ref" | "methods">;
/** A JSON object entry whose schema a later session owns (rules: V28, ledger: V30); pages read named string fields only. */
export type Entry = Readonly<Record<string, unknown>>;
export type RulesUnit = { run_hash: string; rules: Entry[] };
export type LedgerUnit = { run_hash: string; entries: Entry[] };
/** The four point requests (V27) and the unit each returns. */
export type PointRequest =
  | { unit: "levers" }
  | { unit: "lever_point"; lever: string; level: number }
  | { unit: "clauses" }
  | { unit: "clause_level"; rule_id: string; level: number };
export type PointUnit<R extends PointRequest> = R["unit"] extends "levers" ? LeversUnit : R["unit"] extends "lever_point" ? LeverPointUnit
  : R["unit"] extends "clauses" ? ClausesUnit : ClauseLevelUnit;
/** V27 (D-3.16 e): the run's beta sweep (the engine's beta_sweep.json) as the ranking chart reads it: the state medians at each beta. */
export type SweepUnit = { run_hash: string; sweep: BetaSweep };
export type { PlacesUnit } from "./places";
import type { PlacesUnit } from "./places";
export type { ClauseLevelUnit, ClausesUnit, LeverPointUnit, LeversUnit } from "./points";
import type { ClauseLevelUnit, ClausesUnit, LeverPointUnit, LeversUnit } from "./points";

/** Design-only shell presentations. Real adapters read the same shell for every presentation. */
export type ShellFrame = "d8" | "m13";

export interface DataSource {
  shell(run_hash: string, frame?: ShellFrame): Promise<Result<ShellUnit>>;
  county(run_hash: string, fips: string): Promise<Result<CountyUnit>>;
  grid(run_hash: string, fips: string, gridIndex: number): Promise<Result<GridUnit>>;
  run(run_hash: string): Promise<Result<RunUnit>>;
  rules(run_hash: string): Promise<Result<RulesUnit>>;
  ledger(run_hash: string): Promise<Result<LedgerUnit>>;
  methods(run_hash: string): Promise<Result<MethodsUnit>>;
  /** V30 (A2-10 UI): the place rollup unit, parsed by ./places (loaded on demand). */
  places(run_hash: string): Promise<Result<PlacesUnit>>;
  /** V27 (D-3.16 e): the beta sweep of a 2.x run, for the ranking across builder response; refused when the run has none. */
  sweep(run_hash: string): Promise<Result<SweepUnit>>;
  /** V27 (D-4.12): the run's exact pre-computed points: the lever index, one lever point, the clause index or one finished clause
   *  level; refused when the run publishes none. One method for the four, so the lazy first-route delegate stays one line. */
  points<R extends PointRequest>(run_hash: string, req: R): Promise<Result<PointUnit<R>>>;
  /** A frame value whose field figure.v1.json lacks (the F1 later-field file), in the Vite mode figma only; undefined elsewhere, and the
   *  component then hides that element. Typed apart from the Figure on purpose. */
  laterField(key: string, frame?: string): string | undefined;
  /** The bill's D-3.3 route alias (:bill) from this source's own bill index, or undefined when it names none: the home links take it
   *  from the active source, so a static or API source never links the fixture's alias (V28b, lead 2026-11-22). */
  bill?(): string | undefined;
}

// ---------------------------------------------------------------------------------------------------------------------------------
// The adapter seam: a UnitLoader returns raw, untrusted JSON for one unit. createSource does every check.

export type UnitRequest =
  | { unit: "shell"; frame?: ShellFrame }
  | { unit: "county"; fips: string }
  | { unit: "grid"; fips: string; grid_index: number }
  | { unit: "run" }
  | { unit: "rules" }
  | { unit: "ledger" }
  | { unit: "places" }
  | { unit: "sweep" }
  | PointRequest
  | { unit: "methods" };

/** found: the raw unit JSON; superseded_by names the newer run or is null. Not found: the run is not in this workspace. */
export type RawUnit =
  | { found: true; data: unknown; fixture: boolean; superseded_by: string | null; /** V27: the run publishes no such unit. */ absent?: boolean }
  | { found: false; latest_run_of_bill: string | null };

export interface UnitLoader {
  /** Never called with a run_hash that fails the ARCH-4 pattern (tested). */
  load(run_hash: string, req: UnitRequest): Promise<RawUnit>;
  laterField(key: string, frame?: string): string | undefined;
  /** The newest run of the bill when known without a load (used for a malformed run_hash, which must make no load). */
  latestKnown?(): string | null;
  /** The bill's D-3.3 route alias (:bill) from this source's bill index, or null/undefined when it names none (V28b; the static
   *  loader answers null until its index is read, V27). */
  bill?(): string | null | undefined;
}

/** ARCH-4: a run_hash is 64 lowercase hex (the same pattern as app/src/api/validate.ts HEX64). */
export const RUN_HASH = /^[0-9a-f]{64}$/;
export const isRunHash = (v: unknown): v is string => typeof v === "string" && RUN_HASH.test(v);

type Validate = typeof import("../api/validate");
let validator: Promise<Validate> | null = null;
/** The V09 validator, imported on first use so its 13 KB gz stay out of the first-route chunk (ARCH-18 budget). */
export function loadValidator(): Promise<Validate> {
  validator ??= import("../api/validate");
  return validator;
}

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const SEMVER = /^\d+\.\d+\.\d+$/;
const FIPS = /^\d{5}$/;
const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;

/** Thrown inside a check: the unit is refused; schema_version is echoed when the validator found one. */
class Refusal extends Error {
  constructor(readonly schema_version: string | null = null) {
    super("refused");
  }
}

/** The unit head: its run_hash, a major.minor.patch schema_version of the major the app knows (D-3.5, the validator's SCHEMA_MAJOR,
 *  never a copy) and a methods_ref. An unknown major is refused even when every Figure passes (Session V27, checker S2). */
function head(v: Validate, d: unknown, run_hash: string): Obj & { run_hash: string; schema_version: string; methods_ref: string } {
  if (!isObj(d) || d.run_hash !== run_hash) throw new Refusal();
  const sv = isStr(d.schema_version) && SEMVER.test(d.schema_version) ? d.schema_version : null;
  if (sv === null || Number(sv.split(".")[0]) !== v.SCHEMA_MAJOR || !isRunHash(d.methods_ref)) throw new Refusal(sv);
  return d as Obj & { run_hash: string; schema_version: string; methods_ref: string };
}

/** Every Figure through parseFigure, then the AnswersFile rules: same run_hash and methods_ref as the unit. */
function figures<F extends Figure>(v: Validate, list: unknown, unit: { run_hash: string; methods_ref: string }, keep: (f: Figure) => f is F): F[] {
  if (!Array.isArray(list)) throw new Refusal();
  return list.map((raw) => {
    const r = v.parseFigure(raw);
    if (!r.ok) throw new Refusal(r.schema_version);
    if (r.figure.run_hash !== unit.run_hash || r.figure.methods_ref !== unit.methods_ref || !keep(r.figure)) throw new Refusal(r.figure.schema_version);
    return r.figure;
  });
}

const isState = (f: Figure): f is StateFigure => f.level === "state";
const countyOf = (fips: string) => (f: Figure): f is CountyFigure => f.level === "county" && f.county_fips === fips;
const anyFigure = (_f: Figure): _f is Figure => true;

function place(p: unknown): Place {
  if (isObj(p) && p.kind === "county" && isStr(p.name) && typeof p.fips === "string" && FIPS.test(p.fips)) return { kind: "county", name: p.name, fips: p.fips };
  if (isObj(p) && p.kind === "district" && isStr(p.id) && isStr(p.name) && typeof p.county_fips === "string" && FIPS.test(p.county_fips)) return { kind: "district", id: p.id, name: p.name, county_fips: p.county_fips };
  throw new Refusal();
}

const entries = (v: unknown): Entry[] => {
  if (!Array.isArray(v) || !v.every(isObj)) throw new Refusal();
  return v as Entry[];
};

type Parse<T> = (v: Validate, data: unknown, run_hash: string) => T;

const parseShell: Parse<ShellUnit> = (v, d, run_hash) => {
  const h = head(v, d, run_hash);
  if (!Array.isArray(h.places)) throw new Refusal(h.schema_version);
  return { run_hash, schema_version: h.schema_version, methods_ref: h.methods_ref, state: figures(v, h.figures, h, isState), places: h.places.map(place),
    ...(isStr(h.noteCitation) ? { noteCitation: h.noteCitation } : {}) };
};

const parseCounty = (fips: string): Parse<CountyUnit> => (v, d, run_hash) => {
  const h = head(v, d, run_hash);
  if (h.county_fips !== fips) throw new Refusal(h.schema_version);
  return { run_hash, schema_version: h.schema_version, methods_ref: h.methods_ref, county_fips: fips, figures: figures(v, h.figures, h, countyOf(fips)) };
};

const parseGrid = (fips: string, grid_index: number): Parse<GridUnit> => (v, d, run_hash) => {
  const h = head(v, d, run_hash);
  if (h.county_fips !== fips || h.grid_index !== grid_index) throw new Refusal(h.schema_version);
  return { run_hash, schema_version: h.schema_version, methods_ref: h.methods_ref, county_fips: fips, grid_index, figures: figures(v, h.figures, h, anyFigure) };
};

/** A run manifest analyses entry (engine/b2p/manifests.py AnalysisRef). */
const ANALYSIS_REF = /^[a-z][a-z0-9_]*@\d+\.\d+\.\d+$/;

const parseRun: Parse<RunUnit> = (_v, d, run_hash) => {
  if (!isObj(d) || d.run_hash !== run_hash || !isStr(d.run_id) || !isStr(d.engine_version) || !Number.isInteger(d.seed)) throw new Refusal();
  if (d.lock_sha !== null && !isRunHash(d.lock_sha)) throw new Refusal();
  const analyses = d.analyses === undefined ? [] : d.analyses;
  if (!Array.isArray(analyses) || !analyses.every((a) => typeof a === "string" && ANALYSIS_REF.test(a))) throw new Refusal();
  return { run_hash, run_id: d.run_id, lock_sha: d.lock_sha, seed: d.seed as number, engine_version: d.engine_version, analyses: [...analyses] };
};

const parseMethods: Parse<MethodsUnit> = (_v, d, run_hash) => {
  if (!isObj(d) || d.run_hash !== run_hash || !isRunHash(d.methods_ref) || !isObj(d.methods)) throw new Refusal();
  const m = d.methods;
  if (!Object.values(m).every((x) => typeof x === "string")) throw new Refusal();
  return { run_hash, methods_ref: d.methods_ref, methods: m as Record<string, string> };
};

const parseRules: Parse<RulesUnit> = (_v, d, run_hash) => {
  if (!isObj(d) || d.run_hash !== run_hash) throw new Refusal();
  return { run_hash, rules: entries(d.rules) };
};

const parseLedger: Parse<LedgerUnit> = (_v, d, run_hash) => {
  if (!isObj(d) || d.run_hash !== run_hash) throw new Refusal();
  return { run_hash, entries: entries(d.entries) };
};

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The loader's { run_hash, rows } with the engine's BetaSweepRow list (b2p.manifests). Every row is checked; the state rows become the
 *  points, in rising beta, point 0 first; one label for the whole sweep (it is the rule text, and "planted" marks test data). A point
 *  given twice, a text or negative number, a second label or no beta 0 refuses the unit, never a guessed order. */
const parseSweep: Parse<SweepUnit> = (_v, d, run_hash) => {
  if (!isObj(d) || d.run_hash !== run_hash || !Array.isArray(d.rows) || d.rows.length === 0) throw new Refusal();
  const labels = new Set<string>();
  const byBeta = new Map<number, Record<string, number | null>>();
  for (const r of d.rows as unknown[]) {
    if (!isObj(r) || !isStr(r.scenario) || (r.level !== "state" && r.level !== "county") || !isNum(r.beta) || r.beta < 0 || !isStr(r.label)) throw new Refusal();
    if (r.median !== null && !isNum(r.median)) throw new Refusal();
    labels.add(r.label);
    if (r.level !== "state") continue;
    const medians = byBeta.get(r.beta) ?? {};
    if (Object.hasOwn(medians, r.scenario)) throw new Refusal();
    medians[r.scenario] = r.median as number | null;
    byBeta.set(r.beta, medians);
  }
  const betas = [...byBeta.keys()].sort((a, b) => a - b);
  if (labels.size !== 1 || betas[0] !== 0) throw new Refusal();
  const [rule] = labels;
  const points: BetaPoint[] = betas.map((beta) => ({ label: beta === 0 ? "beta 0 (no builder response)" : `beta ${Number(beta.toPrecision(3))}`, beta, medians: byBeta.get(beta) ?? {} }));
  return { run_hash, sweep: { rule, betaCap: betas[betas.length - 1], planted: rule.startsWith("planted"), points } };
};

/** The one pipeline: ARCH-4 check (no load on failure), one load, the unit checks and the V09 validator, then a Result. */
async function read<T>(loader: UnitLoader, run_hash: string, req: UnitRequest, parse: Parse<T>): Promise<Result<T>> {
  if (!isRunHash(run_hash)) return { status: "unknown_run", unknown_run: true, latest_run_of_bill: loader.latestKnown?.() ?? null };
  const raw = await loader.load(run_hash, req);
  if (!raw.found) return { status: "unknown_run", unknown_run: true, latest_run_of_bill: isRunHash(raw.latest_run_of_bill) ? raw.latest_run_of_bill : null };
  if (raw.absent) return { status: "refused", refused: true, schema_version: null, run_hash, absent: true };
  let figure: T;
  try {
    figure = parse(await loadValidator(), raw.data, run_hash);
  } catch (e) {
    if (!(e instanceof Refusal)) throw e;
    return { status: "refused", refused: true, schema_version: e.schema_version, run_hash };
  }
  if (raw.superseded_by !== null) {
    // A superseded_by that is no run_hash is refused rather than linked (the banner never prints arbitrary input).
    if (!isRunHash(raw.superseded_by)) return { status: "refused", refused: true, schema_version: null, run_hash };
    return { status: "superseded", superseded: true, by: raw.superseded_by, figure, fixture: raw.fixture };
  }
  return { status: "ok", ok: true, figure, fixture: raw.fixture };
}

const points = () => import("./points");
const refuse = (): never => {
  throw new Refusal();
};

/** A DataSource over any UnitLoader. FixtureSource uses it now; the V28 static and API adapters pass their own loader. */
export function createSource(loader: UnitLoader): DataSource {
  return {
    shell: (h, frame) => read(loader, h, frame ? { unit: "shell", frame } : { unit: "shell" }, parseShell),
    county: (h, fips) => read(loader, h, { unit: "county", fips }, parseCounty(fips)),
    grid: (h, fips, gridIndex) => read(loader, h, { unit: "grid", fips, grid_index: gridIndex }, parseGrid(fips, gridIndex)),
    run: (h) => read(loader, h, { unit: "run" }, parseRun),
    rules: (h) => read(loader, h, { unit: "rules" }, parseRules),
    ledger: (h) => read(loader, h, { unit: "ledger" }, parseLedger),
    methods: (h) => read(loader, h, { unit: "methods" }, parseMethods),
    places: (h) =>
      import("./places").then((m) =>
        read(loader, h, { unit: "places" }, (_v, d, run_hash) => {
          const u = m.parsePlaces(d, run_hash);
          if (!u) throw new Refusal();
          return u;
        }),
      ),
    sweep: (h) => read(loader, h, { unit: "sweep" }, parseSweep),
    points: <R extends PointRequest>(h: string, req: R) =>
      points().then((m) =>
        read(loader, h, req, (v, d, run) => {
          const r: PointRequest = req;
          const u = r.unit === "levers" ? m.parseLevers(d, run) : r.unit === "clauses" ? m.parseClauses(d, run)
            : r.unit === "lever_point" ? m.parseLeverPoint(v, d, run, r.lever, r.level) : m.parseClauseLevel(d, run, r.rule_id, r.level);
          return (u ?? refuse()) as PointUnit<R>;
        }),
      ),
    laterField: (key, frame) => loader.laterField(key, frame),
    bill: () => loader.bill?.() || undefined,
  };
}
