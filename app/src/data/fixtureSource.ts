// FixtureSource: the DataSource over committed synthetic runs (app/src/fixtures/synthetic/public/run.<run_hash>.json), one file per run,
// each loaded lazily on first use and then sliced into the units the interface returns; every result has fixture: true (FIXTURE banner).
// Session F2 made it (WP3). In the Vite mode figma it also serves figma-run.<hash>.json under the F1 harness run_hash
// (sha256 of "bill2parcel design fixture (not a run)", app/e2e/figma/lib/pack.ts) and reads later fields through the F1 laterField().
import { latest_run_of_bill } from "../fixtures/synthetic/public/bill.json";
import { fixtureBill } from "./defaultRun";
import { vocabLabel } from "../api/vocab";
import { laterField, laterNodes } from "../fixtures/laterField";
import { createSource, type DataSource, type RawUnit, type UnitLoader, type UnitRequest } from "./source";

type Raw = Record<string, unknown>;
/** One synthetic run file: the run's answers.json plus the per-unit parts the V28 static build will split into files. */
type RunFile = {
  run_hash: string;
  superseded_by: string | null;
  run: Raw;
  places: unknown[];
  answers: { schema_version: string; run_hash: string; methods_ref: string; methods: Raw; figures: Raw[] };
  grids: Record<string, Array<{ figures: unknown[] }>>;
  rules: unknown[];
  ledger: unknown[];
  /** V30 (A2-10 UI): the b2p.places.place_unit output, when the synthetic run has one. */
  place_rollup?: unknown;
  /** V27 (D-3.16 e): the engine's beta_sweep.json rows, when the synthetic run has a sweep. */
  beta_sweep?: unknown[];
};

const PREFIX = "../fixtures/synthetic/public/";
// No eager import: each run is its own chunk, so no build ships fixture Figures in the first-route bundle. The figma-only run exists
// in the glob only in the Vite mode figma (the other branch folds away in every other build).
const files: Record<string, () => Promise<RunFile>> =
  import.meta.env.MODE === "figma"
    ? import.meta.glob<RunFile>("../fixtures/synthetic/public/*run.*.json", { import: "default" })
    : import.meta.glob<RunFile>("../fixtures/synthetic/public/run.*.json", { import: "default" });

const LATEST: string | null = typeof latest_run_of_bill === "string" ? latest_run_of_bill : null;

function fileFor(run_hash: string): (() => Promise<RunFile>) | undefined {
  return files[`${PREFIX}run.${run_hash}.json`] ?? files[`${PREFIX}figma-run.${run_hash}.json`];
}

function unit(f: RunFile, req: UnitRequest): unknown {
  const a = f.answers;
  const headOf = { run_hash: a.run_hash, schema_version: a.schema_version, methods_ref: a.methods_ref };
  switch (req.unit) {
    case "shell": {
      const state = a.figures.filter((x) => x.level === "state");
      if (import.meta.env.MODE !== "figma" || !req.frame) return { ...headOf, figures: state, places: f.places };
      const caveats = laterNodes(req.frame).filter((node) => node.field === "note_caveat").map((node) => node.value);
      const cannotSay = caveats.length ? caveats : [vocabLabel("source_status", "not_computed")];
      const figures = state.map((figure) => ({ ...figure, cannot_say: cannotSay }));
      const noteCitation = laterField("note_citation", req.frame);
      return { ...headOf, figures, places: f.places, noteCitation };
    }
    case "county":
      return { ...headOf, county_fips: req.fips, figures: a.figures.filter((x) => x.level === "county" && x.county_fips === req.fips) };
    case "grid":
      return { ...headOf, county_fips: req.fips, grid_index: req.grid_index, figures: f.grids[req.fips]?.[req.grid_index]?.figures ?? [] };
    case "run":
      return f.run;
    case "methods":
      return { run_hash: a.run_hash, methods_ref: a.methods_ref, methods: a.methods };
    case "rules":
      return { run_hash: f.run_hash, rules: f.rules };
    case "ledger":
      return { run_hash: f.run_hash, entries: f.ledger };
    case "places":
      return f.place_rollup;
    case "sweep":
      return f.beta_sweep ? { run_hash: f.run_hash, rows: f.beta_sweep } : null;
    default:
      return null; // V27: the synthetic runs publish no lever points or clause levels
  }
}

export type FixtureSourceOptions = { /** Called once per file load (tests prove a bad run_hash loads nothing). */ onLoad?: (run_hash: string) => void };

export function fixtureLoader(opts: FixtureSourceOptions = {}): UnitLoader {
  const cache = new Map<string, Promise<RunFile>>();
  return {
    async load(run_hash: string, req: UnitRequest): Promise<RawUnit> {
      const get = fileFor(run_hash);
      if (!get) return { found: false, latest_run_of_bill: LATEST };
      let p = cache.get(run_hash);
      if (!p) {
        opts.onLoad?.(run_hash);
        p = get();
        cache.set(run_hash, p);
      }
      const f = await p;
      const data = unit(f, req);
      // V27: a synthetic run without a sweep, and every synthetic run for the point units, publishes none: absent, "not computed".
      const none = data === null && (req.unit === "sweep" || req.unit === "levers" || req.unit === "lever_point" || req.unit === "clauses" || req.unit === "clause_level");
      return { found: true, data, fixture: true, superseded_by: f.superseded_by, ...(none ? { absent: true } : {}) };
    },
    laterField: (key, frame) => laterField(key, frame),
    latestKnown: () => LATEST,
    bill: fixtureBill,
  };
}

/** The fixture DataSource (synthetic runs in every mode, plus the design run in the Vite mode figma). */
export function FixtureSource(opts: FixtureSourceOptions = {}): DataSource {
  return createSource(fixtureLoader(opts));
}

/** The synthetic run hashes, for tests and the route harness (never real runs). */
export const SYNTHETIC_RUNS = {
  ok: "cafe".repeat(16),
  superseded: "dead".repeat(16),
  refusedSchema: "beef".repeat(16),
  refusedInvalid: "0bad".repeat(16),
  unknown: "1".repeat(64),
} as const;
