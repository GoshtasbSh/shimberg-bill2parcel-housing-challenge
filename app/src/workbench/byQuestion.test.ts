// Tests of the review by question logic (team lead 2026-11-29): grouping by the recorded question or the field, merged same values,
// conflict choices with Combine, question states and order, twin-section gaps and excerpts with every quote marked. Synthetic data only.
import { describe, expect, it } from "vitest";
import type { DraftView, QuestionList, Rule, RuleOptions } from "../api/workbench";
import { buildQuestions, choicesFor, CONTEXT, excerptMarks, excerptsOf, OTHER, reviewReasons, stableOrder, twinSections } from "./byQuestion";

const rule = (id: string, over: Partial<Rule> = {}): Rule =>
  ({ id, kind: "parameter", field: "height_max_stories", value: 3, unit: "stories", op: "set", status: "pending", confidence: 0.9, citation: { clause: "Section 1, 125.01055(7)(d)1.", line_start: 10, line_end: 11 }, evidence_quote: null, note: null, ...over }) as Rule;
const list = {
  version: "1",
  catch_all: "Any other rule?",
  custom_max: 10,
  topics: [
    { id: "t", name: "T", questions: [
      { id: "height", dimension: "Height", ask: "Height?", fields: ["height_max_stories"], cites: [], conditions: [{ name: "height_lookup_radius_mi", unit: "mi", meaning: "radius" }] },
      { id: "parking", dimension: "Parking", ask: "Parking?", fields: ["parking_reduction_share"], cites: [], conditions: [] },
      { id: "lot_size", dimension: "Lot size", ask: "Lot?", fields: ["min_lot_per_unit_sqft"], cites: [], conditions: [] },
    ] },
  ],
} as unknown as QuestionList;
const options = { fields: [{ name: "height_max_stories", value_type: "int", unit: "stories", description: "Most stories allowed.", ops: ["set"], reference: null, step: "envelope" }, { name: "parking_reduction_share", value_type: "number", unit: "ratio", description: "Parking cut.", ops: ["set"], reference: null, step: "pro_forma" }], zoning_classes: [], distance_columns: [] } as unknown as RuleOptions;
const draft = (rules: Rule[], conflicts: DraftView["conflicts"] = []): DraftView => ({ rules_file: { rules } as never, hash: "h", runnable: true, problems: [], not_consumed: ["height_lookup_radius_mi"], counts: {}, conflicts }) as DraftView;

