// The review by question (team lead 2026-11-29, Figma frame "W3 · Review rules by question v3"): pure functions that group the draft's
// rules under the question that found them, merge rules giving the same value in different places, turn open conflicts into decision
// items (with a Combine suggestion when two values are halves of one sentence), roll a state up per question, list possible gaps and cut
// the bill into one excerpt per cited clause. The lead made it; the page and the sidebar draw what these functions return.
import type { BillLine, CompileLog, DraftView, QuestionList, Rule, RuleOptions } from "../api/workbench";
import { quotePieces } from "./billLines";
import { needsCheck } from "./ScrollReview";
import { valueText } from "./review";

export const OTHER = "no_question_fits";
/** Lines shown above and below a clause's cited lines in its excerpt. */
export const CONTEXT = 3;

export type RuleState = "conflict" | "check" | "dflt" | "ok" | "edit" | "rej";
export type QuestionState = "decide" | "lookover" | "done" | "missing";
export type Step = "decide" | "lookover" | "missing" | "other";

export type QInfo = {
  id: string;
  dimension: string;
  ask: string;
  fields: string[];
  conditions: Array<{ name: string; unit: string; meaning: string }>;
  cites: Array<{ title: string; item: string; locator: string; url: string }>;
};

/** One thing the bill sets, with every rule that gives it this same value (one row of "Final rules"). */
export type Row = { key: string; field: string; rules: Rule[]; state: RuleState; value: string };
/** One open conflict: the rules that disagree and the choices offered. */
export type Choice = { id: string; label: string; detail: string; keep: string[]; drop: string[]; combine?: { rule: string; value: number; unit: string }; suggested?: boolean };
/** "review" (fix round 1, 2026-11-30): one rule the compiler flagged NEEDS REVIEW waits for a person. The generated RuleConflict type
 *  lists only "values" and "readers" until the API types are regenerated, so kindOf reads the field as a plain string. */
export type ConflictKind = "values" | "readers" | "review";
export const kindOf = (c: { kind?: string | null }): ConflictKind => (c.kind === "readers" || c.kind === "review" ? c.kind : "values");
export type ConflictItem = { key: string; field: string; section: string | null; rules: Rule[]; kind: ConflictKind; choices: Choice[]; reasons: string[] };
/** A conflict a question shows because one of its rules is in it, decided in another question (owner) so every count adds up once. */
export type Elsewhere = { item: ConflictItem; owner: string; ownerName: string };
export type Excerpt = { clause: string; from: number; to: number; first: number; last: number; rules: Rule[] };
export type Mark = { text: string; ids: string[] };

export type QuestionView = {
  info: QInfo;
  rules: Rule[];
  conflicts: ConflictItem[];
  elsewhere: Elsewhere[];
  rows: Row[];
  state: QuestionState;
  step: Step;
  counts: Record<RuleState, number>;
  feeds: boolean;
  gaps: string[];
  clauses: number;
};

/** A rule's state in the one legend: an open conflict, a missing number, untouched, approved, edited or rejected. */
export function ruleState(r: Rule, held: Set<string>): RuleState {
  if (r.status === "rejected") return "rej";
  if (r.status === "edited") return "edit";
  if (r.status === "approved") return "ok";
  if (held.has(r.id)) return "conflict";
  if (needsCheck(r)) return "check";
  return "dflt";
}

