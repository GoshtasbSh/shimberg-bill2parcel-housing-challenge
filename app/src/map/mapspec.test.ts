// Tests of the ARCH-20 mapspec (app/src/map/mapspec.ts): one shared break set per (data.lock sha, engine version, metric), the per-1,000
// residential parcel rate, the signed outcome rules (sequential, diverging only below zero, about zero), the pass gate, the status patterns
// and the stamp_scope label, sign and cap rules. Session V29 wrote them first (WP1a, WP3a); every value here is synthetic.
import { describe, expect, it } from "vitest";
import { backtestState } from "../data/backtest";
import { vocabLabel } from "../api/vocab";
import {
  BREAK_METHOD,
  breakKeyId,
  buildBreakSets,
  classifyOutcome,
  countyName,
  fmtCount,
  fmtRate,
  groupLabel,
  legendTitle,
  mapPanels,
  pctOfToday,
  per1000,
  quantileEdges,
  statusPatterns,
  tierClass,
  type MapRow,
} from "./mapspec";

const key = { lockSha: "a".repeat(64), engineVersion: "2.0.0", metric: "homes_5yr_difference" };

const row = (over: Partial<MapRow>): MapRow => ({
  fips: "12001",
  name: "Alachua",
  tier: "tier_1",
  backtestPass: true,
  median: 100,
  p10: 50,
  p90: 150,
  residentialParcels: 100_000,
  excludedShare: 0,
  z: 0.9,
  proxyZoning: false,
  ...over,
});

describe("per-1,000 rate", () => {
  it("divides the median by residential parcels per 1,000", () => {
    expect(per1000(250, 25_000)).toBe(10);
  });
  it("gives no rate when the denominator is missing or zero (never divides by zero)", () => {
    expect(per1000(250, 0)).toBeNull();
    expect(per1000(250, null)).toBeNull();
    expect(per1000(null, 1000)).toBeNull();
    expect(per1000(Number.NaN, 1000)).toBeNull();
  });
});

describe("quantile edges", () => {
  it("cuts k classes at the quantiles, rounded to 2 significant figures", () => {
    const edges = quantileEdges([1, 2, 3, 4, 5, 6, 7, 8, 9], 3);
    expect(edges).toEqual([4, 7]);
  });
  it("gives one class per distinct value when there are fewer values than classes (one county, Alachua)", () => {
    expect(quantileEdges([12.3], 3)).toEqual([]);
    expect(quantileEdges([1, 1, 5], 3)).toEqual([5]);
  });
  it("names the method", () => {
    expect(BREAK_METHOD).toBe("quantile, per side of zero");
  });
});

describe("one break set per (lock sha, engine version, metric)", () => {
  it("baseline and two benchmarks of one lock share one break set; the run hash is never part of the key", () => {
    const runs = [
      { key, scope: "difference" as const, runHash: "1".repeat(64), rows: [row({ fips: "12001", median: 100 })] },
      { key, scope: "difference" as const, runHash: "2".repeat(64), rows: [row({ fips: "12003", median: 400 })] },
      { key, scope: "difference" as const, runHash: "3".repeat(64), rows: [row({ fips: "12005", median: 900 })] },
    ];
    const sets = buildBreakSets(runs);
    expect(sets.size).toBe(1);
    const set = sets.get(breakKeyId(key));
    expect(set?.values).toHaveLength(3);
    expect(breakKeyId(key)).not.toContain("1".repeat(64));
  });
  it("a different metric or engine version gets its own set", () => {
    const k2 = { ...key, engineVersion: "2.0.1" };
    const k3 = { ...key, metric: "homes_5yr_level" };
    expect(new Set([breakKeyId(key), breakKeyId(k2), breakKeyId(k3)]).size).toBe(3);
  });
  it("level Figures always use the sequential ramp", () => {
    const sets = buildBreakSets([{ key: { ...key, metric: "level" }, scope: "level", runHash: "x", rows: [row({ median: 0 }), row({ fips: "12003", median: 500 })] }]);
    expect([...sets.values()][0]?.kind).toBe("sequential");
  });
  it("a difference set is diverging only when its minimum is below zero", () => {
    const pos = buildBreakSets([{ key, scope: "difference", runHash: "x", rows: [row({ median: 0 }), row({ fips: "12003", median: 500 })] }]);
    expect([...pos.values()][0]?.kind).toBe("one-sided");
    const neg = buildBreakSets([{ key, scope: "difference", runHash: "x", rows: [row({ median: -40, p10: -60, p90: -20 }), row({ fips: "12003", median: 500 })] }]);
    expect([...neg.values()][0]?.kind).toBe("diverging");
  });
  it("the two sides of a diverging set get their own edges (asymmetric breaks, A14)", () => {
    const rows = [-1, -2, -3, 10, 200, 300, 4000, 5000, 6000].map((m, i) => row({ fips: String(12001 + 2 * i), median: m * 100, p10: m * 100, p90: m * 100 }));
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows }]).values()][0]!;
    expect(set.kind).toBe("diverging");
    expect(set.lossEdges).not.toEqual(set.gainEdges);
  });
});

