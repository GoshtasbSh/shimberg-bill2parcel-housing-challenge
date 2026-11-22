// Unit tests of the D-2.6 partial stamp on the Session F3 results pages (Session V21 WP3 part 2, lead GO 2026-11-16): a state result or Figure whose
// excluded counties hold more than the partial share is never shown as an unstamped headline number. The results answer, the phone
// answer, the home statewide sentence and the workbench run headline all start with the vocab "partial" label; every number is synthetic.
import { describe, expect, it } from "vitest";
import type { StateFigure } from "../../api/figure";
import { vocabLabel } from "../../api/vocab";
import type { StateResult } from "../../api/workbench";
import { statewideSentence } from "../home/HomeBody";
import { headline } from "../../workbench/ResultsPage";
import { isPartial, partialPrefix } from "./data";

const PARTIAL = vocabLabel("source_status", "partial");
const fig = (extra: Partial<StateFigure>): StateFigure =>
  ({ level: "state", median: 4817, p10: 3091, p90: 6263, side: null, source_status: "simulated", partial: false, ...extra }) as unknown as StateFigure;
const state = (extra: Partial<StateResult>): StateResult =>
  ({ scenario: "s1", median: 12, p10: 3, p90: 30, partial: false, partial_label: null, ...extra }) as unknown as StateResult;

describe("the partial stamp (D-2.6)", () => {
  it("knows a partial Figure by its flag or its source status", () => {
    expect(isPartial(fig({ partial: true, source_status: "partial" }))).toBe(true);
    expect(isPartial(fig({ source_status: "partial" }))).toBe(true);
    expect(isPartial(fig({}))).toBe(false);
    expect(isPartial(undefined)).toBe(false);
    expect(isPartial(state({ partial: true }))).toBe(true);
  });
  it("puts the partial label in front of every headline sentence", () => {
    expect(partialPrefix(fig({ source_status: "partial" }))).toBe(`${PARTIAL}: `);
    expect(partialPrefix(fig({}))).toBe("");
    expect(statewideSentence(fig({ partial: true, source_status: "partial" }))).toMatch(new RegExp(`^${PARTIAL}: `));
    expect(statewideSentence(fig({}))).not.toMatch(new RegExp(`^${PARTIAL}`));
  });
  it("stamps the workbench run headline and says why", () => {
    const label = "partial: counties holding 6.0% of the state's residential parcels have no estimate (above 5.0%, D-2.6); not a headline";
    expect(headline(state({ partial: true, partial_label: label }))).toMatch(new RegExp(`^${PARTIAL}: `));
    expect(headline(state({}))).not.toMatch(new RegExp(`^${PARTIAL}`));
  });
});
