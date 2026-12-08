// The data of the Florida results pages: the run's shell, run and methods units plus every county Figure of the run, read only through
// the DataSource (app/src/data/source.ts via context.tsx), each through the V09 validator, as one PageState result. Session F3 made it
// (WP1). Also the pure helpers the pages and tests share: the table rows from the county Figures, the tier counts, the sort, and the
// "about" number style. No number here is invented: each comes from a validated Figure or is left out.
import { useMemo } from "react";
import { vocabLabel } from "../../api/vocab";
import type { CountyFigure, StateFigure } from "../../api/figure";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { combine, useUnit, type PageResult } from "../../data/PageState";
import { isBenchmark } from "../../data/benchmarks";
import type { CountyUnit, DataSource, MethodsUnit, Result, RunUnit, ShellUnit } from "../../data/source";
import { buildBreakSets, classifyOutcome, countyName, fmtCount, pctOfToday, statusPatterns, tierClass, type BreakKey, type BreakSet, type MapRow, type OutcomeClass, type Pattern, type Scope } from "../../map/mapspec";
import { PATTERN_ORDER } from "../../map/patternGeom";

export { isPartial, partialPrefix } from "../../data/partial";

export type ResultsUnits = readonly [ShellUnit, RunUnit, MethodsUnit, CountyFigure[]];

/** "about" numbers: two significant figures from 100 up, grouped (the frames' 9,400 / 3,100 / 17,000 style). */
export function about(n: number): string {
  const a = Math.abs(n);
  if (a < 100) return Math.round(n).toLocaleString("en-US");
  const p = 10 ** (Math.floor(Math.log10(a)) - 1);
  return (Math.round(n / p) * p).toLocaleString("en-US");
}

/** The run's headline Figure: the first state Figure that is not a benchmark scenario, on the difference side. */
// V30 (A2-M2): the headline uses the run's default methods only (methods_ref equals the run's map), and it is a difference Figure, never
// the baseline level Figure WP1 puts first.
export const headlineOf = (shell: ShellUnit): StateFigure | undefined =>
  shell.state.find((f) => !isBenchmark(f) && f.side === null && f.methods_ref === shell.methods_ref);

/** Today's level Figure of the headline scenario, when the run carries one (the "Today's rules, for comparison" box). */
export const todayOf = (shell: ShellUnit): StateFigure | undefined => shell.state.find((f) => f.side === "today");

/** Every county's difference Figure, plus its today level Figure when the run carries one (for "% of today", V29 WP3b): one county
 *  unit per county place in the shell, all through the validator. */
async function loadCounties(src: DataSource, run_hash: string, shell: Result<ShellUnit>): Promise<Result<CountyFigure[]>> {
  if (shell.status !== "ok" && shell.status !== "superseded") return shell as Result<CountyFigure[]>;
  const fips = shell.figure.places.flatMap((p) => (p.kind === "county" ? [p.fips] : []));
  const units = await Promise.all(fips.map((f) => src.county(run_hash, f)));
  const bad = units.find((u) => u.status === "refused" || u.status === "unknown_run");
  if (bad) return bad as Result<CountyFigure[]>;
  const ok = units as Array<Extract<Result<CountyUnit>, { figure: unknown }>>;
  const figures = ok.flatMap((u) => [...u.figure.figures.filter((f) => f.side === null).slice(0, 1), ...u.figure.figures.filter((f) => f.side === "today").slice(0, 1)]);
  return { status: "ok", ok: true, figure: figures, fixture: ok.some((u) => u.fixture) || shell.fixture };
}

/** The shell, run, methods and county units of the route's run (?run_hash=), as one PageState result. */
export function useResults(): { result: PageResult<ResultsUnits>; run_hash: string } {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const shell = useUnit(() => src.shell(run_hash), [src, run_hash]);
  const run = useUnit(() => src.run(run_hash), [src, run_hash]);
  const methods = useUnit(() => src.methods(run_hash), [src, run_hash]);
  const counties = useUnit(() => src.shell(run_hash).then((s) => loadCounties(src, run_hash, s)), [src, run_hash]);
  const result = useMemo(() => combine<ResultsUnits>(shell, run, methods, counties), [shell, run, methods, counties]);
  return { result, run_hash };
}

export type Row = {
  fips: string;
  name: string;
  tier: CountyFigure["coverage_tier"];
  backtest: boolean | null;
  median: number | null;
  p10: number | null;
  p90: number | null;
  noValue: string | null;
  /** residential_parcels of the Figure, the per-1,000 map denominator (V29 AR9); null when the Figure has none. */
  residential: number | null;
  /** proxy_zoning of the Figure (the ARCH-20 PROXY pattern reads it when no z is given). */
  proxy: boolean | null;
  /** The median of the county's today level Figure, for "% of today" (table and drill only); null when the run has none. */
  today?: number | null;
  /** stamp_scope of the Figure (FI-19 label and sign). */
  scope?: Scope;
};

