// Tests for V30 WP3 (ARCH-21, 06-DESIGN D-3.5, D-3.16): the difference Figure's chance line P(effect > T) with T rendered and its SE or
// "SE pending", P(> 0) only in the drill with its assumption line, and the benchmark ranking across builder response on V20's beta rule
// (beta 0 plus a labelled sweep on [0, beta_cap]) with the flip input line. Session V30 made them; every number is planted test data.
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ABOVE_ZERO_LINE, chanceLine, drillLine, flipLine, seOfChance } from "./differenceText";
import { RankAcrossBeta, ranksAcrossBeta, type BetaSweep } from "./RankAcrossBeta";
import { DotWhisker } from "./DotWhisker";
import { BuildOutCurve } from "./BuildOutCurve";
import { vocabLabel } from "../api/vocab";

const fig = { p_meaningful: 0.62, threshold: 40, threshold_rule: { share: 0.01, min_homes: 10 }, p_gt0: 1, se: "SE pending" as const };

// Session V23 (lead GO 2026-11-23, D-3.9, FI-26; format: lead 2026-11-23): the chance's own SE (RQMC, D-4.7) in the chance's unit,
// "± 0.2 in 10" (one decimal); below the resolution of 1,024 draws "< 1 in 1,024"; at or above it but rounding to 0.0 "± < 0.1 in 10";
// none "SE pending". The drill line gives P(> 0) its own SE the same way.
describe("the chance's SE (D-3.9)", () => {
  it("an SE of 0, or one below 1/1024, reads < 1 in 1,024; never 0", () => {
    for (const se of [0, 0.0004, 1 / 1024 - 1e-12]) {
      expect(seOfChance(se)).toBe("< 1 in 1,024");
      expect(chanceLine({ ...fig, se_p_meaningful: se }, "state")).toContain("6 in 10 (< 1 in 1,024).");
    }
    expect(chanceLine({ ...fig, se_p_meaningful: 0 }, "state")).not.toMatch(/± 0\.0|SE pending/);
  });
  it("at or above 1/1024 but rounding to 0.0 reads ± < 0.1 in 10; larger reads one decimal; none stays SE pending", () => {
    expect(seOfChance(1 / 1024)).toBe("± < 0.1 in 10");
    expect(seOfChance(0.0049)).toBe("± < 0.1 in 10");
    expect(seOfChance(0.005)).toBe("± 0.1 in 10");
    expect(seOfChance(0.0188672953327)).toBe("± 0.2 in 10");
    expect(seOfChance(0.25)).toBe("± 2.5 in 10");
    expect(seOfChance(null)).toBe("SE pending");
    expect(seOfChance(undefined)).toBe("SE pending");
    // checker low 1 (2026-11-23): a negative or non-finite SE is invalid, never "< 1 in 1,024"
    for (const bad of [-0.01, -1e-12, Number.NaN, Number.POSITIVE_INFINITY]) expect(seOfChance(bad)).toBe("SE pending");
    expect(chanceLine({ ...fig, se_p_meaningful: 0.0188672953327 }, "state")).toContain("6 in 10 (± 0.2 in 10).");
    expect(chanceLine({ ...fig, se_p_meaningful: null }, "state")).toContain("(SE pending).");
  });
  it("the drill line carries P(> 0)'s own SE (se_p_gt0), SE pending without it", () => {
    expect(drillLine({ p_gt0: 0.55, se_p_gt0: 0.0183 })).toContain("Chance it is above zero: 6 in 10 (± 0.2 in 10).");
    expect(drillLine({ p_gt0: 1, se_p_gt0: 0 })).toContain("10 in 10 (< 1 in 1,024).");
    expect(drillLine({ p_gt0: 0.55 })).toContain("6 in 10 (SE pending).");
  });
});

