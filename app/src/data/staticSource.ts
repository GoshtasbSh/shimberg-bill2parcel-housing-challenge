// The static adapter (D-4.12 judged site, ARCH-18): a UnitLoader over the files `make publish` writes (engine/b2p/publish.py), served
// next to the static build under data/: bills.json, publish.json and runs/<run_id>/run.json, places_unit.json, beta_sweep.json, rules.json, ledger.json. Session V27 made it.
// publish.json is the root: it lists each published run and the sha256 of every file in its folder; a file is fetched only when listed,
// and its bytes are checked against that sha before they are parsed. createSource (source.ts) then does the run_hash, schema and
// V09 validator checks. Nothing here is a fixture: every result has fixture false. The chunk loads on the first unit call (context.tsx).
// Session V23 (deploy): a site with a run that publish.json does not state as real data (data_kind) shows a synthetic-data label.
import { pyFloat, SLUG } from "./points";
import { createSource, isRunHash, type DataSource, type RawUnit, type UnitLoader, type UnitRequest } from "./source";

/** Returns the bytes at a path under the site's data folder, or null when there is no such file. */
export type Fetcher = (path: string) => Promise<Uint8Array<ArrayBuffer> | null>;

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const SHA = /^[0-9a-f]{64}$/;
const RUN_FILE = "run.json";
const PLACES_FILE = "places_unit.json";
const SWEEP_FILE = "beta_sweep.json";
/** Units published as whole files of their own (V27 item c: engine/b2p/publish.py _rules_files), parsed by createSource as they are. */
const OWN_FILE: Partial<Record<UnitRequest["unit"], string>> = { places: PLACES_FILE, rules: "rules.json", ledger: "ledger.json", levers: "levers.json", clauses: "clauses.json" };

/** The file of one lever point or clause level (V27 after WP1c): levers/<lever>/<repr(level)>.json, clauses/<rule>/<repr(level)>.json;
 *  null (nothing fetched) for an id that is no slug or a level with no exact engine name. */
function pointFile(req: UnitRequest): string | null | undefined {
  if (req.unit !== "lever_point" && req.unit !== "clause_level") return undefined;
  const id = req.unit === "lever_point" ? req.lever : req.rule_id;
  const name = pyFloat(req.level);
  return SLUG.test(id) && name !== null ? `${req.unit === "lever_point" ? "levers" : "clauses"}/${id}/${name}.json` : null;
}

/** One published run as publish.json lists it: its file shas by name. */
type Index = { runs: Map<string, Record<string, string>>; latest: string | null; bill: string | null; synthetic: boolean; titles: Map<string, string> };
/** A bill alias as a route may hold it (publish.py _slug_id and project ids). */
const ALIAS = /^[a-z0-9][a-z0-9-]*$/;

/** The site's data folder next to the static build (Vite base + "data/"). */
export function siteFetcher(base: string = `${import.meta.env.BASE_URL}data/`): Fetcher {
  return async (path) => {
    const r = await fetch(base + path);
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`static data ${path}: HTTP ${r.status}`);
    return new Uint8Array(await r.arrayBuffer());
  };
}

const json = (b: Uint8Array): unknown => JSON.parse(new TextDecoder().decode(b));

async function hex(b: Uint8Array<ArrayBuffer>): Promise<string> {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", b));
  return Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("");
}

