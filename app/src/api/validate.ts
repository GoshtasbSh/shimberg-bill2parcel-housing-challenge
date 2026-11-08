// The app's one gate for untrusted Figure data (ARCH-17): parse functions that run the build-time ajv validator (validateFigure.gen.js)
// plus the ARCH-17 minimum checks, and return either the typed Figure or answers file, or a refusal with run_hash, schema_version and reason.
// Session V09 made it (WP2). Any failure refuses the whole input; nothing is ever partly accepted.
import type { AnswersFile, Figure } from "./figure";
import { validateAnswers, validateFigure, type AjvError, type StandaloneValidate } from "./validateFigure.gen.js";
import { VOCAB } from "./vocab";

/** The schema major this app understands (figure.v1.json, D-3.5 "refuse an unknown major"). */
export const SCHEMA_MAJOR = 1;

export type Refusal = { ok: false; refused: true; schema_version: string | null; run_hash: string | null; reason: string };
export type FigureResult = { ok: true; figure: Figure } | Refusal;
export type AnswersResult = { ok: true; answers: AnswersFile } | Refusal;

const HEX64 = /^[0-9a-f]{64}$/;
const SEMVER = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/;

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

/** A refusal; run_hash and schema_version are echoed only when well formed, so the page never prints arbitrary input. */
function refuse(input: unknown, reason: string): Refusal {
  const o = isObj(input) ? input : {};
  const rh = typeof o.run_hash === "string" && HEX64.test(o.run_hash) ? o.run_hash : null;
  const sv = typeof o.schema_version === "string" && SEMVER.test(o.schema_version) ? o.schema_version : null;
  return { ok: false, refused: true, schema_version: sv, run_hash: rh, reason };
}

function majorProblem(v: unknown, where: string): string | null {
  if (typeof v !== "string") return `${where}schema_version is missing`;
  const m = SEMVER.exec(v);
  if (!m) return `${where}schema_version is not major.minor.patch`;
  return Number(m[1]) === SCHEMA_MAJOR ? null : `${where}schema_version major ${m[1]} is not ${SCHEMA_MAJOR}`;
}

function ajvReason(errors: AjvError[] | null | undefined): string {
  const e = errors?.[0];
  if (!e) return "does not match figure.v1.json";
  const missing = typeof e.params.missingProperty === "string" ? ` ${e.params.missingProperty}` : "";
  const extra = typeof e.params.additionalProperty === "string" ? ` ${e.params.additionalProperty}` : "";
  return `figure.v1.json: ${e.instancePath || "/"} ${e.keyword}${missing}${extra}`;
}

const inVocab = (group: keyof typeof VOCAB, v: unknown): boolean => typeof v === "string" && Object.hasOwn(VOCAB[group], v);

/** The ARCH-17 minimum checks, kept beside the schema so a looser schema can never let them through. */
function minimumProblem(f: Obj, where: string): string | null {
  const major = majorProblem(f.schema_version, where);
  if (major) return major;
  if (!inVocab("coverage_tier", f.coverage_tier)) return `${where}coverage_tier is missing or not in vocab`;
  if (!inVocab("source_status", f.source_status)) return `${where}source_status is missing or not in vocab`;
  if (!inVocab("stamp_scope", f.stamp_scope)) return `${where}stamp_scope is missing or not in vocab`;
  // Until V26 defines the gate rules the only honest values are pooled_gate_passed false and backtest_pass null (engine figure.py).
  if (f.level === "state") {
    if (typeof f.pooled_gate_passed !== "boolean") return `${where}state Figure has no pooled_gate_passed`;
    return f.pooled_gate_passed === false ? crossFieldProblem(f, where) : `${where}pooled_gate_passed is true before V26 defines the gate`;
  }
  if (f.level === "county") {
    if (!Object.hasOwn(f, "backtest_pass")) return `${where}county Figure has no backtest_pass key`;
    if (f.backtest_pass !== null) return `${where}backtest_pass is not null before V26 defines the pass rule`;
    if (f.coverage_tier === "excluded" && f.no_value_reason == null) return `${where}an excluded county Figure needs its no_value_reason`;
    return crossFieldProblem(f, where);
  }
  return `${where}level is not state or county`;
}