const plainField = (f: string): string => f.replace(/_/g, " ");
/** One NEEDS REVIEW reason of the compiler in plain words (the known shapes); any other reason is kept as written. */
function plainReason(raw: string): string {
  const t = raw.trim();
  let m = /^the engine reads ([\w.]+): a person must approve it$/.exec(t);
  if (m) return `The model reads ${plainField(m[1])} directly, so a person must approve it.`;
  m = /^polarity: ([\w.]+) is (True|False) but the quote says (.*?)(?: wording)?$/.exec(t);
  if (m) return `The value may be backwards: ${plainField(m[1])} is ${m[2]} (${m[2] === "False" ? "no" : "yes"}) but the quote says ${m[3]}.`;
  m = /^narrow scope: check before approve \((.*)\)$/.exec(t);
  if (m) return `It applies to a narrow group only (${m[1]}): check the scope before you approve.`;
  if (/^yes\/no rule: check the value against the bill words$/.test(t)) return "A yes or no rule: check the value against the bill words.";
  const out = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(out) ? out : `${out}.`;
}
/** Why the compiler holds a rule for a person: the reasons after "NEEDS REVIEW:" in its note, in plain words; none for other rules. */
export function reviewReasons(note: string | null | undefined): string[] {
  const part = (note ?? "").split("; ").find((p) => p.startsWith("NEEDS REVIEW:"));
  if (!part) return [];
  return part.slice("NEEDS REVIEW:".length).split(" / ").map((x) => x.trim()).filter(Boolean).map(plainReason);
}

const SECTION = /\b(\d{1,4}\.\d{2,6})/;
/** The statute section a clause cites ("Section 1, 125.01055(7)(d)1." gives "125.01055"); null for a clause with none. */
export function sectionOf(clause: string | undefined | null): string | null {
  return SECTION.exec(clause ?? "")?.[1] ?? null;
}
/** The clause without its bill section prefix ("Section 1, 125.01055(7)(a)" reads "125.01055(7)(a)"). */
export const shortClause = (clause: string): string => clause.replace(/^Section \d+[A-Z]?,\s*/, "");

/** The questions the page knows: the cited list (topics) plus the log's own and custom questions, and the catch-all. */
export function questionInfos(list: QuestionList | null, log: CompileLog | null): Map<string, QInfo> {
  const out = new Map<string, QInfo>();
  for (const t of list?.topics ?? [])
    for (const q of t.questions) out.set(q.id, { id: q.id, dimension: q.dimension, ask: q.ask, fields: q.fields, conditions: q.conditions ?? [], cites: q.cites });
  for (const q of log?.questions ?? []) if (!out.has(q.id)) out.set(q.id, { id: q.id, dimension: q.dimension, ask: "", fields: [], conditions: [], cites: [] });
  out.set(OTHER, { id: OTHER, dimension: "Other rules (no question fits)", ask: list?.catch_all ?? "", fields: [], conditions: [], cites: [] });
  return out;
}

const words = (s: string): Set<string> => new Set(s.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 2).map((w) => w.replace(/s$/, "")));

/** The question a rule belongs to: the one recorded on it (drafts from 2026-11-29 on), else the question naming its field or side
 *  condition, else (older drafts) the question that found rules in the rule's piece (the compile log's coverage table), picking the one
 *  whose words the field shares most, else the catch-all. */
export function questionOf(r: Rule, byField: Map<string, string>, known: Map<string, QInfo>, table?: Record<string, Record<string, string>>): string {
  if (r.question && known.has(r.question)) return r.question;
  const direct = byField.get(r.field);
  if (direct) return direct;
  const row = table?.[r.citation?.clause ?? ""];
  if (!row) return OTHER;
  const found = Object.entries(row).filter(([q, st]) => st === "rules" && q !== OTHER && known.has(q)).map(([q]) => q);
  if (found.length === 1) return found[0];
  const fw = words(r.field);
  let best: string | null = null;
  let score = 0;
  for (const q of found) {
    const info = known.get(q)!;
    const qw = words(`${q} ${info.dimension} ${[...info.fields, ...info.conditions.map((c) => c.name)].join(" ")}`);
    const n = [...fw].filter((w) => qw.has(w)).length;
    if (n > score) [best, score] = [q, n];
  }
  return best ?? OTHER;
}

function fieldIndex(infos: Map<string, QInfo>): Map<string, string> {
  const by = new Map<string, string>();
  for (const q of infos.values()) for (const f of [...q.fields, ...q.conditions.map((c) => c.name)]) if (!by.has(f)) by.set(f, q.id);
  return by;
}

const sameKey = (r: Rule): string => JSON.stringify([r.field, r.op ?? "set", r.value, r.unit, r.narrowing ?? null, r.reference ?? null]);
const lineOf = (r: Rule): number => r.citation?.line_start ?? Number.MAX_SAFE_INTEGER;
const byLine = (a: Rule, b: Rule): number => lineOf(a) - lineOf(b) || a.id.localeCompare(b.id, "en", { numeric: true });