/** Read publish.json and bills.json. A missing or malformed index is an empty site; a run_id that is no run_hash is never used. */
async function readIndex(fetchBytes: Fetcher): Promise<Index> {
  const runs = new Map<string, Record<string, string>>();
  let latest: string | null = null;
  let bill: string | null = null;
  let synthetic = false;
  const titles = new Map<string, string>();
  const raw = await fetchBytes("publish.json");
  let site: unknown = null;
  try {
    site = raw ? json(raw) : null;
  } catch {
    site = null;
  }
  if (isObj(site) && Array.isArray(site.runs)) {
    for (const r of site.runs) {
      if (!isObj(r) || !isRunHash(r.run_id) || !isObj(r.files)) continue;
      const files: Record<string, string> = {};
      for (const [name, s] of Object.entries(r.files)) if (typeof s === "string") files[name] = s;
      runs.set(r.run_id, files);
      if (r.data_kind !== "real") synthetic = true; // V23: only a run stated as real data goes unlabelled
    }
  }
  const billsRaw = runs.size ? await fetchBytes("bills.json") : null;
  try {
    const bills = billsRaw ? json(billsRaw) : null;
    const first = isObj(bills) && Array.isArray(bills.bills) ? bills.bills.find((b) => isObj(b) && isRunHash(b.run_id) && runs.has(b.run_id)) : undefined;
    latest = isObj(first) && isRunHash(first.run_id) ? first.run_id : null;
    bill = latest !== null && isObj(first) && typeof first.project_id === "string" && ALIAS.test(first.project_id) ? first.project_id : null;
    // V23 (lead decision 3): each bill's title by its alias, for the breadcrumb and citations (text only, at most 200 characters).
    if (isObj(bills) && Array.isArray(bills.bills))
      for (const b of bills.bills)
        if (isObj(b) && typeof b.project_id === "string" && ALIAS.test(b.project_id) && typeof b.title === "string" && b.title.length > 0 && b.title.length <= 200) titles.set(b.project_id, b.title);
  } catch {
    latest = null;
  }
  return { runs, latest, bill, synthetic, titles };
}

/** A listed run file's parsed JSON, or null when it is not listed, absent, not matching its sha, or not JSON (the unit is refused). */
async function readFile(fetchBytes: Fetcher, run: string, files: Record<string, string>, name: string): Promise<unknown> {
  const want = files[name];
  if (want === undefined || !SHA.test(want)) return null;
  const b = await fetchBytes(`runs/${run}/${name}`);
  if (!b || (await hex(b)) !== want) return null;
  try {
    return json(b);
  } catch {
    return null;
  }
}

/** Slice one unit out of run.json; null for a unit published as its own file or not yet published (grids), which createSource refuses. */
function unit(r: unknown, req: UnitRequest): unknown {
  if (!isObj(r)) return null;
  const figures = Array.isArray(r.figures) ? (r.figures as unknown[]).filter(isObj) : [];
  const head = { run_hash: r.run_hash, schema_version: r.schema_version, methods_ref: r.methods_ref };
  switch (req.unit) {
    case "shell":
      return { ...head, figures: figures.filter((f) => f.level === "state"), places: r.places };
    case "county":
      return { ...head, county_fips: req.fips, figures: figures.filter((f) => f.level === "county" && f.county_fips === req.fips) };
    case "run":
      return r.run;
    case "methods": {
      const maps = isObj(r.methods) ? r.methods : {};
      return { run_hash: r.run_hash, methods_ref: r.methods_ref, methods: typeof r.methods_ref === "string" ? maps[r.methods_ref] : undefined };
    }
    case "grid":
    case "rules":
    case "ledger":
    default:
      return null;
  }
}

export type StaticLoader = UnitLoader & {
  /** Reads the index; resolves to the first published bill's run, or null. */
  ready(): Promise<string | null>;
  /** That bill's route alias (its project_id) once the index is read, else null. */
  bill(): string | null;
  /** True when publish.json lists a run not stated as real data (V23); run.json is checked per page through onSynthetic. */
  synthetic(): Promise<boolean>;
  /** Each published bill's title by its alias once the index is read (V23), else empty. */
  titles(): ReadonlyMap<string, string>;
};

/** run.json states real data only as run.data_kind "real"; anything else, or a refused file, counts as not real (V23). */
const notReal = (r: unknown): boolean => !(isObj(r) && isObj(r.run) && r.run.data_kind === "real");