const BACKTEST_STAMPS = new Set(["backtest_passed", "backtest_not_passed"]);
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const present = (v: unknown): boolean => v !== null && v !== undefined;

/** The cross-field rules of the engine's _Figure._consistent (engine/b2p/figure.py), in the same order; JSON Schema cannot say them. */
function crossFieldProblem(f: Obj, where: string): string | null {
  const numbers = [f.median, f.p10, f.p90];
  if (present(f.no_value_reason)) {
    if (numbers.some(present)) return `${where}with no_value_reason, median, p10, p90 are null`;
  } else if (!numbers.every(isNum)) return `${where}without no_value_reason, median, p10, p90 are set`;
  else if (!((f.p10 as number) <= (f.median as number) && (f.median as number) <= (f.p90 as number))) return `${where}need p10 <= median <= p90`;
  if (f.stamp_scope === "level") {
    if (!present(f.side)) return `${where}a level Figure names its side, today or bill`;
    if (present(f.p_gt0) || present(f.p_meaningful)) return `${where}p_gt0 and p_meaningful belong to difference Figures`;
  } else {
    if (present(f.side)) return `${where}a difference Figure has no side`;
    if (typeof f.stamp === "string" && BACKTEST_STAMPS.has(f.stamp)) return `${where}a difference Figure carries no backtest stamp`;
    if (present(f.new_plat)) return `${where}new_plat belongs to level Figures`;
  }
  if (f.stamp === "backtest_passed" && f.band_basis === "parameter_uncertainty_only") return `${where}a passed stamp never sits on a band_basis of parameter_uncertainty_only`;
  if (present(f.baseline_status) && !(typeof f.baseline_status === "string" && BACKTEST_STAMPS.has(f.baseline_status))) return `${where}baseline_status is a backtest stamp or null`;
  if (present(f.p_meaningful) && !present(f.threshold)) return `${where}p_meaningful needs its threshold`;
  return null;
}

function run(validate: StandaloneValidate, input: unknown): string | null {
  return validate(input) ? null : ajvReason(validate.errors);
}

/** Parse one untrusted Figure (an API Figure). */
export function parseFigure(input: unknown): FigureResult {
  if (!isObj(input)) return refuse(input, "a Figure must be a JSON object");
  const problem = majorProblem(input.schema_version, "") ?? minimumProblem(input, "") ?? run(validateFigure, input);
  return problem ? refuse(input, problem) : { ok: true, figure: input as unknown as Figure };
}

/** Parse one untrusted answers file (answers.json): every Figure must pass, or the whole file is refused. */
export function parseAnswers(input: unknown): AnswersResult {
  if (!isObj(input)) return refuse(input, "an answers file must be a JSON object");
  const head = majorProblem(input.schema_version, "");
  if (head) return refuse(input, head);
  const figures = Array.isArray(input.figures) ? input.figures : null;
  if (!figures) return refuse(input, "figures is missing or not a list");
  for (let i = 0; i < figures.length; i++) {
    const f = figures[i];
    const where = `figures[${i}] `;
    if (!isObj(f)) return refuse(input, `${where}is not an object`);
    const p = minimumProblem(f, where);
    if (p) return refuse(input, p);
  }
  const problem = run(validateAnswers, input);
  if (problem) return refuse(input, problem);
  // As the engine's AnswersFile: every Figure belongs to this run and its methods map.
  for (let i = 0; i < figures.length; i++) {
    const f = figures[i] as Obj;
    if (f.run_hash !== input.run_hash) return refuse(input, `figures[${i}] run_hash is not the file's run_hash`);
    if (f.methods_ref !== input.methods_ref) return refuse(input, `figures[${i}] methods_ref is not the file's methods_ref`);
  }
  return { ok: true, answers: input as unknown as AnswersFile };
}

function parseJson<T>(text: string, parse: (v: unknown) => T | Refusal): T | Refusal {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return refuse(null, "the file is not JSON");
  }
  return parse(value);
}

/** parseAnswers on the text of answers.json. */
export const parseAnswersJson = (text: string): AnswersResult => parseJson(text, parseAnswers);
/** parseFigure on the text of one Figure. */
export const parseFigureJson = (text: string): FigureResult => parseJson(text, parseFigure);
