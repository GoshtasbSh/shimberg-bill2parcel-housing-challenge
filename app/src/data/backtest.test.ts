// Tests for the one backtest-state rule (LEAD DECISION 2026-11-16): "not passed" only for a backtest that ran and failed; nothing run
// reads "backtest not run yet", never a not-passed stamp. Session V30 made them; V29 shares the helper.
import { describe, expect, it } from "vitest";
import { backtestStampKind, backtestState, backtestText, figuresBacktestState, runBacktestState } from "./backtest";
import { vocabGloss, vocabLabel } from "../api/vocab";

describe("backtest state", () => {
  it("one value: true passed, false not passed, null or missing not run", () => {
    expect(backtestState(true)).toBe("passed");
    expect(backtestState(false)).toBe("not_passed");
    expect(backtestState(null)).toBe("not_run");
    expect(backtestState(undefined)).toBe("not_run");
  });

  it("a run: the pooled gate false with no county result is not run, never not passed", () => {
    expect(runBacktestState(false, [null, null, undefined])).toBe("not_run");
    expect(runBacktestState(false, [])).toBe("not_run");
    expect(runBacktestState(undefined, [null])).toBe("not_run");
  });

  it("a run with a failed backtest is not passed; a passed pooled gate is passed", () => {
    expect(runBacktestState(false, [null, false])).toBe("not_passed");
    expect(runBacktestState(false, [true, null])).toBe("not_passed");
    expect(runBacktestState(true, [null])).toBe("passed");
  });

  it("words and stamp: not run reads the vocab not-run wording and gets no Stamp", () => {
    expect(backtestText("not_run")).toBe(vocabLabel("terms", "backtest_not_run"));
    expect(backtestText("not_run")).not.toMatch(/not passed/i);
    expect(backtestStampKind("not_run")).toBe("not-backtested");
    expect(backtestText("not_passed")).toBe(vocabLabel("stamp", "backtest_not_passed"));
    expect(backtestStampKind("not_passed")).toBe("not-passed");
    expect(backtestText("passed")).toBe(vocabLabel("stamp", "backtest_passed"));
    expect(backtestStampKind("passed")).toBe("passed");
  });

  it("a run from its state Figures: no baseline stamp and pooled false is not run; a not-passed baseline stamp is not passed", () => {
    const fig = (stamp: string | null) => ({ stamp, pooled_gate_passed: false });
    expect(figuresBacktestState([fig(null), fig("builder_response_not_backtested")])).toBe("not_run");
    expect(figuresBacktestState([fig("backtest_not_passed")])).toBe("not_passed");
    expect(figuresBacktestState([fig(null)], [false])).toBe("not_passed");
    expect(figuresBacktestState([{ stamp: null, pooled_gate_passed: true }])).toBe("passed");
  });
});

// Session V23 (lead decision 4, 2026-11-22): the not-run stamp says why: the 2.x backtest is held for the sealed statewide read.
describe("the not-run baseline says why (V23)", () => {
  it("names the sealed statewide read and the team lead's hold", () => {
    expect(backtestText("not_run")).toBe("Baseline: backtest held for the sealed statewide read");
    expect(vocabGloss("terms", "backtest_not_run")).toMatch(/held for the sealed statewide read \(team lead 2026-11-22\)/);
  });
});
