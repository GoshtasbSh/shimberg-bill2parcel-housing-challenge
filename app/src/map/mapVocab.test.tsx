// The map's user-facing words come from the one vocabulary (engine/b2p/vocab.yaml group "map", D-3.12): the table's "about" style,
// "about zero", the cap, "% of today" and its small-today wording, the backtest-not-run and not-passed words, the scale bar label and
// the pattern legend words. Editing vocab.yaml (then make types) changes them everywhere; the D-3.12 literal gate keeps the labels out
// of app code. Session V29 made it.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VOCAB, vocabLabel } from "../api/vocab";
import { RESULTS } from "../content/results";
import CountyMap from "../pages/results/CountyMap";
import { aboutCount } from "../pages/results/data";
import { PatternLegend } from "../pages/results/PatternLegend";
import { buildBreakSets, countyName, fmtCount, fmtRate, pctOfToday, patternWord, type MapRow } from "./mapspec";

const m = (id: string) => vocabLabel("map" as never, id as never);

describe("map words come from vocab group map (V29)", () => {
  it("vocab.yaml has the map group with every map word", () => {
    expect(Object.keys((VOCAB as Record<string, object>).map ?? {}).sort()).toEqual(
      ["about", "about_zero", "backtest_not_run", "no_outcome_colour", "not_passed", "over_cap", "range_and_over", "range_and_under", "range_to", "pct_of_today", "scale_name", "scale_unit", "today_too_small", "under_cap"].sort(),
    );
  });
  it("the table count style, zero and cap read the vocab labels", () => {
    expect(aboutCount(410, "difference")).toBe(`${m("about")} +410`);
    expect(aboutCount(0, "difference")).toBe(m("about_zero"));
    expect(fmtCount(0, "level")).toBe(m("about_zero"));
    expect(fmtRate(0, "difference")).toBe(m("about_zero"));
    expect(fmtCount(2_000_000_000, "level")).toBe(`${m("over_cap")} 999,999,999`);
    expect(fmtCount(-2_000_000_000, "difference")).toBe(`${m("under_cap")} -999,999,999`);
    expect(RESULTS.aboutZero).toBe(m("about_zero"));
  });
  it("% of today: the column label and the small-today wording", () => {
    expect(RESULTS.cols.share).toBe(m("pct_of_today"));
    expect(pctOfToday(5, 9)).toBe(m("today_too_small"));
  });
  it("names and legend words: backtest not run, not passed, and the pattern words", () => {
    const r: MapRow = { fips: "12001", name: "Alachua", tier: "tier_1", backtestPass: false, median: 5, p10: 1, p90: 9, residentialParcels: 1000, excludedShare: null, z: null, proxyZoning: false };
    const set = [...buildBreakSets([{ key: { lockSha: "a", engineVersion: "1", metric: "m" }, scope: "difference", runHash: "", rows: [r] }]).values()][0]!;
    const name = countyName(r, set, true, "difference");
    expect(countyName({ ...r, backtestPass: null }, set, true, "difference")).toContain(m("backtest_not_run"));
    expect(countyName({ ...r, backtestPass: null }, set, true, "difference")).toContain(m("no_outcome_colour"));
    expect(name).toContain(m("not_passed"));
    expect(patternWord("not_passed")).toBe(m("not_passed"));
    expect(patternWord("proxy")).toBe(vocabLabel("source_status", "proxy"));
    expect(patternWord("no_estimate")).toBe(vocabLabel("empty_value", "no_value"));
    const { container } = render(<PatternLegend present={["not_passed"]} />);
    expect(container.textContent).toBe(m("not_passed"));
  });
  it("the scale bar's name and label", () => {
    const { container } = render(<CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={{ stroke: 1, dash: [2, 2] }} label="map" scaleBar />);
    const g = container.querySelector("g.rs-scale");
    const desc = document.getElementById(container.querySelector("svg")?.getAttribute("aria-describedby") ?? "-");
    expect(desc?.textContent).toContain(m("scale_name"));
    expect(g?.querySelector("text")?.textContent).toBe(`100 ${m("scale_unit")}`);
  });
});

// Session V23 (lead, from the V20 audit, 2026-11-22): "about zero" also names a county whose 8-in-10 range crosses zero
// (mapspec.ts classifyOutcome crossesZero), so its gloss says both cases.
describe("about_zero gloss covers both cases (V23)", () => {
  it("says rounds to zero and a range that crosses zero", () => {
    const g = VOCAB.map.about_zero.gloss;
    expect(g).toMatch(/rounds to zero homes/);
    expect(g).toMatch(/8-in-10 range runs from a loss to a gain/);
  });
});
