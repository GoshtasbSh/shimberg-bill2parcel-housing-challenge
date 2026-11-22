// The clause ledger unit read at runtime (AMENDMENT-A2 A2-1, DESIGN-CHANGES-A2 DC-4): its rows are b2p.compiler.ledger's columns, and
// "x of N clauses modelled" is counted from the same rows the table shows. A ledger whose entries lack those columns is not counted (the
// page shows the not-computed line, never a guessed count). Session V30 (A2 block) made it in the Session F3 results folder; V30 owns
// the ledger unit schema.
import type { Entry } from "../../data/source";
import type { StatusKind } from "./figmaWhy";

export type LedgerEntry = {
  clause_id: string;
  citation: string;
  rules_proposed: number;
  rejected_by_verifier: number;
  approved: number;
  edited: number;
  rejected_by_reviewer: number;
  status: string;
};

const COUNTS = ["rules_proposed", "rejected_by_verifier", "approved", "edited", "rejected_by_reviewer"] as const;
const count = (v: unknown): number | null => {
  const n = typeof v === "string" && v.trim() !== "" ? Number(v) : v;
  return typeof n === "number" && Number.isInteger(n) && n >= 0 ? n : null;
};

/** The ledger rows, or null when any entry lacks a column (b2p.compiler.ledger COLUMNS). */
export function ledgerEntries(raw: readonly Entry[]): LedgerEntry[] | null {
  const out: LedgerEntry[] = [];
  for (const e of raw) {
    const { clause_id, citation, status } = e;
    if (typeof clause_id !== "string" || typeof citation !== "string" || typeof status !== "string" || !status) return null;
    const n = COUNTS.map((k) => count(e[k]));
    if (n.some((x) => x === null)) return null;
    const [rules_proposed, rejected_by_verifier, approved, edited, rejected_by_reviewer] = n as number[];
    out.push({ clause_id, citation, rules_proposed, rejected_by_verifier, approved, edited, rejected_by_reviewer, status });
  }
  return out;
}

/** A clause is modelled when an approved or edited rule on a field the engine reads cites it (the ledger says "modelled by ..."). */
export function clauseCount(rows: readonly LedgerEntry[]): { modelled: number; n: number } {
  return { modelled: rows.filter((r) => r.status.startsWith("modelled by")).length, n: rows.length };
}

export function statusKind(status: string): StatusKind {
  return status.startsWith("modelled by") ? "good" : status.startsWith("no rule proposed") ? "stamp" : "warn";
}
