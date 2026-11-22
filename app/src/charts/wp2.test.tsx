// Tests for V30 WP2 (ARCH-21, D-3.6, D-3.17): the Waterfall on per-draw sums, the interval text taken from the Figure's band_basis
// (vocab wording), and the Stamp a Figure gets from its stamp id. Session V30 made them; every number is planted test data.
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { Waterfall, waterfallSteps } from "./Waterfall";
import { ChartFrame, INTERVAL_NOTE, intervalNote } from "./ChartFrame";
import { stampFor } from "../kit/Stamp";
import { vocabGloss, vocabLabel } from "../api/vocab";

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

// Three draws where the sum of the steps' medians (10 + 2 = 12) is not the median of the per-draw totals (10, 12, 10: 10).
const steps = [
  { label: "Fee cut", draws: [10, 10, 0] },
  { label: "Margin", draws: [0, 2, 10] },
];

describe("waterfallSteps (per-draw sums)", () => {
  it("each bar runs between medians of per-draw running totals, so the total is the median per-draw total", () => {
    const out = waterfallSteps(steps);
    expect(out.map((s) => s.label)).toEqual(["Fee cut", "Margin", "Total"]);
    const totals = steps[0].draws.map((v, i) => v + steps[1].draws[i]);
    expect(out[2].to).toBe(median(totals));
    expect(out[2].to).not.toBe(median(steps[0].draws) + median(steps[1].draws));
    expect(out[0].from).toBe(0);
    expect(out[1].from).toBe(out[0].to);
    expect(out[2].from).toBe(0);
    for (const s of out) expect(s.delta).toBeCloseTo(s.to - s.from, 12);
  });

  it("refuses steps whose draw counts differ (they would not pair draw by draw)", () => {
    expect(() => waterfallSteps([{ label: "a", draws: [1, 2] }, { label: "b", draws: [1] }])).toThrow(/same non-zero length/);
  });
});

describe("Waterfall", () => {
  it("prints each step's change with its sign in text, labels the caveat, and has the same numbers as a table", () => {
    const { container } = render(<Waterfall title="Cost per unit" unit="$ per unit" steps={steps} caveat="no price feedback" />);
    expect(container.textContent).toContain("no price feedback");
    const marks = container.querySelectorAll("[data-mark='step']");
    expect(marks).toHaveLength(3);
    const texts = Array.from(container.querySelectorAll("text.val")).map((t) => t.textContent);
    expect(texts.some((t) => t?.startsWith("+"))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
    const table = screen.getByRole("table");
    expect(within(table).getByText("Total")).toBeInTheDocument();
    expect(within(table).getAllByRole("row")).toHaveLength(4);
  });

  it("no steps renders the explicit no data message, never a zero bar", () => {
    const { container } = render(<Waterfall title="Cost per unit" unit="$ per unit" steps={[]} />);
    expect(container.textContent).toContain("No data");
    expect(container.querySelector("[data-mark='step']")).toBeNull();
  });
});

describe("interval text from band_basis (D-3.17)", () => {
  it("adds the vocab label and gloss of the Figure's band basis to the interval definition", () => {
    for (const b of ["count_predictive", "parameter_uncertainty_only"] as const) {
      const text = intervalNote(b);
      expect(text.startsWith(INTERVAL_NOTE)).toBe(true);
      expect(text).toContain(vocabLabel("band_basis", b));
      expect(text).toContain(vocabGloss("band_basis", b));
    }
  });

  it("ChartFrame shows it when given the Figure's band basis", () => {
    render(
      <ChartFrame title="t" table={{ columns: ["a"], rows: [] }} bandBasis="parameter_uncertainty_only">
        <p>chart</p>
      </ChartFrame>,
    );
    expect(screen.getByText(new RegExp(vocabLabel("band_basis", "parameter_uncertainty_only")))).toBeInTheDocument();
  });
});

describe("stampFor (D-3.17, vocab stamp text)", () => {
  it("maps each stamp id to its kind and vocab label, and no stamp to no Stamp", () => {
    expect(stampFor("backtest_passed")).toEqual({ kind: "passed", label: vocabLabel("stamp", "backtest_passed") });
    expect(stampFor("backtest_not_passed")?.kind).toBe("not-passed");
    expect(stampFor("builder_response_not_backtested")?.kind).toBe("not-backtested");
    expect(stampFor("method_variant_not_backtested")?.label).toBe(vocabLabel("stamp", "method_variant_not_backtested"));
    // A baseline before the six-origin backtest has run carries no stamp (lead 2026-11-16: never claim a backtest that has not run).
    expect(stampFor(null)).toBeNull();
  });
});