/** The state a group of rules shows: the most urgent one among them. */
export function rollup(states: RuleState[]): RuleState {
  for (const s of ["conflict", "check", "dflt", "edit", "ok"] as const) if (states.includes(s)) return s;
  return "rej";
}

const opWords = (r: Rule): string => {
  const op = r.op ?? "set";
  if (op === "reference") return r.value == null ? "the highest the local code allows" : `the highest the local code allows, or ${valueText(r)} if higher`;
  if (op === "scale_of_reference") return `${String(r.value)} times the highest the local code allows`;
  if (op === "at_least") return `at least ${valueText(r)}`;
  if (op === "at_most") return `at most ${valueText(r)}`;
  return r.value === null ? "no number (a principle)" : valueText(r);
};
export { opWords };

/** The choices for one open conflict. Two rules of one clause where one reads "the highest allowed" (no number) and the other gives a
 *  number are halves of one sentence ("... or 3 stories, whichever is higher"), so Combine comes first and is marked suggested. */
export function choicesFor(rules: Rule[], kind: ConflictKind): Choice[] {
  const ids = rules.map((r) => r.id);
  if (kind === "review" && rules.length === 1) {
    const r = rules[0];
    return [
      { id: `keep-${r.id}`, label: `Approve ${r.id}: ${opWords(r)}`, detail: "You read the quote and the value is right.", keep: [r.id], drop: [] },
      { id: `drop-${r.id}`, label: `Reject ${r.id}`, detail: "The bill does not set this. To fix a wrong value, use Edit by hand.", keep: [], drop: [r.id] },
    ];
  }
  if (kind === "readers" || rules.length === 1) {
    const r = rules[0];
    return [
      { id: `keep-${r.id}`, label: `Keep ${r.id}: ${opWords(r)}`, detail: "Only one AI reader found it; keep it if the quote says so.", keep: [r.id], drop: [] },
      { id: `drop-${r.id}`, label: `Reject ${r.id}`, detail: "The bill does not set this.", keep: [], drop: [r.id] },
    ];
  }
  const out: Choice[] = [];
  const ref = rules.find((r) => r.op === "reference" && r.value == null);
  const num = rules.find((r) => r !== ref && typeof r.value === "number" && (r.op === "at_least" || r.op === "set"));
  if (ref && num && rules.length === 2 && ref.citation?.clause === num.citation?.clause) {
    out.push({
      id: "combine",
      label: `Combine ${ref.id} + ${num.id}: the highest the local code allows, or ${valueText(num)}, whichever is higher`,
      detail: "Both quotes come from one clause: one rule with a floor.",
      keep: [],
      drop: [num.id],
      combine: { rule: ref.id, value: num.value as number, unit: num.unit },
      suggested: true,
    });
  }
  for (const r of rules) {
    // Keep one rejects every other rule; say which, and warn when they come from other clauses (they may be different cases).
    const drop = rules.filter((x) => x !== r);
    const other = drop.some((x) => (x.citation?.clause ?? "") !== (r.citation?.clause ?? ""));
    const quote = r.evidence_quote ? `“${r.evidence_quote}”` : "No quote from the bill.";
    const rejects = `Rejects ${drop.map((x) => x.id).join(", ")}${other ? `, from ${drop.length === 1 ? "another clause" : "other clauses"}: they may apply to different cases` : ""}.`;
    out.push({ id: `only-${r.id}`, label: `Keep ${r.id} only: ${opWords(r)}`, detail: `${quote} ${rejects}`, keep: [r.id], drop: drop.map((x) => x.id) });
  }
  out.push({ id: "all", label: rules.length > 2 ? `Keep all ${rules.length} (they apply to different cases)` : "Keep both (they apply to different cases)", detail: "Use only if the bill means different cases.", keep: ids, drop: [] });
  return out;
}

type Group = { ids: Set<string>; field: string; section: string | null; kinds: Set<string> };

