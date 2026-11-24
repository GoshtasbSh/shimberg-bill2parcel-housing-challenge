// The W3 review rules logic shared by the desktop page and the M8 phone card: the reviewer rule (the API's own _plain rule, nothing
// stricter), the request bodies exactly as s08-api review.py takes them, the proposed commit version, the reject reasons the W3d frame
// draws, the queue order and the mapping of an API refusal onto form fields. Session F5 made it (WP2). No bulk approval exists anywhere.
import { vocabGloss } from "../api/vocab";
import { ApiError, type CommitRequest, type Rule, type RulePatch } from "../api/workbench";

/** The API's _plain(value, 80) for a reviewer: 1 to 80 characters after strip, no control (Cc) or surrogate (Cs) characters. */
export function reviewerOk(name: string): boolean {
  const t = name.trim();
  return t.length >= 1 && [...t].length <= 80 && !/[\p{Cc}\p{Cs}]/u.test(t);
}

/** Bodies of PATCH /draft/rules/{rule_id}: base_hash from the last GET /draft (or the DraftView a PATCH returned). */
export const approveBody = (base_hash: string, reviewer: string): RulePatch => ({ action: "approve", base_hash, reviewer });
/** Step 7: what an edit changes beyond value and unit; only the parts the reviewer changed are sent. */
export type Meaning = Pick<RulePatch, "field" | "op" | "zoning_classes" | "distance_column">;
export function editBody(base_hash: string, reviewer: string, value: string, unit: string | null, meaning: Meaning = {}): RulePatch {
  return { action: "edit", base_hash, reviewer, value: parseValue(value), unit, ...meaning };
}
export const rejectBody = (base_hash: string, reviewer: string, reason: string): RulePatch => ({ action: "reject", base_hash, reviewer, reason });
/** Body of POST /rules/commit. */
/** Body of POST /rules/commit; approvePending (team lead 2026-11-23) approves the untouched rules by default, marked as such. */
export const commitBody = (version: string, note: string, reviewer: string, base_hash: string, approvePending = false): CommitRequest => ({
  version,
  note,
  reviewer,
  base_hash,
  approve_pending: approvePending,
});

const semver = (v: string): number[] | null => {
  const m = /^(\d+)\.(\d+)\.(\d+)$/.exec(v);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
};

/** Lead decision 2026-11-08: propose the next MINOR of the highest committed version; 1.0.0 when none is committed. */
export function nextMinor(versions: Array<{ version: string }>): string {
  let top: number[] | null = null;
  for (const v of versions) {
    const s = semver(v.version);
    if (s && (!top || s[0] > top[0] || (s[0] === top[0] && (s[1] > top[1] || (s[1] === top[1] && s[2] > top[2]))))) top = s;
  }
  return top ? `${top[0]}.${top[1] + 1}.0` : "1.0.0";
}

/** An edited value as the Rule value type (bool | int | float | str | null): the API checks it against the field (422 wrong_type). */
export function parseValue(text: string): boolean | number | string | null {
  const t = text.trim();
  if (t === "") return null;
  if (t === "true" || t === "false") return t === "true";
  if (/^-?\d+(\.\d+)?$/.test(t)) {
    const n = Number(t);
    if (Number.isFinite(n)) return n;
  }
  return text;
}

/** The W3d radio list as drawn; the reason sent is the chosen label, or the note for the last one. */
export const REJECT_REASONS = ["Not in the bill (quote not found)", "Wrong value", "Wrong scope", "Duplicate of another rule", "Other (write a note)"] as const;
export const OTHER = REJECT_REASONS[4];
export function rejectReason(choice: string | null, note: string): string | null {
  if (!choice) return null;
  if (choice !== OTHER) return choice;
  const t = note.trim();
  return t.length >= 1 && t.length <= 500 ? note : null;
}

/** A 422's items split by request field ("body.note: ..." goes to note); everything else under "_". */
export function fieldErrors(error: unknown): Record<string, string[]> & { _: string[] } {
  const out: Record<string, string[]> & { _: string[] } = { _: [] };
  if (!(error instanceof ApiError)) return out;
  for (const item of error.items) {
    const m = /^body\.(\w+): (.*)$/.exec(item);
    if (m) (out[m[1]] ??= []).push(m[2]);
    else out._.push(item);
  }
  return out;
}

/** The rule ids a 409 rules_pending names in its items, in draft order. */
export function pendingRuleIds(items: string[], ruleIds: string[]): string[] {
  return ruleIds.filter((id) => items.some((i) => new RegExp(`(^|[^\\w.-])${id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^\\w.-]|$)`).test(i)));
}

/** DC-3: what the model's own rating is; the queue list carries it as its description (the rating only orders the queue). */
export const QUEUE_ORDER_NOTE = vocabGloss("terms", "confidence");

/** Queue order: pending rules first, the model's own rating lowest first (it only orders the queue), then the rest in draft order. */
export function queueOrder(rules: Rule[]): Rule[] {
  const pending = rules.filter((r) => r.status === "pending").sort((a, b) => a.confidence - b.confidence);
  return [...pending, ...rules.filter((r) => r.status !== "pending")];
}

/** "1.3.0" for a rule value shown on a card: the value and its unit ("none" is not shown). */
export function valueText(rule: Pick<Rule, "value" | "unit">): string {
  const v = rule.value === null ? "none" : String(rule.value);
  return rule.unit && rule.unit !== "none" ? `${v} ${rule.unit}` : v;
}