describe("outcome classes and the pass gate", () => {
  const rows = [
    row({ fips: "12001", median: 5000, p10: 4000, p90: 6000 }),
    row({ fips: "12003", median: 20_000, p10: 15_000, p90: 25_000 }),
    row({ fips: "12005", median: 90_000, p10: 80_000, p90: 99_000 }),
    row({ fips: "12007", median: -3000, p10: -4000, p90: -2000 }),
    row({ fips: "12009", median: 100, p10: -200, p90: 400 }),
  ];
  const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows }]).values()][0]!;

  it("before the pooled gate passes there is no outcome panel and no ramp fill", () => {
    expect(mapPanels(false)).toEqual(["tier"]);
    for (const r of rows) expect(classifyOutcome(r, set, false)).toBe("not-passed");
  });
  it("the tier map is always the first panel", () => {
    expect(mapPanels(true)[0]).toBe("tier");
    expect(mapPanels(true)).toEqual(["tier", "outcome"]);
  });
  it("after the gate a not-passed county has no ramp fill and carries the not-passed pattern", () => {
    const np = row({ fips: "12011", backtestPass: false, median: 9000, p10: 8000, p90: 10_000 });
    expect(classifyOutcome(np, set, true)).toBe("not-passed");
    expect(statusPatterns(np)).toContain("not_passed");
    const notYet = row({ fips: "12013", backtestPass: null });
    expect(classifyOutcome(notYet, set, true)).toBe("not-passed");
  });
  it("a planted negative county never gets a gain class", () => {
    expect(classifyOutcome(rows[3]!, set, true)).toMatch(/^loss-[123]$/);
  });
  it("a county whose interval crosses zero gets the about-zero class", () => {
    expect(classifyOutcome(rows[4]!, set, true)).toBe("zero");
  });
  it("a difference set with every value >= 0 still has the about-zero class", () => {
    const pos = [row({ median: 50, p10: 0, p90: 90 }), row({ fips: "12003", median: 5000, p10: 4000, p90: 6000 })];
    const s = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows: pos }]).values()][0]!;
    expect(classifyOutcome(pos[0]!, s, true)).toBe("zero");
    expect(classifyOutcome(pos[1]!, s, true)).toMatch(/^gain-[123]$/);
  });
  it("a level Figure with zeros stays sequential, never about zero", () => {
    const lv = [row({ median: 0, p10: 0, p90: 0 }), row({ fips: "12003", median: 500, p10: 400, p90: 600 })];
    const s = [...buildBreakSets([{ key: { ...key, metric: "level" }, scope: "level", runHash: "x", rows: lv }]).values()][0]!;
    expect(classifyOutcome(lv[0]!, s, true)).toMatch(/^seq-[1-7]$/);
  });
  it("an excluded county is excluded and a county with no rate has no class", () => {
    expect(classifyOutcome(row({ tier: "excluded" }), set, true)).toBe("excluded");
    expect(classifyOutcome(row({ residentialParcels: 0 }), set, true)).toBe("none");
    expect(classifyOutcome(row({ median: null, p10: null, p90: null }), set, true)).toBe("none");
  });
  it("every outcome class the map can show is one the table can show (the class is read from the table)", () => {
    const seen = new Set(rows.map((r) => classifyOutcome(r, set, true)));
    expect(seen.has("zero")).toBe(true);
  });
});

