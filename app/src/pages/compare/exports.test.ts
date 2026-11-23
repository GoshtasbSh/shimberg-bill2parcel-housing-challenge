// Tests for the comparison exports (app/src/pages/compare/exports.ts, lead item b): the CSV and the PDF hold exactly the validated state
// rows the compare page shows and the ranks across builder response, with the run_hash, and the PDF is a well-formed PDF 1.4 (its
// xref offsets point at each object). Session V27 made them before the code; every number is planted test data.
import { describe, expect, it } from "vitest";
import type { BetaSweep, RankRow } from "../../charts/RankAcrossBeta";
import { comparisonCsv, comparisonPdf } from "./exports";

const H = "a".repeat(64);
const ROWS: RankRow[] = [
  { scenario: "bill1", median: 1234.5, p10: 100, p90: 2000, no_value_reason: null },
  { scenario: "=cmd", median: null, p10: null, p90: null, no_value_reason: "refused county" },
];
const SWEEP: BetaSweep = {
  rule: "planted beta sweep: never real",
  betaCap: 0.08,
  planted: true,
  points: [
    { label: "beta 0 (no builder response)", beta: 0, medians: { bill1: 10, "=cmd": 20 } },
    { label: "beta 0.08", beta: 0.08, medians: { bill1: 30, "=cmd": 5 } },
  ],
};
const text = (b: Uint8Array): string => new TextDecoder("latin1").decode(b);

describe("comparison CSV", () => {
  it("run_hash first, one row per scenario with the stored values, a rank column per beta point, formula cells quoted", () => {
    const lines = comparisonCsv(ROWS, SWEEP, H).split("\r\n");
    expect(lines[0]).toBe(`# run_hash,${H}`);
    expect(lines[1]).toBe("scenario,median,p10,p90,no_value,rank at beta 0 (no builder response),rank at beta 0.08");
    expect(lines[2]).toBe("bill1,1234.5,100,2000,,2,1");
    expect(lines[3]).toBe("'=cmd,,,,refused county,1,2");
  });
  it("with no sweep there are no rank columns", () => {
    expect(comparisonCsv(ROWS, null, H).split("\r\n")[1]).toBe("scenario,median,p10,p90,no_value");
  });
});

describe("comparison PDF", () => {
  it("is PDF 1.4 with a valid xref, and holds the run_hash, every scenario, its numbers and the ranks", () => {
    const b = comparisonPdf(ROWS, SWEEP, H);
    const t = text(b);
    expect(t.startsWith("%PDF-1.4\n")).toBe(true);
    expect(t.trimEnd().endsWith("%%EOF")).toBe(true);
    const start = Number(/startxref\n(\d+)\n/.exec(t)?.[1]);
    expect(t.slice(start, start + 4)).toBe("xref");
    const offsets = [...t.slice(start).matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
    expect(offsets.length).toBeGreaterThanOrEqual(5);
    offsets.forEach((o, i) => expect(t.slice(o, o + `${i + 1} 0 obj`.length)).toBe(`${i + 1} 0 obj`));
    for (const s of [H, "bill1", "1,234.5", "100 to 2,000", "=cmd", "refused county", "beta 0.08", "planted beta sweep: never real"]) expect(t).toContain(s);
  });
  it("escapes PDF string delimiters and replaces non-ASCII, so no text breaks the stream", () => {
    const t = text(comparisonPdf([{ scenario: "a (b) \\ c é", median: 1, p10: 1, p90: 1, no_value_reason: null }], null, H));
    expect(t).toContain("a \\(b\\) \\\\ c ?");
    expect(t).toContain("not computed");
  });
  it("breaks a long list onto further pages", () => {
    const many = Array.from({ length: 150 }, (_, i) => ({ scenario: `s${i}`, median: i, p10: i, p90: i, no_value_reason: null }));
    const t = text(comparisonPdf(many, null, H));
    expect(Number(/\/Count (\d+)/.exec(t)?.[1])).toBeGreaterThan(1);
    expect(t).toContain("s149");
  });
});

// Session V23 (lead, 2026-11-22): the PDF header names the run's place scope (content/scope.ts scopeName), "statewide" only for a
// statewide run (scope null).
describe("comparison PDF scope (V23)", () => {
  it("names the county of a one-county run, and says statewide only without a scope", () => {
    expect(text(comparisonPdf(ROWS, null, H, "Alachua County"))).toContain("over five years, Alachua County");
    expect(text(comparisonPdf(ROWS, null, H, "Alachua County"))).not.toContain("statewide");
    expect(text(comparisonPdf(ROWS, null, H))).toContain("over five years, statewide");
  });
});
