// The ARCH-20 mapspec: pure functions that decide what the county map shows. One break set per (data.lock sha, engine version, metric),
// the per-1,000 residential parcel rate, the signed outcome classes (sequential; diverging only when the set minimum is below zero; an
// about-zero class on every difference set), the pass gate, the status patterns and the stamp_scope label, sign and cap rules.
// Session V29 made it (WP1a, WP3a). It draws nothing; CountyMap and the gallery FloridaMap read it. No numbers are computed here
// beyond the rate and the class edges: every count comes from the engine's Figure.
import type { CountyFigure } from "../api/figure";
import { backtestState } from "../data/backtest";
import { VOCAB, vocabLabel } from "../api/vocab";
/** A word of the map from vocab group "map" (engine/b2p/vocab.yaml), the one place map wording is edited. */
const mw = (id: keyof typeof VOCAB.map): string => vocabLabel("map", id);
import type { MapClass } from "../pages/results/CountyMap";

export type Scope = "level" | "difference";
export type Tier = CountyFigure["coverage_tier"];
export type SeqClass = "seq-1" | "seq-2" | "seq-3" | "seq-4" | "seq-5" | "seq-6" | "seq-7";
export type OutcomeClass = MapClass | SeqClass;
export type Pattern = "proxy" | "not_passed" | "no_estimate";
export type Panel = "tier" | "outcome";

/** One county as the map reads it (from a CountyFigure plus the shell's excluded share). */
export interface MapRow {
  fips: string;
  name: string;
  tier: Tier;
  /** null = not yet backtested; only true lets the county take an outcome colour. */
  backtestPass: boolean | null;
  median: number | null;
  p10: number | null;
  p90: number | null;
  residentialParcels: number | null;
  excludedShare: number | null;
  /** D-3.18 z share (local zoning). When absent the Figure's proxy_zoning flag decides the PROXY hatch. */
  z?: number | null;
  proxyZoning?: boolean | null;
}

/** The key one break set is shared under; the run hash is never part of it (it differs per benchmark, ARCH-4). */
export interface BreakKey {
  lockSha: string;
  engineVersion: string;
  metric: string;
}

export interface BreakSet {
  id: string;
  scope: Scope;
  /** sequential: level Figures; one-sided: a difference set with no value below 0; diverging: a difference set whose minimum < 0. */
  kind: "sequential" | "one-sided" | "diverging";
  /** The per-1,000 rates the edges were cut from (every non-excluded county of every run under the key). */
  values: number[];
  seqEdges: number[];
  gainEdges: number[];
  lossEdges: number[];
  method: typeof BREAK_METHOD;
}

export const BREAK_METHOD = "quantile, per side of zero" as const;
/** Lead decision Q2 (2026-11-16, `estimate` design choice): 7 sequential classes for level maps, 3 per side for differences. */
export const SEQ_CLASSES = 7;
export const SIDE_CLASSES = 3;
/** D-3.18 cut for the PROXY hatch (FI-32: drawn on every county with z < 0.80). */
export const PROXY_Z_CUT = 0.8;
/** "% of today" is shown only when today's median is at least this (D-3.4/D-3.16 amendment). */
export const PCT_TODAY_MIN = 10;
const MAX_SHOWN = 999_999_999;

/** Median homes per 1,000 residential parcels; null when either side is missing or the denominator is not positive. */
export function per1000(median: number | null, parcels: number | null): number | null {
  if (median == null || parcels == null || !Number.isFinite(median) || !Number.isFinite(parcels) || parcels <= 0) return null;
  return (median / parcels) * 1000;
}

const sig2 = (x: number): number => (x === 0 ? 0 : Number(x.toPrecision(2)));

/** Class edges for k classes cut at the quantiles of `values` (edge i = the value at rank floor(i n / k), 2 significant figures).
 *  With k or fewer distinct values each distinct value is its own class. A value v is in class (number of edges <= v). */
export function quantileEdges(values: number[], k: number): number[] {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (sorted.length === 0) return [];
  const distinct = sorted.filter((v, i) => i === 0 || v !== sorted[i - 1]);
  if (distinct.length <= k) return distinct.slice(1);
  const out: number[] = [];
  for (let i = 1; i < k; i++) {
    const e = sig2(sorted[Math.floor((i * sorted.length) / k)]!);
    if (e > sorted[0]! && (out.length === 0 || e > out[out.length - 1]!)) out.push(e);
  }
  return out;
}

export function breakKeyId(key: BreakKey): string {
  return `${key.lockSha}:${key.engineVersion}:${key.metric}`;
}

const rateOf = (r: MapRow): number | null => (r.tier === "excluded" ? null : per1000(r.median, r.residentialParcels));