describe("tier classes and status patterns", () => {
  it("maps coverage tiers to the F3 tier classes", () => {
    expect(tierClass("tier_1")).toBe("tier-1");
    expect(tierClass("tier_3")).toBe("tier-3");
    expect(tierClass("excluded")).toBe("excluded");
    expect(tierClass("not_computed")).toBe("none");
  });
  it("a tier-2 county with z = 0 carries the PROXY hatch (FI-32)", () => {
    expect(statusPatterns(row({ tier: "tier_2", z: 0 }))).toContain("proxy");
  });
  it("PROXY falls back to the Figure's proxy_zoning flag when z is not given", () => {
    expect(statusPatterns(row({ z: null, proxyZoning: true }))).toContain("proxy");
    expect(statusPatterns(row({ z: null, proxyZoning: false }))).not.toContain("proxy");
  });
  it("no estimate is its own pattern", () => {
    expect(statusPatterns(row({ median: null }))).toContain("no_estimate");
    expect(statusPatterns(row({ tier: "excluded" }))).toContain("no_estimate");
  });
});

describe("label, sign and cap from stamp_scope (FI-19)", () => {
  it("level label is unsigned; difference label names the bill", () => {
    expect(groupLabel("level")).toBe("homes permitted");
    expect(groupLabel("difference")).toBe("homes added by the bill");
  });
  it("a level count never carries a plus", () => {
    expect(fmtCount(1234, "level")).toBe("1,234");
  });
  it("a difference count is signed", () => {
    expect(fmtCount(1234, "difference")).toBe("+1,234");
    expect(fmtCount(-56, "difference")).toBe("-56");
  });
  it("zero never prints a bare 0", () => {
    expect(fmtCount(0, "level")).not.toBe("0");
    expect(fmtCount(0, "difference")).not.toMatch(/^[+-]?0$/);
    expect(fmtRate(0, "difference")).not.toMatch(/^[+-]?0(\.0)?$/);
  });
  it("the cap reads over 999,999,999, never a trailing plus", () => {
    expect(fmtCount(2_000_000_000, "level")).toBe("over 999,999,999");
    expect(fmtCount(2_000_000_000, "difference")).toBe("over 999,999,999");
    expect(fmtCount(-2_000_000_000, "difference")).toBe("under -999,999,999");
    expect(fmtCount(2_000_000_000, "level").endsWith("+")).toBe(false);
  });
  it("the rate keeps one decimal and the same sign rule", () => {
    expect(fmtRate(12.345, "level")).toBe("12.3");
    expect(fmtRate(12.345, "difference")).toBe("+12.3");
  });
  it("the legend title names the per-1,000 denominator and the interval rule; the sourced denominator (AR9) drops the estimate label", () => {
    const t = legendTitle("difference");
    expect(t).toContain("per 1,000 residential parcels");
    expect(t).not.toContain("estimate");
    expect(t).toContain("interval per county");
  });
});

describe("% of today (table and drill only)", () => {
  it("shows the percent when today's median is at least 10", () => {
    expect(pctOfToday(5, 10)).toBe("50%");
    expect(pctOfToday(-3, 200)).toBe("-1.5%");
  });
  it("says today is too small to compare below 10", () => {
    expect(pctOfToday(5, 9.9)).toBe("today too small to compare");
    expect(pctOfToday(5, null)).toBe("today too small to compare");
  });
});

describe("county accessible name", () => {
  it("names county, tier, backtest status, value, class, interval, excluded share and every pattern", () => {
    const r = row({ tier: "tier_2", z: 0, backtestPass: false, median: 120, p10: -10, p90: 300, excludedShare: 0.25 });
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows: [r, row({ fips: "12003", median: -50, p10: -80, p90: -20 })] }]).values()][0]!;
    const name = countyName(r, set, true, "difference");
    expect(name).toContain("Alachua");
    expect(name).toContain("Tier 2");
    expect(name).toContain("backtest not passed");
    expect(name).toContain("+120");
    expect(name).toContain("not passed");
    expect(name).toContain("-10 to +300");
    expect(name).toContain("25% of parcels excluded");
    expect(name).toContain("PROXY");
  });
  it("names the about-zero class in words", () => {
    const r = row({ median: 100, p10: -200, p90: 400 });
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows: [r, row({ fips: "12003", median: -50, p10: -80, p90: -20 })] }]).values()][0]!;
    expect(countyName(r, set, true, "difference")).toContain("about zero");
  });
});

