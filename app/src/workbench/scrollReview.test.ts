// The review card's words for a rule the code could not fully check (plan step 5, audit 2026-11-24): a number not found in its quote
// is never approved by default, so the card says it needs the reviewer and offers Approve; a number code converted is only a notice.
import { describe, expect, it } from "vitest";
import type { Rule } from "../api/workbench";
import { chips, needsCheck, reviewFilter, statusWords } from "./ScrollReview";

const rule = (note: string | null, status: Rule["status"] = "pending"): Rule => ({ id: "r003", status, note }) as unknown as Rule;

describe("review card checks", () => {
  it("holds a number that is not in its quote", () => {
    const r = rule("flags: value_not_in_quote");
    expect(needsCheck(r)).toBe(true);
    expect(statusWords(r)).toBe("Needs your check: the number is not in the quote");
    expect(chips(r)).toContain("Number not in the quote");
  });

  it("only notes a number code converted from the stated unit", () => {
    const r = rule("stated 0.5 mi; converted by code to 804.672 m; flags: value_not_in_quote");
    expect(needsCheck(r)).toBe(false);
    expect(statusWords(r)).toBe("Approved by default");
    expect(chips(r)).toContain("Value converted: check it");
  });

  it("names a quote taken from the paragraph's lead-in", () => {
    expect(chips(rule("flags: quote_from_parent"))).toContain("Quote from the lead-in above");
  });

  it("releases a held rule once a reviewer approves it", () => {
    expect(needsCheck(rule("flags: value_not_in_quote", "approved"))).toBe(false);
  });
});

describe("reviewFilter", () => {
  const r = (id: string, field: string, status = "pending") => ({ id, field, status }) as unknown as Rule;
  const all = [r("r1", "adu_parking_spaces"), r("r2", "rental_allowed"), r("r3", "height_max_stories", "rejected")];
  const notUsed = new Set(["rental_allowed"]);
  it("each tab keeps its rules", () => {
    expect(reviewFilter(all, "all", notUsed).map((x) => x.id)).toEqual(["r1", "r2", "r3"]);
    expect(reviewFilter(all, "numbers", notUsed).map((x) => x.id)).toEqual(["r1", "r3"]);
    expect(reviewFilter(all, "changed", notUsed).map((x) => x.id)).toEqual(["r3"]);
  });
});