/** One break set per key, cut over every run under that key (baseline and every benchmark of one lock share it). */
export function buildBreakSets(runs: { key: BreakKey; scope: Scope; runHash: string; rows: MapRow[] }[]): Map<string, BreakSet> {
  const acc = new Map<string, { scope: Scope; values: number[] }>();
  for (const run of runs) {
    const id = breakKeyId(run.key);
    const a = acc.get(id) ?? { scope: run.scope, values: [] };
    if (a.scope !== run.scope) throw new Error(`break set ${id} mixes level and difference Figures`);
    for (const r of run.rows) {
      const v = rateOf(r);
      if (v != null) a.values.push(v);
    }
    acc.set(id, a);
  }
  const out = new Map<string, BreakSet>();
  for (const [id, { scope, values }] of acc) {
    const min = values.length ? Math.min(...values) : 0;
    const kind = scope === "level" ? "sequential" : min < 0 ? "diverging" : "one-sided";
    out.set(id, {
      id,
      scope,
      kind,
      values,
      seqEdges: kind === "sequential" ? quantileEdges(values, SEQ_CLASSES) : [],
      gainEdges: kind === "sequential" ? [] : quantileEdges(values.filter((v) => v > 0), SIDE_CLASSES),
      lossEdges: kind === "diverging" ? quantileEdges(values.filter((v) => v < 0).map((v) => -v), SIDE_CLASSES) : [],
      method: BREAK_METHOD,
    });
  }
  return out;
}

const classIndex = (v: number, edges: number[], k: number): number => Math.min(edges.filter((e) => e <= v).length, k - 1);

/** The tier map is always the first panel; the outcome panel exists only after the pooled gate passes (D-4.8). */
export function mapPanels(pooledGatePassed: boolean): Panel[] {
  return pooledGatePassed ? ["tier", "outcome"] : ["tier"];
}

const TIER_CLASS: Record<Tier, MapClass> = { tier_1: "tier-1", tier_2: "tier-2", tier_3: "tier-3", excluded: "excluded", not_computed: "none" };

export function tierClass(tier: Tier): MapClass {
  return TIER_CLASS[tier];
}

const crossesZero = (r: MapRow): boolean => r.p10 != null && r.p90 != null && r.p10 <= 0 && r.p90 >= 0;

/** The outcome class of one county. No ramp fill before the gate, on an excluded county, or on a county whose backtest did not pass. */
export function classifyOutcome(r: MapRow, set: BreakSet, pooledGatePassed: boolean): OutcomeClass {
  if (!pooledGatePassed) return "not-passed";
  if (r.tier === "excluded") return "excluded";
  if (r.backtestPass !== true) return "not-passed";
  const v = rateOf(r);
  if (v == null) return "none";
  if (set.kind === "sequential") return `seq-${classIndex(v, set.seqEdges, SEQ_CLASSES) + 1}` as SeqClass;
  if (crossesZero(r) || v === 0) return "zero";
  if (v > 0) return `gain-${classIndex(v, set.gainEdges, SIDE_CLASSES) + 1}` as MapClass;
  return `loss-${classIndex(-v, set.lossEdges, SIDE_CLASSES) + 1}` as MapClass;
}

/** Status patterns a county carries (each is a two-layer stroke and text in its name, ARCH-20 (b), (d)). */
export function statusPatterns(r: MapRow): Pattern[] {
  const out: Pattern[] = [];
  const proxy = r.z != null ? r.z < PROXY_Z_CUT : r.proxyZoning === true;
  if (proxy) out.push("proxy");
  // Three backtest states (backtestState): the pattern only for a backtest that ran and did not pass, on the tier and outcome maps alike.
  if (backtestState(r.backtestPass) === "not_passed") out.push("not_passed");
  if (rateOf(r) == null) out.push("no_estimate"); // excluded, no median, or no residential parcels: no rate to show
  return out;
}

/** FI-19 group label: level Figures name the homes, unsigned; only a difference names the bill. */
export function groupLabel(scope: Scope): string {
  return scope === "difference" ? "homes added by the bill" : "homes permitted";
}

const noValue = (): string => vocabLabel("empty_value", "no_value");
const sign = (n: number, scope: Scope): string => (scope === "difference" && n > 0 ? "+" : "");

/** A count of homes: level unsigned, difference signed; a measured count that rounds to 0 reads "about zero" (never a bare 0, never the missing-value label); capped as "over 999,999,999". */
export function fmtCount(n: number | null, scope: Scope): string {
  if (n == null || !Number.isFinite(n)) return noValue();
  const r = Math.round(n);
  if (r === 0) return mw("about_zero");
  if (r > MAX_SHOWN) return `${mw("over_cap")} ${MAX_SHOWN.toLocaleString("en-US")}`;
  if (r < -MAX_SHOWN) return `${mw("under_cap")} -${MAX_SHOWN.toLocaleString("en-US")}`;
  return `${sign(r, scope)}${r.toLocaleString("en-US")}`;
}

