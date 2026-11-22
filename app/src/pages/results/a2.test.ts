// A2 gate tests in the app (AMENDMENT-A2 A2-1, A2-M2, DESIGN-CHANGES-A2 DC-4): the clause count "x of N clauses modelled" equals the ledger
// it summarises, a ledger without its columns is not counted (never a guessed count), and the headline is the run's default-methods
// difference Figure (methods_ref equals the run's methods map), never a variant or a level Figure. Session V30 (A2 block) made them in the Session F3
// results folder; test data only.
import { describe, expect, it } from "vitest";
import { clauseCount, ledgerEntries, statusKind } from "./ledger";
import { headlineOf } from "./data";
import { headline } from "../home/HomeBody";
import type { ShellUnit } from "../../data/source";
import { RESULTS_WHY_TEMPLATES } from "../../content/results";

const row = (clause_id: string, status: string) => ({
  clause_id, citation: `Sec. ${clause_id}`, rule_ids: "", rules_proposed: 1, pending: 0, rejected_by_verifier: 0, approved: 1, edited: 0, rejected_by_reviewer: 0, status,
});

describe("clause ledger (A2-1, DC-4)", () => {
  it("counts the clauses modelled from the same rows the table shows", () => {
    const rows = ledgerEntries([row("1", "modelled by R-1"), row("2", "not modelled: field outside the engine"), row("3", "no rule proposed: human check"), row("4", "modelled by R-4, R-5")]);
    expect(rows).not.toBeNull();
    expect(clauseCount(rows ?? [])).toEqual({ modelled: 2, n: 4 });
    expect(RESULTS_WHY_TEMPLATES.clausesModelled(2, 4)).toBe("2 of 4 clauses modelled");
  });

  it("a ledger whose entries lack the ledger columns is not counted", () => {
    expect(ledgerEntries([{ clause_id: "x", text: "Synthetic clause" }])).toBeNull();
    expect(ledgerEntries([row("1", "modelled by R-1"), { clause_id: "2" }])).toBeNull();
    expect(ledgerEntries([])).toEqual([]);
  });

  it("status chips: modelled good, no rule a gray stamp, not modelled a warning", () => {
    expect(statusKind("modelled by R-1")).toBe("good");
    expect(statusKind("no rule proposed: human check")).toBe("stamp");
    expect(statusKind("not modelled: no value")).toBe("warn");
  });
});

const fig = (over: Record<string, unknown>) => ({ scenario: "bill", source_status: "simulated", side: null, methods_ref: "a".repeat(64), median: 1, p10: 0, p90: 2, ...over });

describe("headline uses methods_default only (A2-M2)", () => {
  it("picks the default-methods difference Figure, never a variant or the baseline level Figure", () => {
    const shell = {
      run_hash: "r", schema_version: "1.0.0", methods_ref: "a".repeat(64), places: [],
      state: [fig({ scenario: "today", side: "today" }), fig({ scenario: "bill", methods_ref: "b".repeat(64) }), fig({ scenario: "bill" })],
    } as unknown as ShellUnit;
    for (const pick of [headlineOf, headline]) {
      const h = pick(shell);
      expect(h?.methods_ref).toBe(shell.methods_ref);
      expect(h?.side).toBeNull();
    }
  });
});