describe("difference Figure lines (D-3.16)", () => {
  it("the chance line gives X in 10 above T, renders T and the rule that set it, and says SE pending", () => {
    const line = chanceLine(fig, "state");
    expect(line).toContain("6 in 10");
    expect(line).toContain("40");
    expect(line).toContain("1% of today");
    expect(line).toContain("SE pending");
    expect(line).not.toMatch(/above zero|more than 0\b|if it does/i);
  });

  it("a county line names the 10-home minimum in the rule; a state line does not", () => {
    expect(chanceLine(fig, "county")).toMatch(/at least 10 homes/);
    expect(chanceLine(fig, "state")).not.toMatch(/at least 10 homes/);
  });

  it("the rule words follow the Figure's share and minimum from protocol.yaml, never a copy (lead 2026-11-16)", () => {
    const line = chanceLine({ ...fig, threshold_rule: { share: 0.025, min_homes: 7 } }, "county") ?? "";
    expect(line).toContain("2.5% of today");
    expect(line).toContain("at least 7 homes");
    expect(chanceLine({ ...fig, threshold_rule: null }, "state")).toBeNull();
  });

  it("no p_meaningful gives no chance line, never a guessed number", () => {
    expect(chanceLine({ ...fig, p_meaningful: null }, "state")).toBeNull();
    expect(chanceLine({ ...fig, threshold: null }, "state")).toBeNull();
  });

  it("a small positive chance reads under 1 in 10, never 0 in 10; the Figure's se (of the median) is never used as the chance's SE", () => {
    expect(chanceLine({ ...fig, p_meaningful: 0.03 }, "state")).toContain("under 1 in 10");
    expect(chanceLine({ ...fig, p_meaningful: 0.97 }, "state")).toContain("over 9 in 10");
    expect(chanceLine({ ...fig, se: 12.5 }, "state")).toContain("SE pending");
  });

  it("P(> 0) appears only in the drill, with the line that it follows from the assumptions", () => {
    const drill = drillLine(fig);
    expect(drill).toContain("10 in 10");
    expect(drill).toContain(ABOVE_ZERO_LINE);
    expect(drillLine({ ...fig, p_gt0: null })).toBeNull();
  });

  it("the flip input line names the input, the value and whether it lies inside its cited range", () => {
    expect(flipLine({ key: "beta", flip_value: 1.5, inside_cited_range: true })).toBe(
      "The order of these two changes if beta reaches 1.5, a value inside its cited range.",
    );
    expect(flipLine({ key: "fee", flip_value: 9000, inside_cited_range: false })).toContain("outside its cited range");
    expect(flipLine(null)).toBeNull();
  });
});

const sweep: BetaSweep = {
  rule: "beta point 0 plus a labelled sweep on [0, beta_cap]",
  betaCap: 4,
  planted: true,
  points: [
    { label: "beta 0 (no builder response)", beta: 0, medians: { A: 0, B: 0, C: 0 } },
    { label: "sweep 1 of 2", beta: 2, medians: { A: 30, B: 50, C: 10 } },
    { label: "sweep 2 of 2", beta: 4, medians: { A: 90, B: 60, C: null } },
  ],
};