/** A per-1,000 rate with one decimal, the same sign rule; a non-zero rate that rounds to 0.0 reads "under 0.1". */
export function fmtRate(x: number | null, scope: Scope): string {
  if (x == null || !Number.isFinite(x)) return noValue();
  if (x === 0) return mw("about_zero");
  const r = Math.round(x * 10) / 10;
  if (r === 0) return `${x < 0 ? "-" : scope === "difference" ? "+" : ""}under 0.1`;
  return `${sign(r, scope)}${r.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`;
}

/** The legend title. The denominator is the engine's residential_parcels: the FDOR NAL User's Guide Residential codes (AR9, residential_use_codes). */
export function legendTitle(scope: Scope): string {
  return `${groupLabel(scope)} per 1,000 residential parcels; interval per county; classes: ${BREAK_METHOD}`;
}

/** "% of today" for the table and drill only (never the map): shown when today's median >= 10, else "today too small to compare". */
export function pctOfToday(diffMedian: number | null, todayMedian: number | null): string {
  if (todayMedian == null || !Number.isFinite(todayMedian) || todayMedian < PCT_TODAY_MIN) return mw("today_too_small");
  if (diffMedian == null || !Number.isFinite(diffMedian)) return noValue();
  return `${String(Number(((diffMedian / todayMedian) * 100).toFixed(1)))}%`;
}

const endpoint = (n: number, scope: Scope): string => (Math.round(n) === 0 ? "zero" : fmtCount(n, scope));

function classWords(c: OutcomeClass, r: MapRow): string {
  if (c === "zero") return mw("about_zero");
  if (c === "not-passed") return backtestState(r.backtestPass) === "not_passed" ? mw("not_passed") : mw("no_outcome_colour");
  if (c === "excluded") return vocabLabel("coverage_tier", "excluded");
  if (c === "none") return noValue();
  const m = /^(seq|gain|loss)-(\d)$/.exec(c);
  if (!m) return c;
  const of = m[1] === "seq" ? SEQ_CLASSES : SIDE_CLASSES;
  return `${m[1] === "seq" ? "" : `${m[1]} `}class ${m[2]} of ${of}`;
}

/** The words a pattern carries in the accessible name and the legend. */
export const patternWord = (p: Pattern): string => PATTERN_WORDS[p]();

const PATTERN_WORDS: Record<Pattern, () => string> = {
  proxy: () => vocabLabel("source_status", "proxy"),
  not_passed: () => mw("not_passed"),
  no_estimate: () => noValue(),
};

/** The county's accessible name (D-3.4, ARCH-20): county, tier, backtest status, value, class, interval, excluded share, patterns. */
export function countyName(r: MapRow, set: BreakSet, pooledGatePassed: boolean, scope: Scope): string {
  const tier = r.tier === "not_computed" ? vocabLabel("coverage_tier", "not_computed") : vocabLabel("coverage_tier", r.tier);
  const st = backtestState(r.backtestPass);
  const bt = st === "passed" ? vocabLabel("stamp", "backtest_passed") : st === "not_passed" ? vocabLabel("stamp", "backtest_not_passed") : mw("backtest_not_run");
  const parts = [r.name, tier, bt, `${groupLabel(scope)} ${fmtCount(r.median, scope)}`];
  // The tier map (gate shut) has no outcome class; the tier is already named. The outcome map names the class.
  if (pooledGatePassed) parts.push(classWords(classifyOutcome(r, set, true), r));
  if (r.p10 != null && r.p90 != null) parts.push(`interval, 8 in 10 futures: ${endpoint(r.p10, scope)} to ${endpoint(r.p90, scope)}`);
  if (r.excludedShare != null) parts.push(`${Math.round(r.excludedShare * 100)}% of parcels excluded`);
  const pats = statusPatterns(r);
  if (pats.length) parts.push(`patterns: ${pats.map((p) => PATTERN_WORDS[p]()).join(", ")}`);
  return parts.join("; ");
}

/** A MapRow from a CountyFigure (the gate fields are literals until V26; they widen here, so V26 changes nothing in V29). */
export function rowFromFigure(f: CountyFigure, name: string, excludedShare: number | null, z?: number | null): MapRow {
  return {
    fips: f.county_fips,
    name,
    tier: f.coverage_tier,
    backtestPass: f.backtest_pass as boolean | null,
    median: f.median,
    p10: f.p10,
    p90: f.p90,
    residentialParcels: f.residential_parcels ?? null,
    excludedShare,
    z: z ?? null,
    proxyZoning: f.proxy_zoning ?? null,
  };
}
