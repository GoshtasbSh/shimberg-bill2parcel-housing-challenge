// The W6 lever helpers (F6, 06-DESIGN D-3.2, D-4.5): read one lever point (LEVER_POINT_SCHEMA) as the scenario's state difference
// median and range, refusing a point that is not the run's own at that lever and level, fails the V09 validator or lacks the no-feedback
// line (G142); print a level in its unit; scale the bars of every lever on one scale. Session V27 made it; it computes no number.
import type { AnswersFile } from "../api/figure";
import { LEVER_POINT_SCHEMA } from "../api/leverPoint";

export type Validate = { parseAnswers: (a: unknown) => { ok: true; answers: AnswersFile } | { ok: false } };

/** One point as W6 shows it: the scenario's state difference (bill minus today) median and 8-in-10 range at that level. */
export type LeverPoint = { level: number; run_hash: string; median: number | null; p10: number | null; p90: number | null };

type Obj = Record<string, unknown>;
const isObj = (x: unknown): x is Obj => typeof x === "object" && x !== null && !Array.isArray(x);
const num = (x: unknown): number | null => (typeof x === "number" && Number.isFinite(x) ? x : null);

/** The point's view, or a thrown Error naming why it may not be shown (the slider then keeps the previous values). */
export function pointOf(v: Validate, body: unknown, want: { runHash: string; lever: string; level: number; scenario: string; holds: string }): LeverPoint {
  if (!isObj(body) || body.schema !== LEVER_POINT_SCHEMA) throw new Error("the point has another schema");
  if (body.run_hash !== want.runHash) throw new Error("the point is of another run");
  if (body.lever !== want.lever) throw new Error("the point is of another lever");
  if (body.level !== want.level) throw new Error("the point is at another level");
  const a = v.parseAnswers(body.answers);
  if (!a.ok) throw new Error("the point's answers fail the validator");
  if (a.answers.run_hash !== want.runHash) throw new Error("the point's answers are of another run");
  const f = (a.answers.figures as unknown[]).find((x) => isObj(x) && x.level === "state" && x.scenario === want.scenario && x.stamp_scope === "difference") as Obj | undefined;
  if (!f) throw new Error("the point has no state difference Figure for this scenario");
  if (!Array.isArray(f.cannot_say) || !f.cannot_say.includes(want.holds)) throw new Error("the point's Figure lacks the no-feedback line");
  return { level: want.level, run_hash: want.runHash, median: num(f.median), p10: num(f.p10), p90: num(f.p90) };
}

/** A level in its unit: a multiplier ("x ...") as "1.50 ×", a percent as "25 %", any other unit as the number itself. */
export function formatLevel(unit: string, v: number): string {
  if (unit.startsWith("x ") || unit === "x") return `${v.toFixed(2)} ×`;
  if (unit === "%") return `${v} %`;
  return String(v);
}

/** Bar heights in px, every lever on one scale: the tallest absolute median is max px; a missing point has no bar. */
export function barHeights(values: Array<Array<number | null>>, max: number): number[][] {
  const top = Math.max(0, ...values.flat().map((x) => (x === null ? 0 : Math.abs(x))));
  return values.map((row) => row.map((x) => (x === null || top === 0 ? 0 : (Math.abs(x) / top) * max)));
}