describe("ranking across builder response (V20 beta rule)", () => {
  it("ranks every scenario of any point at each point: ties share a rank, a missing value has none, and order changes are marked", () => {
    const out = ranksAcrossBeta(sweep);
    expect(out.map((p) => p.order)).toEqual([["A", "B", "C"], ["B", "A", "C"], ["A", "B", "C"]]);
    // Point 0: every median is 0, so all three share rank 1; at the last point C has no value.
    expect(out[0].rank).toEqual({ A: 1, B: 1, C: 1 });
    expect(out[1].rank).toEqual({ A: 2, B: 1, C: 3 });
    expect(out[2].rank).toEqual({ A: 1, B: 2, C: null });
    expect(out.map((p) => p.changed)).toEqual([false, true, true]);
  });

  it("a scenario missing from a point, even point 0, is in the union of names and shows not computed there, never rank 0", () => {
    const late: BetaSweep = { ...sweep, points: [{ label: "beta 0", beta: 0, medians: { A: 5 } }, { label: "sweep", beta: 2, medians: { A: 5, D: 9 } }] };
    const out = ranksAcrossBeta(late);
    expect(out[0].rank).toEqual({ A: 1, D: null });
    expect(out[1].rank).toEqual({ A: 2, D: 1 });
    render(<RankAcrossBeta rows={[]} sweep={late} />);
    const table = screen.getByRole("table", { name: /builder response/i });
    const cells = Array.from(table.querySelectorAll("td")).map((td) => td.textContent);
    expect(cells).toEqual(["1", "2", "not computed", "1"]);
  });

  it("refuses a sweep without beta point 0 first or with a point outside [0, beta_cap]", () => {
    expect(() => ranksAcrossBeta({ ...sweep, points: sweep.points.slice(1) })).toThrow(/beta point 0/);
    expect(() => ranksAcrossBeta({ ...sweep, points: [...sweep.points, { label: "x", beta: 5, medians: {} }] })).toThrow(/beta_cap/);
  });

  it("renders the ranks as a table labelled with each point, and says when the sweep is planted test data", () => {
    render(<RankAcrossBeta rows={[]} sweep={sweep} />);
    const table = screen.getByRole("table", { name: /builder response/i });
    expect(table.textContent).toContain("beta 0 (no builder response)");
    expect(screen.getByText(/planted/i)).toBeInTheDocument();
  });

  it("with no sweep it says the ranking across builder response is not computed", () => {
    render(<RankAcrossBeta rows={[{ scenario: "A", median: 1, p10: 0, p90: 2, no_value_reason: null }]} />);
    expect(screen.getByText(/across builder response: not computed/i)).toBeInTheDocument();
  });
});

describe("chance line on a real Figure shape", () => {
  it("reads the rule from the generated CountyFigure field threshold_rule", () => {
    const county: Pick<import("../api/figure").CountyFigure, "p_meaningful" | "threshold" | "threshold_rule" | "se"> = { p_meaningful: 0.5, threshold: 12, threshold_rule: { share: 0.01, min_homes: 10 }, se: "SE pending" };
    expect(chanceLine(county, "county")).toContain("1% of today's five-year total, at least 10 homes");
  });
});

describe("DifferenceFigure chance line", () => {
  it("shows the chance line after the sentence when given, and nothing when the Figure has none", async () => {
    const { DifferenceFigure } = await import("./DifferenceFigure");
    const props = {
      figure: { median: 40, p10: 10, p90: 90, stamp: null, county_fips: "12001" },
      overline: { value: "What the bill changes here" },
      stamp: null,
      sentence: { value: "About 40 homes permitted over five years." },
      why: { label: "Why this number", expanded: false, onToggle: () => undefined },
      layout: "desk" as const,
    };
    const { rerender, container } = render(<DifferenceFigure {...props} chance={chanceLine(fig, "county")} />);
    expect(container.textContent).toContain("6 in 10");
    expect(container.textContent?.indexOf("About 40")).toBeLessThan(container.textContent?.indexOf("Chance it adds") ?? -1);
    rerender(<DifferenceFigure {...props} chance={null} />);
    expect(container.textContent).not.toContain("Chance it adds");
  });
});

describe("band charts say what their band holds (D-3.17)", () => {
  it("DotWhisker and BuildOutCurve pass the Figure's band_basis to the interval note", () => {
    const label = vocabLabel("band_basis", "parameter_uncertainty_only");
    const a = render(<DotWhisker rows={[{ label: "A", median: 5, p10: 1, p90: 9 }]} bandBasis="parameter_uncertainty_only" />);
    expect(a.container.textContent).toContain(label);
    a.unmount();
    const b = render(<BuildOutCurve years={[2030]} median={[40]} p10={[20]} p90={[70]} bandBasis="parameter_uncertainty_only" />);
    expect(b.container.textContent).toContain(label);
  });
});