/** The open decisions of the draft: open conflicts that share a rule are one decision (a value conflict and a readers conflict on the
 *  same rule). The review page, its sidebar and the commit gate all count these, so every number on the page agrees. */
export function conflictGroups(draft: DraftView): Group[] {
  const groups: Group[] = [];
  for (const c of (draft.conflicts ?? []).filter((x) => !x.resolved)) {
    const hits = groups.filter((g) => c.rule_ids.some((id) => g.ids.has(id)));
    const into: Group = hits[0] ?? { ids: new Set(), field: c.field, section: c.section ?? null, kinds: new Set() };
    for (const other of hits.slice(1)) {
      other.ids.forEach((id) => into.ids.add(id));
      other.kinds.forEach((k) => into.kinds.add(k));
      groups.splice(groups.indexOf(other), 1);
    }
    c.rule_ids.forEach((id) => into.ids.add(id));
    into.kinds.add(kindOf(c));
    if (!hits.length) groups.push(into);
  }
  return groups;
}

/** How many decisions the reviewer must make before commit: one per open conflict group, one per rule that needs a check. */
export function decisionCount(draft: DraftView): { conflicts: number; checks: number; total: number } {
  const groups = conflictGroups(draft);
  const held = new Set(groups.flatMap((g) => [...g.ids]));
  const checks = draft.rules_file.rules.filter((r) => ruleState(r, held) === "check").length;
  return { conflicts: groups.length, checks, total: groups.length + checks };
}

function itemOf(g: Group, byId: Map<string, Rule>): ConflictItem {
  const of = [...g.ids].map((id) => byId.get(id)).filter((r): r is Rule => !!r).sort(byLine);
  const kind: ConflictKind = g.kinds.has("values") && of.length > 1 ? "values" : g.kinds.has("readers") ? "readers" : "review";
  const reasons = [...new Set(of.flatMap((r) => reviewReasons(r.note)))];
  return { key: `${g.section}|${g.field}|${[...g.ids].sort().join(",")}`, field: g.field, section: g.section, rules: of, kind, choices: choicesFor(of, kind), reasons };
}

/** Sections the bill writes twice (a county section and its city twin): pairs sharing at least 3 fields and half of their fields. */
export function twinSections(rules: Rule[]): Array<[string, string]> {
  const fields = new Map<string, Set<string>>();
  for (const r of rules) {
    const s = sectionOf(r.citation?.clause);
    if (s) fields.set(s, (fields.get(s) ?? new Set()).add(r.field));
  }
  const secs = [...fields.keys()].sort();
  const out: Array<[string, string]> = [];
  for (let i = 0; i < secs.length; i++)
    for (let j = i + 1; j < secs.length; j++) {
      const a = fields.get(secs[i])!;
      const b = fields.get(secs[j])!;
      const both = [...a].filter((f) => b.has(f)).length;
      if (both >= 3 && both / Math.min(a.size, b.size) >= 0.5) out.push([secs[i], secs[j]]);
    }
  return out;
}

/** Possible gaps of one question: a field found in one twin section but not the other, and a model input of the question not found. */
export function gapsOf(info: QInfo, rules: Rule[], twins: Array<[string, string]>, options: RuleOptions | null): string[] {
  const out: string[] = [];
  for (const [a, b] of twins) {
    const inA = new Set(rules.filter((r) => sectionOf(r.citation?.clause) === a).map((r) => r.field));
    const inB = new Set(rules.filter((r) => sectionOf(r.citation?.clause) === b).map((r) => r.field));
    if (!inA.size && !inB.size) continue;
    for (const f of inA) if (!inB.has(f)) out.push(`${f} was found in ${a} but not in its twin section ${b}: read ${b}.`);
    for (const f of inB) if (!inA.has(f)) out.push(`${f} was found in ${b} but not in its twin section ${a}: read ${a}.`);
  }
  const found = new Set(rules.map((r) => r.field));
  for (const f of info.fields) {
    if (found.has(f)) continue;
    const d = options?.fields.find((o) => o.name === f)?.description;
    if (rules.length) out.push(`Model input ${f}${d ? ` ("${d}")` : ""} was not found for this question.`);
  }
  return out;
}