/** One table row per county Figure, named from the shell's place list (no Figure, no row). */
export function rowsOf(shell: ShellUnit, figures: CountyFigure[], todays: CountyFigure[] = figures.filter((f) => f.side === "today")): Row[] {
  const name = new Map(shell.places.flatMap((p) => (p.kind === "county" ? [[p.fips, p.name] as const] : [])));
  const today = new Map(todays.map((f) => [f.county_fips, f.median] as const));
  return figures.filter((f) => f.side !== "today").map((f) => ({
    fips: f.county_fips,
    name: name.get(f.county_fips) ?? f.county_fips,
    tier: f.coverage_tier,
    backtest: f.backtest_pass ?? null,
    median: f.median,
    p10: f.p10,
    p90: f.p90,
    noValue: f.median === null ? (f.no_value_reason ?? null) : null,
    residential: f.residential_parcels ?? null,
    proxy: f.proxy_zoning ?? null,
    today: today.get(f.county_fips) ?? null,
    scope: f.stamp_scope,
  }));
}

/** What the map needs beyond the rows (ARCH-20, V29 WP1b): the pooled gate, the break-set key and the stamp_scope of the Figures. */
export type MapGate = { pooled: boolean; key: BreakKey; scope: Scope };

/** The gate of a run: the headline state Figure's pooled_gate_passed and stamp_scope; the key is (data.lock sha, engine version,
 *  metric), never the run hash, so the baseline and every benchmark of one lock share breaks. No run or no headline: gate shut. */
export function gateOf(shell: ShellUnit | null, run: RunUnit | null): MapGate {
  const head = shell ? headlineOf(shell) : undefined;
  const pooled = head?.level === "state" ? (head.pooled_gate_passed as boolean) === true : false;
  const scope: Scope = head?.stamp_scope ?? "difference";
  return { pooled: pooled && run !== null, key: { lockSha: run?.lock_sha ?? "none", engineVersion: run?.engine_version ?? "none", metric: `homes_${scope}` }, scope };
}

const mapRow = (r: Row): MapRow => ({ fips: r.fips, name: r.name, tier: r.tier, backtestPass: r.backtest, median: r.median, p10: r.p10, p90: r.p90, residentialParcels: r.residential, excludedShare: null, z: null, proxyZoning: r.proxy });

/** The one break set of the run's map (ARCH-20): shared by the classes, the names and the legend. */
export function breakSetOf(rows: Row[], gate: MapGate): BreakSet {
  return [...buildBreakSets([{ key: gate.key, scope: gate.scope, runHash: "", rows: rows.map(mapRow) }]).values()][0]!;
}

const SEQ_ORDER = ["seq-1", "seq-2", "seq-3", "seq-4", "seq-5", "seq-6", "seq-7"] as const;
const SIGNED_ORDER = ["loss-3", "loss-2", "loss-1", "zero", "gain-1", "gain-2", "gain-3"] as const;
const num = (x: number): string => (x === 0 ? "0" : x.toLocaleString("en-US", { maximumFractionDigits: 2 }));

/** The outcome legend rows (real data, gate open): one per class the map draws, in ramp order, with its per-1,000 range from the
 *  break set (class k holds edges[k-2] up to edges[k-1]; the last one has no upper end); about zero reads its vocab label. */
export function legendClasses(rows: Row[], gate: MapGate): { cls: OutcomeClass; range: string }[] {
  if (!gate.pooled) return [];
  const set = breakSetOf(rows, gate);
  const drawn = new Set(rows.map((r) => classifyOutcome(mapRow(r), set, true)));
  const to = vocabLabel("map", "range_to");
  const span = (edges: number[], k: number, neg: boolean): string => {
    const lo = k === 1 ? 0 : (edges[k - 2] ?? 0);
    const hi = edges[k - 1];
    if (neg) return hi === undefined ? `-${num(lo)} ${vocabLabel("map", "range_and_under")}` : `-${num(hi)} ${to} ${lo === 0 ? "0" : `-${num(lo)}`}`;
    return hi === undefined ? `${num(lo)} ${vocabLabel("map", "range_and_over")}` : `${num(lo)} ${to} ${num(hi)}`;
  };
  const order: readonly OutcomeClass[] = set.kind === "sequential" ? SEQ_ORDER : SIGNED_ORDER;
  return order.filter((c) => drawn.has(c)).map((cls) => {
    if (cls === "zero") return { cls, range: vocabLabel("map", "about_zero") };
    const [side, k] = cls.split("-") as [string, string];
    const edges = side === "seq" ? set.seqEdges : side === "gain" ? set.gainEdges : set.lossEdges;
    return { cls, range: span(edges, Number(k), side === "loss") };
  });
}

