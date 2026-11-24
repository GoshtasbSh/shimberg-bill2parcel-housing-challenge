// The bill reader's quote marking (lead walk 2026-11-23), on the real SB 1730 lines 99 to 104 (enrolled text, public law).
import { describe, expect, it } from "vitest";
import { citedBy, quotePieces } from "./billReader";

const LINES = [
  { number: 99, text: "(7)(a) A county must authorize multifamily and mixed-" },
  { number: 100, text: "use residential as allowable uses in any area zoned for commercial," },
  { number: 101, text: "industrial, or mixed use, and in portions of any flexibly zoned" },
  { number: 104, text: "the residential units in a proposed multifamily development are" },
  { number: 105, text: "rental units that, for a period of at least 30 years, are" },
];

describe("bill reader", () => {
  it("marks a quote inside one line", () => {
    const p = quotePieces(LINES, 99, 105, "for a period of at least 30 years");
    expect(p.get(105)).toEqual([
      { text: "rental units that, ", mark: false },
      { text: "for a period of at least 30 years", mark: true },
      { text: ", are", mark: false },
    ]);
    expect(p.get(99)?.every((x) => !x.mark)).toBe(true);
  });

  it("marks a quote across lines, joining a hyphen break", () => {
    const p = quotePieces(LINES, 99, 101, "mixed-use residential as allowable uses in any area zoned for commercial, industrial, or mixed use");
    expect(p.get(99)?.at(-1)).toEqual({ text: "mixed-", mark: true });
    expect(p.get(100)).toEqual([{ text: "use residential as allowable uses in any area zoned for commercial,", mark: true }]);
    expect(p.get(101)?.[0]).toEqual({ text: "industrial, or mixed use", mark: true });
  });

  it("marks nothing when the quote is not in the cited lines", () => {
    const p = quotePieces(LINES, 99, 101, "for a period of at least 30 years");
    expect([...p.values()].flat().some((x) => x.mark)).toBe(false);
  });

  it("lists the rules citing each line", () => {
    const by = citedBy([{ id: "r005", citation: { line_start: 99, line_end: 101 } }, { id: "r006", citation: { line_start: 100, line_end: 100 } }, { id: "r0x", citation: null }]);
    expect(by.get(100)).toEqual(["r005", "r006"]);
    expect(by.get(102)).toBeUndefined();
  });
});
