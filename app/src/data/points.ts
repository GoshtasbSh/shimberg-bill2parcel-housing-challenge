// The exact pre-computed point units of the judged static site (D-4.12, D-3.1; V25 WP3 part 6 file contract as V27 WP1c publishes it):
// the lever index (levers.json), one baked lever point (levers/<lever>/<level>.json, schema LEVER_POINT_SCHEMA, its answers through the
// V09 validator), the clause index (clauses.json) and one finished clause level (clauses/<rule>/<level>.json, b2p.amended_figure/1).
// Session V27 made it; createSource loads it on the first point call, so no first route carries it. Nothing here computes a number.
import { LEVER_POINT_SCHEMA } from "../api/leverPoint";
import type { AnswersFile } from "../api/figure";
import type { Entry } from "./source";

type Validate = typeof import("../api/validate");
type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;

/** A lever or clause rule id as a file name may hold it (never a path). */
export const SLUG = /^[a-z0-9][a-z0-9_-]*$/;

/** The engine's file name of a level, Python's repr(float) (b2p.levers.point_file): 1 -> "1.0", 0.5 -> "0.5". null where repr and JS
 *  differ (repr uses an exponent below 1e-4 and from 1e16) or for a non-finite value, so a level is never fetched under a guessed name. */
export function pyFloat(x: number): string | null {
  if (!Number.isFinite(x) || Object.is(x, -0)) return null;
  const a = Math.abs(x);
  if (a !== 0 && (a < 1e-4 || a >= 1e16)) return null;
  return Number.isInteger(x) ? `${x}.0` : String(x);
}

export type LeverEntry = { lever: string; levels: number[]; default: number };
/** levers.json: the run's baked levers, each with its baked levels in levers.yaml order and its default, and the D-4.12 note. */
export type LeversUnit = { run_hash: string; note: string; levers: LeverEntry[] };
/** One baked point: the run's answers at one lever level (exact, pre-computed). */
export type LeverPointUnit = { run_hash: string; lever: string; level: number; answers: AnswersFile };
export type ClauseEntry = { rule_id: string; field: string; default: number; levels: number[]; affected: string[] };
/** clauses.json: per clause lever its field, the bill's value, the finished levels and the affected counties. */
export type ClausesUnit = { run_hash: string; clauses: ClauseEntry[] };
/** One finished clause level: the amended Figure as the engine wrote it (b2p.clauses.AmendedFigure); pages read named fields only. */
export type ClauseLevelUnit = { run_hash: string; rule_id: string; level: number; figure: Entry & { rows: Entry[]; labels: string[] } };

const nums = (v: unknown): number[] | null => (Array.isArray(v) && v.every(isNum) ? (v as number[]) : null);

export function parseLevers(d: unknown, run_hash: string): LeversUnit | null {
  if (!isObj(d) || d.run_hash !== run_hash || !isStr(d.note) || !Array.isArray(d.levers)) return null;
  const levers: LeverEntry[] = [];
  for (const l of d.levers as unknown[]) {
    const levels = isObj(l) ? nums(l.levels) : null;
    if (!isObj(l) || !isStr(l.lever) || !SLUG.test(l.lever) || !levels || !isNum(l.default)) return null;
    levers.push({ lever: l.lever, levels, default: l.default });
  }
  return { run_hash, note: d.note, levers };
}

export function parseLeverPoint(v: Validate, d: unknown, run_hash: string, lever: string, level: number): LeverPointUnit | null {
  if (!isObj(d) || d.schema !== LEVER_POINT_SCHEMA || d.run_hash !== run_hash || d.lever !== lever || d.level !== level) return null;
  const a = v.parseAnswers(d.answers);
  if (!a.ok || a.answers.run_hash !== run_hash) return null;
  return { run_hash, lever, level, answers: a.answers };
}

export function parseClauses(d: unknown, run_hash: string): ClausesUnit | null {
  if (!isObj(d) || d.run_hash !== run_hash || !Array.isArray(d.clauses)) return null;
  const clauses: ClauseEntry[] = [];
  for (const c of d.clauses as unknown[]) {
    const levels = isObj(c) ? nums(c.levels) : null;
    if (!isObj(c) || !isStr(c.rule_id) || !SLUG.test(c.rule_id) || !isStr(c.field) || !isNum(c.default) || !levels) return null;
    if (!Array.isArray(c.affected) || !c.affected.every((x) => typeof x === "string")) return null;
    clauses.push({ rule_id: c.rule_id, field: c.field, default: c.default, levels, affected: c.affected as string[] });
  }
  return { run_hash, clauses };
}

export function parseClauseLevel(d: unknown, run_hash: string, rule_id: string, level: number): ClauseLevelUnit | null {
  if (!isObj(d) || d.schema !== "b2p.amended_figure/1" || d.base_run_hash !== run_hash || d.rule_id !== rule_id || d.level !== level) return null;
  if (!Array.isArray(d.rows) || !d.rows.every(isObj) || !Array.isArray(d.labels) || !d.labels.every((x) => typeof x === "string")) return null;
  return { run_hash, rule_id, level, figure: d as Entry & { rows: Entry[]; labels: string[] } };
}