const STATE_KEYS: RuleState[] = ["conflict", "check", "dflt", "ok", "edit", "rej"];

/** Every question with its rules, decisions, rows, state, gaps; in the order to work: decide, look over, missing, other. */
export function buildQuestions(draft: DraftView, list: QuestionList | null, log: CompileLog | null, options: RuleOptions | null): QuestionView[] {
  const infos = questionInfos(list, log);
  const byField = fieldIndex(infos);
  const held = new Set((draft.conflicts ?? []).filter((c) => !c.resolved).flatMap((c) => c.rule_ids));
  const consumed = new Set((options?.fields ?? []).map((f) => f.name));
  const notUsed = new Set(draft.not_consumed ?? []);
  const all = draft.rules_file.rules;
  const twins = twinSections(all);
  const grouped = new Map<string, Rule[]>();
  const qOf = new Map<string, string>();
  for (const r of all) {
    const q = questionOf(r, byField, infos, log?.coverage_table as Record<string, Record<string, string>> | undefined);
    grouped.set(q, [...(grouped.get(q) ?? []), r]);
    qOf.set(r.id, q);
  }
  // Each decision belongs to exactly one question (the one of its first rule in the bill), so the decisions add up across questions.
  const byId = new Map(all.map((r) => [r.id, r]));
  const owned = new Map<string, ConflictItem[]>();
  const away = new Map<string, Elsewhere[]>();
  for (const g of conflictGroups(draft)) {
    const item = itemOf(g, byId);
    const owner = item.rules[0] ? (qOf.get(item.rules[0].id) ?? OTHER) : OTHER;
    owned.set(owner, [...(owned.get(owner) ?? []), item]);
    // The other questions holding one of its rules point to the owner (BUG-25: every conflict shown has its control or a link).
    for (const q of new Set(item.rules.map((r) => qOf.get(r.id) ?? OTHER)))
      if (q !== owner) away.set(q, [...(away.get(q) ?? []), { item, owner, ownerName: infos.get(owner)?.dimension ?? owner }]);
  }
  const out: QuestionView[] = [];
  for (const info of infos.values()) {
    const rules = (grouped.get(info.id) ?? []).sort(byLine);
    const conflicts = owned.get(info.id) ?? [];
    const inConflict = new Set(conflicts.flatMap((c) => c.rules.map((r) => r.id)));
    const rowMap = new Map<string, Rule[]>();
    // A rejected rule gets its own row: never merged into (or approved with) the row of a live rule with the same value (BUG-23).
    const rowKey = (r: Rule): string => (r.status === "rejected" ? `${sameKey(r)}|rej` : sameKey(r));
    for (const r of rules) if (!inConflict.has(r.id)) rowMap.set(rowKey(r), [...(rowMap.get(rowKey(r)) ?? []), r]);
    const rows: Row[] = [...rowMap.entries()].map(([key, rs]) => ({ key, field: rs[0].field, rules: rs, state: rollup(rs.map((r) => ruleState(r, held))), value: opWords(rs[0]) }));
    const counts = Object.fromEntries(STATE_KEYS.map((k) => [k, 0])) as Record<RuleState, number>;
    for (const r of rules) counts[ruleState(r, held)] += 1;
    // Only the decisions this question owns make it "decide"; a rule in a conflict owned elsewhere leaves it to look over.
    const state: QuestionState = !rules.length ? "missing" : conflicts.length || counts.check ? "decide" : counts.dflt || counts.conflict ? "lookover" : "done";
    // Any question with a decision is worked in step 1, the catch-all too, so step 1 holds every decision the commit gate counts.
    const step: Step = state === "decide" ? "decide" : info.id === OTHER ? "other" : state === "missing" ? "missing" : "lookover";
    const feeds = rules.some((r) => consumed.has(r.field) && !notUsed.has(r.field)) || (!rules.length && info.fields.length > 0);
    const clauses = new Set(rules.map((r) => r.citation?.clause ?? "")).size;
    if (info.id === OTHER && !rules.length) continue;
    out.push({ info, rules, conflicts, elsewhere: away.get(info.id) ?? [], rows, state, step, counts, feeds, gaps: gapsOf(info, rules, twins, options), clauses });
  }
  const order: Record<Step, number> = { decide: 0, lookover: 1, missing: 2, other: 3 };
  return out.sort((a, b) => order[a.step] - order[b.step] || Number(b.feeds) - Number(a.feeds) || b.rules.length - a.rules.length);
}