describe("three backtest states (LEAD DECISION 2026-11-16): not passed only for false, on both maps; null is not run", () => {
  it("backtestState maps true, false and null", () => {
    expect([true, false, null, undefined].map((v) => backtestState(v))).toEqual(["passed", "not_passed", "not_run", "not_run"]);
  });
  it("the not-passed pattern appears only for backtest_pass false, never for null, whatever the gate", () => {
    expect(statusPatterns(row({ backtestPass: false }))).toContain("not_passed");
    expect(statusPatterns(row({ backtestPass: null }))).not.toContain("not_passed");
    expect(statusPatterns(row({ backtestPass: true }))).not.toContain("not_passed");
  });
  it("names: gate shut names no outcome class; a null county reads backtest not run yet and never not passed", () => {
    const rows = [row({ backtestPass: null }), row({ fips: "12003", backtestPass: false })];
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows }]).values()][0]!;
    const notPassed = vocabLabel("map", "not_passed");
    for (const pooled of [false, true]) {
      const n0 = countyName(rows[0]!, set, pooled, "difference");
      expect(n0).toContain(vocabLabel("map", "backtest_not_run"));
      expect(n0).not.toContain(notPassed);
      expect(n0).not.toContain("patterns:");
      const n1 = countyName(rows[1]!, set, pooled, "difference");
      expect(n1).toContain(`patterns: ${notPassed}`);
    }
    expect(countyName(rows[0]!, set, true, "difference")).toContain(vocabLabel("map", "no_outcome_colour"));
    expect(countyName(rows[0]!, set, false, "difference")).not.toContain(vocabLabel("map", "no_outcome_colour"));
  });
});

describe("V29 checker fixes", () => {
  it("a county with a median but no rate (residential parcels null or 0) carries the no-estimate pattern (ARCH-20 (b))", () => {
    expect(statusPatterns(row({ median: 120, residentialParcels: null }))).toContain("no_estimate");
    expect(statusPatterns(row({ median: 120, residentialParcels: 0 }))).toContain("no_estimate");
    expect(statusPatterns(row({ median: 120, residentialParcels: 1000 }))).not.toContain("no_estimate");
  });
  it("a rate on a class edge falls in the upper class (edge <= v)", () => {
    const rows = [1, 2, 3, 4, 5, 6, 7, 8, 9].map((m, i) => row({ fips: String(12001 + 2 * i), median: m, p10: m, p90: m, residentialParcels: 1000 }));
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows }]).values()][0]!;
    expect(set.gainEdges).toEqual([4, 7]);
    const at = (m: number) => classifyOutcome(row({ median: m, p10: m, p90: m, residentialParcels: 1000 }), set, true);
    expect(at(3.9)).toBe("gain-1");
    expect(at(4)).toBe("gain-2");
    expect(at(6.9)).toBe("gain-2");
    expect(at(7)).toBe("gain-3");
  });
  it("a measured zero reads about zero, never the missing-value label", () => {
    const missing = vocabLabel("empty_value", "no_value");
    expect(fmtCount(0, "difference")).toBe("about zero");
    expect(fmtCount(0.4, "level")).toBe("about zero");
    expect(fmtRate(0, "difference")).toBe("about zero");
    expect(fmtCount(null, "difference")).toBe(missing);
    const r = row({ median: 0, p10: -5, p90: 5 });
    const set = [...buildBreakSets([{ key, scope: "difference", runHash: "x", rows: [r, row({ fips: "12003", median: -50, p10: -80, p90: -20 })] }]).values()][0]!;
    expect(countyName(r, set, true, "difference")).not.toContain(missing);
  });
});
