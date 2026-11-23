// The one backtest-state rule (LEAD DECISION 2026-11-16) for every page: "not passed" only for a backtest that ran and failed; when none
// has run (the pooled gate false and no county result) the words are the vocab "Baseline: backtest held for the sealed statewide read" on the dashed
// "not backtested" Stamp, never the not-passed one.
// Session V30 made it; V29 (map) shares it, so the rule lives in one place.
import { vocabLabel } from "../api/vocab";
import type { StampKind } from "../kit/Stamp";

export type BacktestState = "passed" | "not_passed" | "not_run";

/** One value: true passed, false not passed, null or missing not run. */
export function backtestState(pass: boolean | null | undefined): BacktestState {
  return pass === true ? "passed" : pass === false ? "not_passed" : "not_run";
}

/** A run: passed when the pooled gate passed; not passed only when some result is a real pass or fail; otherwise not run. The pooled
 * gate alone cannot say "not run": it is the literal false until V26 defines it. */
export function runBacktestState(pooled: boolean | null | undefined, results: readonly (boolean | null | undefined)[]): BacktestState {
  if (pooled === true) return "passed";
  return results.some((r) => r === true || r === false) ? "not_passed" : "not_run";
}

export function backtestText(s: BacktestState): string {
  return s === "not_run" ? vocabLabel("terms", "backtest_not_run") : vocabLabel("stamp", s === "passed" ? "backtest_passed" : "backtest_not_passed");
}

/** The Stamp kind of a state; not run gets the dashed "not backtested" kind, so no page draws a not-passed stamp for a test that did not
 * happen. */
export function backtestStampKind(s: BacktestState): StampKind {
  return s === "passed" ? "passed" : s === "not_passed" ? "not-passed" : "not-backtested";
}

const STAMP_RESULT: Record<string, boolean | undefined> = { backtest_passed: true, backtest_not_passed: false };

/** A run from its state Figures (pooled gate and baseline stamps) and any county results the page holds. */
export function figuresBacktestState(
  figures: readonly { stamp?: string | null; pooled_gate_passed?: boolean }[],
  counties: readonly (boolean | null | undefined)[] = [],
): BacktestState {
  const pooled = figures.some((f) => f.pooled_gate_passed === true);
  return runBacktestState(pooled, [...figures.map((f) => (f.stamp ? STAMP_RESULT[f.stamp] : undefined)), ...counties]);
}