/** The questions in the order of an earlier build (ids), so numbers and order stay put after a decision (BUG-23); a question not in it
 *  goes last in its new order. prev null: the order as built. */
export function stableOrder(qs: QuestionView[], prev: string[] | null): QuestionView[] {
  if (!prev) return qs;
  const at = new Map(prev.map((id, i) => [id, i]));
  const now = new Map(qs.map((q, i) => [q.info.id, prev.length + i]));
  const pos = (q: QuestionView): number => at.get(q.info.id) ?? now.get(q.info.id)!;
  return [...qs].sort((a, b) => pos(a) - pos(b));
}

/** One excerpt per cited clause of the question: its lines with CONTEXT lines around them, in bill order; clauses with no lines last. */
export function excerptsOf(rules: Rule[], lines: BillLine[] | undefined): Excerpt[] {
  const by = new Map<string, Rule[]>();
  for (const r of rules) {
    const c = r.citation?.clause ?? "no clause";
    by.set(c, [...(by.get(c) ?? []), r]);
  }
  const max = lines?.length ? lines[lines.length - 1].number : 0;
  const out: Excerpt[] = [];
  for (const [clause, rs] of by) {
    const from = Math.min(...rs.map((r) => r.citation?.line_start ?? Number.MAX_SAFE_INTEGER));
    const to = Math.max(...rs.map((r) => r.citation?.line_end ?? r.citation?.line_start ?? 0));
    const ok = Number.isFinite(from) && from !== Number.MAX_SAFE_INTEGER && to >= from;
    out.push({ clause, from: ok ? from : 0, to: ok ? to : 0, first: ok ? Math.max(1, from - CONTEXT) : 0, last: ok ? Math.min(max || to + CONTEXT, to + CONTEXT) : 0, rules: rs.sort(byLine) });
  }
  return out.sort((a, b) => (a.from || Number.MAX_SAFE_INTEGER) - (b.from || Number.MAX_SAFE_INTEGER));
}

/** One excerpt line cut into pieces, each piece naming the rules whose quote covers it (none for plain text). */
export function excerptMarks(ex: Excerpt, lines: BillLine[]): Map<number, Mark[]> {
  const cover = new Map<number, Array<Set<string>>>();
  const shown = lines.filter((l) => l.number >= ex.first && l.number <= ex.last);
  for (const l of shown) cover.set(l.number, Array.from({ length: l.text.length }, () => new Set<string>()));
  for (const r of ex.rules) {
    if (!r.evidence_quote || !r.citation?.line_start) continue;
    const pieces = quotePieces(lines, r.citation.line_start, r.citation.line_end ?? r.citation.line_start, r.evidence_quote);
    for (const [n, ps] of pieces) {
      const sets = cover.get(n);
      if (!sets) continue;
      let at = 0;
      for (const p of ps) {
        if (p.mark) for (let i = at; i < at + p.text.length && i < sets.length; i++) sets[i].add(r.id);
        at += p.text.length;
      }
    }
  }
  const out = new Map<number, Mark[]>();
  for (const l of shown) {
    const sets = cover.get(l.number)!;
    const marks: Mark[] = [];
    let i = 0;
    while (i < l.text.length) {
      const key = [...sets[i]].sort().join(",");
      let j = i + 1;
      while (j < l.text.length && [...sets[j]].sort().join(",") === key) j++;
      marks.push({ text: l.text.slice(i, j), ids: key ? key.split(",") : [] });
      i = j;
    }
    out.set(l.number, marks.length ? marks : [{ text: l.text, ids: [] }]);
  }
  return out;
}