/** The real-data map class of each county (desk and phone, ARCH-20): the tier map until the pooled gate passes (its coverage tier;
 *  not computed or no Figure is "none"), then the outcome class from the shared break set, ramp colour only where backtest_pass is true. */
export function mapClassOf(rows: Row[], gate: MapGate): (fips: string) => OutcomeClass {
  const mr = rows.map(mapRow);
  const by = new Map(mr.map((r) => [r.fips, r] as const));
  if (!gate.pooled) return (fips) => { const r = by.get(fips); return r ? tierClass(r.tier) : "none"; };
  const set = breakSetOf(rows, gate);
  return (fips) => { const r = by.get(fips); return r ? classifyOutcome(r, set, true) : "none"; };
}

/** The ARCH-20 status patterns of each county (V29 WP2b): mapspec statusPatterns, the same rule the accessible name uses, so the
 *  overlay, the legend and the name never disagree. Not passed only for backtest_pass false (backtestState), on either map. */
export function patternsOf(rows: Row[], _gate: MapGate): (fips: string) => Pattern[] {
  const by = new Map(rows.map((r) => [r.fips, mapRow(r)] as const));
  return (fips) => {
    const r = by.get(fips);
    return r ? statusPatterns(r) : [];
  };
}

/** The patterns that appear on the map at least once, in legend order. */
export function presentPatterns(rows: Row[], of: (fips: string) => Pattern[]): Pattern[] {
  const seen = new Set(rows.flatMap((r) => of(r.fips)));
  return PATTERN_ORDER.filter((p) => seen.has(p));
}

/** Each county's accessible name on the keyboard map (ARCH-20, mapspec countyName): county, tier, backtest status, value, class,
 *  interval, excluded share and patterns. A county with no Figure is named by its fips only (it is not an option). */
export function nameOf(rows: Row[], gate: MapGate): (fips: string) => string {
  const mr = rows.map(mapRow);
  const by = new Map(mr.map((r) => [r.fips, r] as const));
  const set = breakSetOf(rows, gate);
  return (fips) => {
    const r = by.get(fips);
    return r ? countyName(r, set, gate.pooled, gate.scope) : fips;
  };
}

/** A table count in the frames' "about" style with the FI-19 rules: signed on a difference, never a bare 0 ("about zero"), capped. */
export function aboutCount(n: number, scope: Scope): string {
  const f = fmtCount(n, scope);
  if (!/^[+-]?\d/.test(f)) return f; // vocab map about_zero or the cap
  return `${vocabLabel("map", "about")} ${n > 0 && scope === "difference" ? "+" : ""}${about(n)}`;
}

/** "% of today" for a row (table and drill only): null without a today Figure. */
export function shareOf(r: Row): string | null {
  return r.today == null ? null : pctOfToday(r.median, r.today);
}

/** Coverage tier counts for the map header sentence. */
export function tierCounts(rows: Row[]): { t1: number; t2: number; t3: number; ex: number } {
  const n = (t: Row["tier"]) => rows.filter((r) => r.tier === t).length;
  return { t1: n("tier_1"), t2: n("tier_2"), t3: n("tier_3"), ex: n("excluded") };
}

export type SortKey = "county" | "tier" | "backtest" | "change";
export type Sort = { key: SortKey; dir: "ascending" | "descending" };

const TIER_ORDER: Record<Row["tier"], number> = { tier_1: 1, tier_2: 2, tier_3: 3, excluded: 4, not_computed: 5 };

/** Client-side sort of the table rows by one column; rows with no value sort last either way; ties keep county order. */
export function sortRows(rows: Row[], s: Sort): Row[] {
  const sign = s.dir === "ascending" ? 1 : -1;
  const val = (r: Row): string | number | null => {
    switch (s.key) {
      case "county":
        return r.name.toLocaleLowerCase("en-US");
      case "tier":
        return TIER_ORDER[r.tier];
      case "backtest":
        return r.backtest === null ? null : r.backtest ? 1 : 0;
      case "change":
        return r.median;
    }
  };
  return rows
    .map((r, i) => ({ r, i, v: val(r) }))
    .sort((a, b) => {
      if (a.v === null && b.v === null) return a.i - b.i;
      if (a.v === null) return 1;
      if (b.v === null) return -1;
      const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string, "en-US") : a.v - (b.v as number);
      return c === 0 ? a.i - b.i : sign * c;
    })
    .map((x) => x.r);
}