describe("buildQuestions", () => {
  it("groups by the recorded question first, then by field or side condition, else Other", () => {
    const rs = [rule("r1"), rule("r2", { field: "height_lookup_radius_mi", value: 1, unit: "mi" }), rule("r3", { field: "made_up", question: "parking" }), rule("r4", { field: "made_up_too" })];
    const qs = buildQuestions(draft(rs), list, null, options);
    const of = (id: string) => qs.find((q) => q.info.id === id)?.rules.map((r) => r.id);
    expect(of("height")).toEqual(["r1", "r2"]);
    expect(of("parking")).toEqual(["r3"]);
    expect(of(OTHER)).toEqual(["r4"]);
  });

  it("an older rule with an AI-named field goes to the question that found rules in its piece (coverage table), by shared words", () => {
    const rs = [rule("r5", { field: "parking_cut_near_transit", citation: { clause: "P1", line_start: 1, line_end: 1 } }), rule("r6", { field: "lonely", citation: { clause: "P2", line_start: 2, line_end: 2 } })];
    const log = { coverage_table: { P1: { height: "rules", parking: "rules", no_question_fits: "none" }, P2: { lot_size: "rules" } } } as never;
    const qs = buildQuestions(draft(rs), list, log, options);
    expect(qs.find((q) => q.info.id === "parking")?.rules.map((r) => r.id)).toEqual(["r5"]);
    expect(qs.find((q) => q.info.id === "lot_size")?.rules.map((r) => r.id)).toEqual(["r6"]);
  });

  it("merges rules giving the same value in different places into one row", () => {
    const rs = [rule("r1"), rule("r2", { citation: { clause: "Section 2, 166.04151(7)(d)1.", line_start: 40, line_end: 41 } })];
    const h = buildQuestions(draft(rs), list, null, options).find((q) => q.info.id === "height")!;
    expect(h.rows).toHaveLength(1);
    expect(h.rows[0].rules.map((r) => r.id)).toEqual(["r1", "r2"]);
    expect(h.state).toBe("lookover");
  });

  it("an open conflict is a decision item (a values and a readers conflict on one rule are one item); the question is to decide first", () => {
    const rs = [rule("r1", { op: "at_least" }), rule("r2", { op: "reference", value: null, reference: "local_max_stories" } as Partial<Rule>), rule("r9", { field: "parking_reduction_share", value: 0.15, unit: "ratio" })];
    const conflicts = [
      { section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r1", "r2"], resolved: false, kind: "values" },
      { section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r1"], resolved: false, kind: "readers" },
    ] as DraftView["conflicts"];
    const qs = buildQuestions(draft(rs, conflicts), list, null, options);
    expect(qs[0].info.id).toBe("height");
    expect(qs[0].state).toBe("decide");
    expect(qs[0].conflicts).toHaveLength(1);
    expect(qs[0].rows).toHaveLength(0);
    expect(qs[0].counts.conflict).toBe(2);
    expect(qs.find((q) => q.info.id === "lot_size")?.state).toBe("missing");
  });
});

describe("choicesFor", () => {
  it("suggests Combine when one rule reads the highest allowed and the other gives a number in the same clause", () => {
    const c = choicesFor([rule("r1", { op: "at_least" }), rule("r2", { op: "reference", value: null } as Partial<Rule>)], "values");
    expect(c[0]).toMatchObject({ id: "combine", suggested: true, drop: ["r1"], combine: { rule: "r2", value: 3, unit: "stories" } });
    expect(c.map((x) => x.id)).toEqual(["combine", "only-r1", "only-r2", "all"]);
  });
  it("offers no Combine for two numbers, and keep or reject for a readers conflict", () => {
    expect(choicesFor([rule("r1"), rule("r2", { value: 10 })], "values").map((x) => x.id)).toEqual(["only-r1", "only-r2", "all"]);
    expect(choicesFor([rule("r1")], "readers").map((x) => x.id)).toEqual(["keep-r1", "drop-r1"]);
  });
});

describe("twins and gaps", () => {
  it("finds the twin sections and a field found in one twin only", () => {
    const f = (id: string, field: string, sec: string) => rule(id, { field, citation: { clause: `Section 1, ${sec}(7)`, line_start: 1, line_end: 1 } });
    const rs = ["a", "b", "c"].flatMap((x, i) => [f(`c${i}`, `f_${x}`, "125.01055"), f(`m${i}`, `f_${x}`, "166.04151")]);
    rs.push(f("m9", "height_max_stories", "166.04151"));
    expect(twinSections(rs)).toEqual([["125.01055", "166.04151"]]);
    const h = buildQuestions(draft(rs), list, null, options).find((q) => q.info.id === "height")!;
    expect(h.gaps[0]).toMatch(/height_max_stories was found in 166.04151 but not in its twin section 125.01055/);
  });
});

describe("excerpts", () => {
  const lines = Array.from({ length: 30 }, (_, i) => ({ number: i + 1, text: i + 1 === 11 ? "below the highest allowed or 3 stories, whichever" : `line ${i + 1}` }));
  it("one excerpt per clause with CONTEXT lines around, in bill order", () => {
    const ex = excerptsOf([rule("r2", { citation: { clause: "B", line_start: 20, line_end: 21 } }), rule("r1")], lines);
    expect(ex.map((e) => [e.clause, e.first, e.last])).toEqual([["Section 1, 125.01055(7)(d)1.", 10 - CONTEXT, 11 + CONTEXT], ["B", 20 - CONTEXT, 21 + CONTEXT]]);
  });
  it("marks each rule's quote with its id, two quotes on one line apart", () => {
    const rs = [rule("r1", { evidence_quote: "the highest allowed" }), rule("r2", { evidence_quote: "3 stories" })];
    const marks = excerptMarks(excerptsOf(rs, lines)[0], lines).get(11)!;
    expect(marks.filter((m) => m.ids.length).map((m) => [m.text, m.ids.join()])).toEqual([["the highest allowed", "r1"], ["3 stories", "r2"]]);
  });
});

// Fix round 1 (2026-11-30, BUG-20, BUG-23, BUG-24, BUG-25): review holds, rejected rules out of merged rows, conflicts shown in another
// question, Keep one naming what it rejects, and a question order that stays put after a decision.
describe("fix round 1", () => {
  const NOTE = "NEEDS REVIEW: the engine reads approval_by_right: a person must approve it / polarity: fee_ban is False but the quote says may not or shall not wording; found by a, b";
  it("a review hold is a decision of its question with its reasons in plain words, never approved by default", () => {
    const rs = [rule("r1", { note: NOTE })];
    const conflicts = [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r1"], resolved: false, kind: "review" }] as unknown as DraftView["conflicts"];
    const h = buildQuestions(draft(rs, conflicts), list, null, options).find((q) => q.info.id === "height")!;
    expect(h.state).toBe("decide");
    expect(h.counts.dflt).toBe(0);
    expect(h.conflicts).toHaveLength(1);
    expect(h.conflicts[0].kind).toBe("review");
    expect(h.conflicts[0].reasons).toEqual(reviewReasons(NOTE));
    expect(h.conflicts[0].choices.map((c) => c.id)).toEqual(["keep-r1", "drop-r1"]);
    expect(reviewReasons(NOTE)).toEqual([
      "The model reads approval by right directly, so a person must approve it.",
      "The value may be backwards: fee ban is False (no) but the quote says may not or shall not.",
    ]);
    expect(reviewReasons("found by a, b")).toEqual([]);
  });

  it("a rejected rule is never inside the merged row of a rule with the same value", () => {
    const rs = [rule("r1"), rule("r2", { status: "rejected" } as Partial<Rule>), rule("r3")];
    const h = buildQuestions(draft(rs), list, null, options).find((q) => q.info.id === "height")!;
    expect(h.rows.map((r) => r.rules.map((x) => x.id))).toEqual([["r1", "r3"], ["r2"]]);
  });

  it("a question whose rule sits in a conflict decided in another question points there, and makes no decision itself", () => {
    const rs = [rule("r1", { question: "parking" }), rule("r2", { value: 4, question: "height" })];
    const conflicts = [{ section: "125.01055", field: "height_max_stories", narrowing: null, rule_ids: ["r1", "r2"], resolved: false, kind: "values" }] as DraftView["conflicts"];
    const qs = buildQuestions(draft(rs, conflicts), list, null, options);
    const h = qs.find((q) => q.info.id === "height")!;
    const p = qs.find((q) => q.info.id === "parking")!;
    expect(p.conflicts).toHaveLength(1);
    expect(h.conflicts).toHaveLength(0);
    expect(h.elsewhere.map((e) => [e.owner, e.ownerName, e.item.rules.map((r) => r.id)])).toEqual([["parking", "Parking", ["r1", "r2"]]]);
    expect(h.state).not.toBe("decide");
  });

  it("Keep one says which rules it rejects and that they come from other clauses", () => {
    const c = choicesFor([rule("r1"), rule("r2", { value: 10, citation: { clause: "Section 2, 166.04151(7)", line_start: 20, line_end: 20 } })], "values");
    expect(c.find((x) => x.id === "only-r1")!.detail).toMatch(/Rejects r2, from another clause/);
  });

  it("stableOrder keeps the first order after a decision; new questions go last", () => {
    const qs = buildQuestions(draft([rule("r1"), rule("r3", { field: "parking_reduction_share", value: 0.1 })]), list, null, options);
    const ids = qs.map((q) => q.info.id);
    const flipped = [...qs].reverse();
    expect(stableOrder(flipped, ids).map((q) => q.info.id)).toEqual(ids);
    expect(stableOrder(flipped, ids.slice(1)).map((q) => q.info.id)).toEqual([...ids.slice(1), ids[0]]);
    expect(stableOrder(flipped, null)).toEqual(flipped);
  });
});
