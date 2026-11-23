// Tests of the W6 lever helpers (F6, 06-DESIGN D-3.2, D-4.5): a saved or live point is shown only when it is the run's own point at that
// lever and level, its answers pass the V09 validator, it holds the scenario's state difference Figure and that Figure carries the
// no-feedback line; the level is printed in its unit; the bars share one scale and are never a number the page made up.
// Session V27 wrote them before the code.
import { describe, expect, it } from "vitest";
import { barHeights, formatLevel, pointOf, type Validate } from "./levers";

const HASH = "a".repeat(64);
const HOLDS = "holds rents, land prices and the permit trend fixed: no price or demand feedback";
const fig = (over: Record<string, unknown> = {}) => ({
  level: "state", scenario: "s1", stamp_scope: "difference", median: 120, p10: 10, p90: 300, cannot_say: ["x", HOLDS], run_hash: HASH, ...over,
}); // prettier-ignore
const body = (over: Record<string, unknown> = {}, figures: unknown[] = [fig()]) => ({
  schema: "b2p.lever_point/4", run_hash: HASH, lever: "fee_multiplier", level: 1.5, answers: { run_hash: HASH, figures }, ...over,
}); // prettier-ignore
// A validator stand-in: it accepts answers with a run_hash and a figures list, as parseAnswers does for a valid file.
const v: Validate = {
  parseAnswers: (a: unknown) => {
    const x = a as { run_hash?: unknown; figures?: unknown };
    return typeof x?.run_hash === "string" && Array.isArray(x.figures) ? ({ ok: true, answers: x } as never) : ({ ok: false, errors: ["bad"] } as never);
  },
};

describe("pointOf", () => {
  it("returns the scenario's state difference median and range at that level", () => {
    expect(pointOf(v, body(), { runHash: HASH, lever: "fee_multiplier", level: 1.5, scenario: "s1", holds: HOLDS })).toEqual({
      level: 1.5, run_hash: HASH, median: 120, p10: 10, p90: 300,
    }); // prettier-ignore
  });
  it.each([
    ["another schema", body({ schema: "b2p.lever_point/1" }), /schema/],
    ["another run", body({ run_hash: "b".repeat(64) }), /run/],
    ["another lever", body({ lever: "cost_scale" }), /lever/],
    ["another level", body({ level: 1.0 }), /level/],
    ["answers the validator refuses", body({ answers: { figures: "no" } }), /validator/],
    ["answers of another run", body({ answers: { run_hash: "c".repeat(64), figures: [fig()] } }), /run/],
    ["no state difference Figure for the scenario", body({}, [fig({ scenario: "s2" }), fig({ stamp_scope: "level" })]), /no state/],
    ["no no-feedback line (G142)", body({}, [fig({ cannot_say: ["x"] })]), /no-feedback/],
  ])("refuses %s", (_name, b, why) => {
    expect(() => pointOf(v, b, { runHash: HASH, lever: "fee_multiplier", level: 1.5, scenario: "s1", holds: HOLDS })).toThrow(why);
  });
});

describe("formatLevel", () => {
  it("prints a multiplier as 2 decimals and the times sign, a percent with its sign, anything else as is", () => {
    expect(formatLevel("x each jurisdiction's impact fees", 1.5)).toBe("1.50 ×");
    expect(formatLevel("%", 25)).toBe("25 %");
    expect(formatLevel("quantile of each class's registered r_dev range (spaces per unit)", 0.25)).toBe("0.25");
  });
});

describe("barHeights", () => {
  it("scales every lever's bars on one scale to the tallest absolute median; a point not made yet has no bar", () => {
    expect(barHeights([[10, 20, null], [-40, 5]], 80)).toEqual([[20, 40, 0], [80, 10]]);
  });
  it("all zero or missing medians give no bar at all", () => {
    expect(barHeights([[0, null]], 80)).toEqual([[0, 0]]);
  });
});