/** onSynthetic runs each time a page reads a run.json that is not stated real, so that run's page is labelled too (V23). */
export function staticLoader(fetchBytes: Fetcher = siteFetcher(), onSynthetic?: () => void): StaticLoader {
  let index: Promise<Index> | null = null;
  let known: string | null = null;
  let alias: string | null = null;
  let named: ReadonlyMap<string, string> = new Map();
  const runs = new Map<string, Promise<unknown>>();
  const runFile = (run_hash: string, files: Record<string, string>): Promise<unknown> => {
    let r = runs.get(run_hash);
    if (!r) {
      r = readFile(fetchBytes, run_hash, files, RUN_FILE);
      runs.set(run_hash, r);
    }
    return r;
  };
  const getIndex = (): Promise<Index> =>
    (index ??= readIndex(fetchBytes)
      .then((i) => {
        known = i.latest;
        alias = i.bill;
        named = i.titles;
        return i;
      })
      .catch((e: unknown) => {
        index = null; // a failed fetch is not cached: the next call tries again
        throw e;
      }));
  return {
    async load(run_hash: string, req: UnitRequest): Promise<RawUnit> {
      const i = await getIndex();
      const files = i.runs.get(run_hash);
      if (!files) return { found: false, latest_run_of_bill: i.latest };
      let data: unknown;
      const own = OWN_FILE[req.unit] ?? pointFile(req);
      const listed = req.unit === "sweep" ? SWEEP_FILE : own;
      // An unlisted file: the run publishes no such unit ("not computed"); a listed one that fails its sha or parse is refused. A point
      // id or level with no exact file name (own null) fetches nothing and is refused.
      if (listed && !Object.hasOwn(files, listed)) return { found: true, data: null, fixture: false, superseded_by: null, absent: true };
      if (own === null) data = null;
      else if (own) data = await readFile(fetchBytes, run_hash, files, own);
      else if (req.unit === "sweep") {
        // beta_sweep.json is the engine's bare row list; its sha in publish.json ties it to this run, so the run_hash is the route's.
        const rows = await readFile(fetchBytes, run_hash, files, SWEEP_FILE);
        data = rows === null ? null : { run_hash, rows };
      } else {
        const r = await runFile(run_hash, files);
        if (onSynthetic && notReal(r)) onSynthetic();
        data = unit(r, req);
      }
      return { found: true, data, fixture: false, superseded_by: null };
    },
    laterField: () => undefined,
    latestKnown: () => known,
    ready: () => getIndex().then((i) => i.latest),
    bill: () => alias,
    titles: () => named,
    // publish.json only: no run file is fetched at boot (a real site's unknown-run page fetches nothing under runs/); a run.json
    // that is not stated real labels its page through onSynthetic when the page loads it.
    synthetic: () => getIndex().then((i) => i.synthetic),
  };
}

/** The judged site's DataSource over the published files. */
export function staticSource(fetchBytes: Fetcher = siteFetcher()): DataSource {
  return createSource(staticLoader(fetchBytes));
}

// The one site loader and source of the static build: main.tsx reads the index through boot() before the first render (the latest
// published run becomes the default run), and context.tsx serves pages from siteSource(), so the index is fetched once.
let site: StaticLoader | null = null;
let siteDs: DataSource | null = null;
const theSite = (): StaticLoader => (site ??= staticLoader(siteFetcher(), () => showDataKind(document, true)));
export function siteSource(): DataSource {
  return (siteDs ??= createSource(theSite()));
}
/** Read the index and record the default run; never throws (a site with no index renders the unknown-run page). */
export async function boot(setLatest: (run_hash: string | null, bill_alias: string | null, titles?: ReadonlyMap<string, string>) => void): Promise<void> {
  try {
    const run = await theSite().ready();
    setLatest(run, theSite().bill() ?? null, theSite().titles());
    showDataKind(document, await theSite().synthetic());
  } catch {
    setLatest(null, null);
  }
}

const KIND_TEXT = "Synthetic data, not real. This site shows a synthetic sample run: no number on it describes a real place or a real bill's effect.";
/** Put one synthetic-data label first in the body, outside the React root so no page render removes it (V23); nothing for real data. */
export function showDataKind(doc: Document, synthetic: boolean): void {
  if (!synthetic || doc.querySelector("[data-b2p-data-kind]")) return;
  const el = doc.createElement("p");
  el.setAttribute("data-b2p-data-kind", "synthetic");
  el.setAttribute("role", "note");
  el.textContent = KIND_TEXT;
  el.style.cssText = "margin:0;padding:8px 16px;background:var(--status-warn-bg);color:var(--status-warn-text);font-weight:600;text-align:center";
  doc.body.prepend(el);
}
