// The review card's words for a rule the code could not fully check (plan step 5, audit 2026-11-24): a number not found in its quote
// is never approved by default, so the card says it needs the reviewer and offers Approve; a number code converted is only a notice.
import { describe, expect, it } from "vitest";
import type { Rule } from "../api/workbench";
import { chips, isApproved, needsCheck, openConflictIds, reviewFilter, statusWords } from "./ScrollReview";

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

describe("reviewFilter (team lead 2026-11-29: Conflicts, Rules found in the bill, Approved, Rejected)", () => {
  const r = (id: string, status = "pending", note?: string) => ({ id, field: "f", status, note }) as unknown as Rule;
  const all = [r("r1"), r("r2"), r("r3", "rejected"), r("r4", "edited"), r("r5", "pending", "flags: value_not_in_quote")];
  const held = openConflictIds([{ rule_ids: ["r2"], resolved: false }, { rule_ids: ["r1"], resolved: true }] as never);
  it("each tab keeps its rules", () => {
    expect(reviewFilter(all, "all", held).map((x) => x.id)).toEqual(["r1", "r2", "r3", "r4", "r5"]);
    expect(reviewFilter(all, "conflicts", held).map((x) => x.id)).toEqual(["r2", "r5"]);
    expect(reviewFilter(all, "approved", held).map((x) => x.id)).toEqual(["r1", "r4"]);
    expect(reviewFilter(all, "rejected", held).map((x) => x.id)).toEqual(["r3"]);
  });
  it("a rule in an open conflict is not approved by default and says so", () => {
    expect(isApproved(all[1], held)).toBe(false);
    expect(statusWords(all[1], true)).toBe("Conflict: needs your decision");
    expect(statusWords(all[0], false)).toBe("Approved by default");
  });
});
