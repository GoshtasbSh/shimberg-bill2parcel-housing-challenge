// Unit tests for the dashed-stamp edge (stampDash.ts): whole dashes per side as the page-04 PNGs draw them, measured on all six
// dashed PNGs (dash centres 6 px in from each corner, on the ends of the 6 px corner arcs, period (side - 12) / round((side - 12) / 5), dash 3/5 of the period).
// Session F1 made it (dashed-stamp fix run); the pixel truth itself is checked by e2e/figma/stamp-dash.spec.ts.
import { describe, expect, it } from "vitest";
import { ARC, sideDashes, stampDashArray } from "./stampDash";

describe("dashed stamp edge", () => {
  it("fits a whole number of dashes per side, as measured on the Figma PNGs", () => {
    // [side length px, periods, period px] from the PNG fits (top rows of widths 295, 85, 275, 328; left columns of the 30.5 px height).
    for (const [len, n, p] of [[295, 57, 4.9649], [85, 15, 4.8667], [275, 53, 4.9623], [328, 63, 5.0159], [30.5, 4, 4.625]]) {
      const s = sideDashes(len);
      expect(s.n).toBe(n);
      expect(s.period).toBeCloseTo(p, 3);
      expect(s.dash).toBeCloseTo(0.6 * p, 3);
    }
  });

  it("the dasharray walks the rect path once: whole dashes per side, one dash per corner, first dash centred 6 px from the corner", () => {
    // R1 (F1 resume 3): the stamp radius is the Figma 6 px, so the dash centres 6 px from each corner sit on the arc ends and the
    // path (which starts where the top straight part begins) starts in the middle of the first top dash and ends with its other half.
    const w = 295, h = 30.5;
    expect(ARC).toBeCloseTo((Math.PI / 2) * 6, 6);
    const parts = stampDashArray(w, h).split(" ").map(Number);
    expect(parts.length % 2).toBe(0);
    const total = parts.reduce((a, b) => a + b, 0);
    expect(total).toBeCloseTo(2 * (w - 12) + 2 * (h - 12) + 4 * ARC, 1);
    const dashes = parts.filter((_, i) => i % 2 === 0 && parts[i] > 0);
    expect(dashes.length).toBe(58 + 5 + 58 + 5 + 4 + 1); // the first top dash is split across the path start
    const top = sideDashes(w);
    expect(parts[0]).toBeCloseTo(top.dash / 2, 3);
    expect(parts[1]).toBeCloseTo(top.period - top.dash, 3);
    expect(parts[2]).toBeCloseTo(top.dash, 3);
    expect(parts[parts.length - 2] + parts[0]).toBeCloseTo(top.dash, 2); // the closing half of the first dash
    expect(parts[parts.length - 1]).toBe(0);
    for (const v of parts) expect(v).toBeGreaterThanOrEqual(0);
  });

  it("is not the old fixed 3 2 pattern", () => {
    expect(stampDashArray(295, 30.5)).not.toMatch(/^3 2\b/);
    expect(sideDashes(295).period).not.toBe(5);
  });
});
