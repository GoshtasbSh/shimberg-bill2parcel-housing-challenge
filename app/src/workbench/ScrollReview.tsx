// The live review screen (team lead live check 2026-11-23): the whole bill and every drafted rule side by side, read by scrolling. Each
// rule is approved by default unless the reviewer edits or rejects it, so a card offers only Edit and Reject (Restore after a reject);
// a rule whose number is not in its quote (plan step 5, audit 2026-11-24) is held for the reviewer and also offers Approve.
// Scrolling the rules makes the card at the top current and moves the bill pane (its own scroll box, never the one being scrolled) to
// that rule's lines with the quote marked; a rule tag in the bill brings its card up. Keys: J or Down next, K or Up previous, E edit,
// R reject. The figma-mode W3/M8 frames keep the earlier one-rule layout; this file draws only the live page.
// Team lead 2026-11-29: four tabs on top (Conflicts, Rules found in the bill, Approved, Rejected). Conflicts is the first tab and
// uses the same bill-and-cards layout; leaving it while a conflict is open asks first, with the reasons.
import { cloneElement, isValidElement, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { DraftView, Rule } from "../api/workbench";
import { BillReader } from "./BillReader";
import { decisionCount, kindOf, reviewReasons } from "./byQuestion";
import { Modal } from "./Modal";
import { valueText } from "./review";

export type Act = "edit" | "reject";
export type Filter = "conflicts" | "all" | "approved" | "rejected";
type Conflict = DraftView["conflicts"][number];

/** The ids of the rules in a conflict nobody has decided yet: never approved by default. */
export function openConflictIds(conflicts: Conflict[]): Set<string> {
  return new Set(conflicts.filter((c) => !c.resolved).flatMap((c) => c.rule_ids));
}

/** Approved: by the reviewer, edited, or untouched (approved by default) unless a conflict or a missing number holds it. */
export function isApproved(rule: Rule, held: Set<string>): boolean {
  if (rule.status === "approved" || rule.status === "edited") return true;
  return rule.status === "pending" && !needsCheck(rule) && !held.has(rule.id);
}

/** The rules a review tab shows, in the order given (the Conflicts tab draws its own groups). */
export function reviewFilter(all: Rule[], filter: Filter, held: Set<string>): Rule[] {
  if (filter === "approved") return all.filter((r) => isApproved(r, held));
  if (filter === "rejected") return all.filter((r) => r.status === "rejected");
  if (filter === "conflicts") return all.filter((r) => held.has(r.id) || needsCheck(r));
  return all;
}

/** Rules in the order they appear in the bill (cited line, then id); a rule without lines goes last. */
export function billOrder(rules: Rule[]): Rule[] {
  const at = (r: Rule): number => r.citation?.line_start ?? Number.MAX_SAFE_INTEGER;
  return [...rules].sort((a, b) => at(a) - at(b) || a.id.localeCompare(b.id, "en", { numeric: true }));
}

/** A field id in words: "affordability_term_years" reads "Affordability term years". */
export function fieldWords(field: string): string {
  const w = field.replace(/_/g, " ").trim();
  return w ? w[0].toUpperCase() + w.slice(1) : field;
}

/** A pending rule whose number the code could not find in its quote (a number code converted from the stated unit does not count).
 *  Plan step 5: it is never approved by default, so the reviewer approves, edits or rejects it. */
export function needsCheck(rule: Rule): boolean {
  const note = rule.note ?? "";
  return rule.status === "pending" && note.includes("value_not_in_quote") && !note.includes("converted by code");
}

/** The card's chips for what the code could not fully check. */
export function chips(rule: Rule): string[] {
  const note = rule.note ?? "";
  const out: string[] = [];
  if (note.includes("value_not_in_quote")) out.push(note.includes("converted by code") ? "Value converted: check it" : "Number not in the quote");
  if (note.includes("quote_from_parent")) out.push("Quote from the lead-in above");
  return out;
}

/** What the card says about the rule's state; pending reads "Approved by default" unless the rule needs the reviewer. */
export function statusWords(rule: Rule, inConflict = false): string {
  if (inConflict && rule.status === "pending") return "Conflict: needs your decision";
  if (needsCheck(rule)) return "Needs your check: the number is not in the quote";
  if (rule.status === "pending") return "Approved by default";
  if (rule.status === "approved") return (rule.note ?? "").includes("approved by default") ? "Approved by default" : "Approved";
  if (rule.status === "edited") return "Edited";
  const why = /reviewer rejected: ([^;]+)/.exec(rule.note ?? "")?.[1] ?? /rejected: ([^;]+)/.exec(rule.note ?? "")?.[1];
  return why ? `Rejected: ${why.trim()}` : "Rejected";
}

const reduced = (): boolean => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** What each tab holds, said under the tabs. */
const TAB_HELP: Record<Filter, string> = {
  conflicts:
    "Check these first. Each group is one thing the bill sets (a field in one section) where the AI found different values, or where only one of two AI readers found the rule. They are never approved by default: keep one value, keep all, edit or reject. The rules cannot be committed until every conflict is decided.",
  all: "Every rule the AI drew from the bill. A rule is one value (a number, a yes or no, or a list) from one clause. The AI asks each question of every piece of the bill, so one question can give rules in many clauses: that is why there are more rules than questions.",
  approved: "Rules that go into the model: approved or edited by you, or approved by default because you took no action. An edited rule counts as approved with your value.",
  rejected: "Rules you rejected. The model does not use them. Restore brings one back.",
};

type Props = {
  projectId: string;
  bill: string;
  draft: DraftView;
  canAct: boolean;
  busy: boolean;
  whyId: string;
  reviewerField: React.ReactNode;
  commit: React.ReactNode;
  notice: React.ReactNode;
  onAct: (ruleId: string, act: Act) => void;
  /** Approve one rule (Restore after a reject, Approve on a held rule). */
  onRestore: (ruleId: string) => void;
  /** A conflict decision: approve the first ids, reject the second ones, in that order. */
  onDecide?: (approve: string[], reject: string[]) => void;
  /** The phone page has no other heading, so there the title is the page's h1; the desktop shell already gives one. */
  pageHeading?: boolean;
  /** Bring this rule up in the panes; n changes on every request, so the same rule can repeat. */
  show?: { id: string; n: number } | null;
};

type CardProps = {
  r: Rule;
  on: boolean;
  uses: boolean;
  inConflict: boolean;
  off: boolean;
  why: string | undefined;
  onPick: () => void;
  onAct: Props["onAct"];
  onRestore: Props["onRestore"];
  /** Extra first buttons (a conflict's Keep this value). */
  lead?: React.ReactNode;
};

function Card({ r, on, uses, inConflict, off, why, onPick, onAct, onRestore, lead }: CardProps): React.JSX.Element {
  const flags = r.note ?? "";
  const held = inConflict || needsCheck(r);
  return (
    <article
      data-rule={r.id}
      tabIndex={-1}
      className={`wrv-card ${r.status}${inConflict && r.status === "pending" ? " conflict" : ""}${on ? " on" : ""}`}
      aria-current={on ? "true" : undefined}
      aria-label={`${r.id} ${fieldWords(r.field)}`}
      onClick={onPick}
    >
      <header className="wrv-head">
        <span className="wrv-id">{r.id}</span>
        <span className="wrv-field">{fieldWords(r.field)}</span>
        <span className="wrv-value">{r.value === null ? "No number (a principle)" : valueText(r)}</span>
      </header>
      <p className="wrv-quote">
        <span className="wrv-sec">§ {r.citation?.clause ?? "no clause"}</span>
        {r.evidence_quote ? <q>{r.evidence_quote}</q> : <em>No quote from the bill</em>}
      </p>
      <p className="wrv-chips">
        <span className={`wrv-chip ${uses ? "use" : "nouse"}`}>{uses ? "Changes the numbers" : "Not used by the model"}</span>
        {chips(r).map((c) => <span key={c} className="wrv-chip warn">{c}</span>)}
        {flags.includes("quote_not_found") ? <span className="wrv-chip bad">Quote not found</span> : null}
      </p>
      <footer className="wrv-foot">
        <span className={`wrv-status ${r.status}${inConflict && r.status === "pending" ? " conflict" : ""}`}>{statusWords(r, inConflict)}</span>
        {r.status === "rejected" ? (
          <button type="button" className="wrv-btn" disabled={off} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onRestore(r.id); }} aria-label={`Restore ${r.id}`}>Restore</button>
        ) : (
          <>
            {lead}
            {held && r.status === "pending" && !lead ? (
              <button type="button" className="wrv-btn" disabled={off} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onRestore(r.id); }} aria-label={`Approve ${r.id}`}>Approve</button>
            ) : null}
            <button type="button" className="wrv-btn" disabled={off} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onAct(r.id, "edit"); }} aria-label={`Edit ${r.id}`}>Edit</button>
            <button type="button" className="wrv-btn bad" disabled={off} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onAct(r.id, "reject"); }} aria-label={`Reject ${r.id}`}>Reject</button>
          </>
        )}
      </footer>
    </article>
  );
}

/** One conflict as a group of rule cards, decided in place. */
function ConflictGroup({ c, of, card, off, why, onDecide }: { c: Conflict; of: Rule[]; card: (r: Rule, lead?: React.ReactNode) => React.JSX.Element; off: boolean; why: string | undefined; onDecide?: Props["onDecide"] }): React.JSX.Element {
  const headId = useId();
  // Fix round 1 (2026-11-30): "review" is one rule the code holds for a person (a ban's polarity, a value the engine reads, a narrow
  // scope, a yes/no rule); like a readers conflict it is kept or rejected alone, and it shows the reasons in plain words.
  const kind = kindOf(c);
  const readers = kind === "readers";
  const review = kind === "review";
  const single = readers || review;
  const ids = of.map((r) => r.id);
  const reasons = review ? [...new Set(of.flatMap((r) => reviewReasons(r.note)))] : [];
  const where = `${fieldWords(c.field)} in ${c.section ?? "the bill"}`;
  const title = readers ? `${where}: AI readers disagree` : review ? `${where}: needs a person` : `${where}: ${of.length} different values`;
  const say = c.resolved
    ? "Decided by a reviewer."
    : readers
      ? "Only one AI reader found this rule and the tie-breaker did not confirm it. Keep it or reject it."
      : review
        ? "The code holds this rule for a person: it is never approved by default. Read the quote, then approve, edit or reject it."
        : "The bill gives this one thing different values here. Keep the right value (the others are rejected), or keep all if they apply to different cases.";
  const keep = (r: Rule): React.ReactNode =>
    c.resolved || !onDecide ? undefined : (
      <button type="button" className="wrv-btn keep" disabled={off} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onDecide([r.id], single ? [] : ids.filter((x) => x !== r.id)); }}>
        {review ? `Approve this rule (${r.id})` : readers ? `Keep this rule (${r.id})` : `Keep this value (${r.id})`}
      </button>
    );
  return (
    <section role="group" aria-labelledby={headId} className={`wrv-group${c.resolved ? " done" : ""}`}>
      <h3 id={headId} className="wrv-ghead">{title}</h3>
      <p className={`wrv-gsay ${c.resolved ? "ok" : "warn"}`}>{say}</p>
      {reasons.length ? <ul className="wq-reasons" aria-label="Why a person must check it">{reasons.map((x) => <li key={x}>{x}</li>)}</ul> : null}
      {of.map((r) => card(r, keep(r)))}
      {!c.resolved && !single && onDecide && ids.length > 1 ? (
        <button type="button" className="wrv-btn wrv-keepall" disabled={off} aria-describedby={why} onClick={() => onDecide(ids, [])}>
          {ids.length > 2 ? `Keep all ${ids.length} (they apply to different cases)` : "Keep both (they apply to different cases)"}
        </button>
      ) : null}
    </section>
  );
}

export function ScrollReview({ projectId, bill, draft, canAct, busy, whyId, reviewerField, commit, notice, onAct, onRestore, onDecide, pageHeading = false, show = null }: Props): React.JSX.Element {
  const notUsed = useMemo(() => new Set(draft.not_consumed ?? []), [draft.not_consumed]);
  const all = useMemo(() => billOrder(draft.rules_file.rules), [draft.rules_file.rules]);
  const conflicts = useMemo(() => draft.conflicts ?? [], [draft.conflicts]);
  const held = useMemo(() => openConflictIds(conflicts), [conflicts]);
  const byId = useMemo(() => new Map(all.map((r) => [r.id, r])), [all]);
  // Conflict groups: open ones first, each in bill order of its first rule; then the rules held for a missing number.
  const groups = useMemo(() => {
    const at = (c: Conflict): number => Math.min(...c.rule_ids.map((id) => byId.get(id)?.citation?.line_start ?? Number.MAX_SAFE_INTEGER));
    return [...conflicts]
      .map((c) => ({ c, of: billOrder(c.rule_ids.map((id) => byId.get(id)).filter((r): r is Rule => !!r)) }))
      .filter((g) => g.of.length)
      .sort((a, b) => Number(a.c.resolved) - Number(b.c.resolved) || at(a.c) - at(b.c));
  }, [conflicts, byId]);
  const checks = useMemo(() => all.filter(needsCheck), [all]);
  const openCount = conflicts.filter((c) => !c.resolved).length;
  // The same gate as the desktop review page (BUG-23): open decisions refuse the commit, so Commit is disabled and points at the Blocked line.
  const left = useMemo(() => decisionCount(draft), [draft]);
  const blockedId = useId();
  const gated =
    left.total > 0 && isValidElement<{ disabled?: boolean; "aria-describedby"?: string }>(commit)
      ? cloneElement(commit, { disabled: true, "aria-describedby": commit.props["aria-describedby"] ?? blockedId })
      : commit;
  const [filter, setFilter] = useState<Filter>(() => (openCount || checks.length ? "conflicts" : "all"));
  const [ask, setAsk] = useState<Filter | null>(null);
  // The cards in the order they are drawn (a rule in two conflicts is drawn twice; keys move by its first card).
  const shown = useMemo(() => {
    if (filter !== "conflicts") return reviewFilter(all, filter, held);
    const seen = new Set<string>();
    return [...groups.flatMap((g) => g.of), ...checks].filter((r) => (seen.has(r.id) ? false : (seen.add(r.id), true)));
  }, [all, filter, held, groups, checks]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const active = shown.find((r) => r.id === activeId) ?? shown[0] ?? null;
  const list = useRef<HTMLDivElement>(null);
  const frame = useRef(0);

  // The current card: the first one whose bottom is below the list's top edge (plus a little), read once per animation frame.
  const onScroll = useCallback((): void => {
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const box = list.current;
      if (!box) return;
      const top = box.getBoundingClientRect().top + 24;
      for (const el of box.querySelectorAll<HTMLElement>("[data-rule]")) {
        if (el.getBoundingClientRect().bottom > top) {
          setActiveId(el.dataset.rule ?? null);
          return;
        }
      }
    });
  }, []);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const bringUp = useCallback((ruleId: string): void => {
    const el = list.current?.querySelector<HTMLElement>(`[data-rule="${CSS.escape(ruleId)}"]`);
    if (!el || !list.current) return;
    const top = list.current.scrollTop + el.getBoundingClientRect().top - list.current.getBoundingClientRect().top - 8;
    if (typeof list.current.scrollTo === "function") list.current.scrollTo({ top, behavior: reduced() ? "auto" : "smooth" });
    setActiveId(ruleId);
    el.focus({ preventScroll: true });
  }, []);

  // Asked to show a rule: the tab goes to Rules found in the bill (the rule may be hidden), the panes come into view, the rule comes up.
  useEffect(() => {
    if (!show) return;
    setFilter("all");
    const t = window.setTimeout(() => {
      list.current?.closest(".wrv-panes")?.scrollIntoView?.({ behavior: reduced() ? "auto" : "smooth", block: "start" });
      bringUp(show.id);
    }, 0);
    return () => window.clearTimeout(t);
  }, [show, bringUp]);

  // Leaving Conflicts while one is open asks first (team lead 2026-11-29).
  const pick = (f: Filter): void => {
    if (f === filter) return;
    if (filter === "conflicts" && (openCount > 0 || checks.length > 0)) setAsk(f);
    else setFilter(f);
  };
  const go = (f: Filter): void => {
    setAsk(null);
    setActiveId(null);
    setFilter(f);
    list.current?.scrollTo?.({ top: 0 });
  };

  const onKey = (e: React.KeyboardEvent): void => {
    const t = e.target as HTMLElement;
    if (t.closest("input, textarea, select, [role=dialog]") || e.metaKey || e.ctrlKey || e.altKey || !active) return;
    const i = shown.findIndex((r) => r.id === active.id);
    const key = e.key.toLowerCase();
    if (key === "j" || key === "arrowdown") {
      e.preventDefault();
      if (shown[i + 1]) bringUp(shown[i + 1].id);
    } else if (key === "k" || key === "arrowup") {
      e.preventDefault();
      if (shown[i - 1]) bringUp(shown[i - 1].id);
    } else if ((key === "e" || key === "r") && canAct && !busy && active.status !== "rejected") {
      e.preventDefault();
      onAct(active.id, key === "e" ? "edit" : "reject");
    }
  };

  const approved = all.filter((r) => isApproved(r, held)).length;
  const rejected = all.filter((r) => r.status === "rejected").length;
  const counts = {
    byDefault: all.filter((r) => r.status === "pending" && !needsCheck(r) && !held.has(r.id)).length,
    approved: all.filter((r) => r.status === "approved").length,
    edited: all.filter((r) => r.status === "edited").length,
  };
  const why = canAct ? undefined : whyId;
  const off = !canAct || busy;
  const tabs: Array<[Filter, string, string]> = [
    ["conflicts", "Conflicts", String(openCount)],
    ["all", "Rules found in the bill", String(all.length)],
    ["approved", "Approved", String(approved)],
    ["rejected", "Rejected", String(rejected)],
  ];
  const label = (f: Filter): string => tabs.find((t) => t[0] === f)?.[1] ?? f;
  const card = (r: Rule, lead?: React.ReactNode): React.JSX.Element => (
    <Card key={r.id} r={r} on={active?.id === r.id} uses={!notUsed.has(r.field)} inConflict={held.has(r.id)} off={off} why={why} onPick={() => setActiveId(r.id)} onAct={onAct} onRestore={onRestore} lead={lead} />
  );
  const leaveDialog = ask ? (
    <Modal title="Check the conflicts first" onClose={() => setAsk(null)} k={() => undefined} className="wrv-ask">
      <p className="wrv-askp">
        {openCount ? <><strong>{openCount}</strong> {openCount === 1 ? "conflict is" : "conflicts are"} not decided yet</> : null}
        {openCount && checks.length ? " and " : null}
        {checks.length ? <><strong>{checks.length}</strong> {checks.length === 1 ? "rule needs" : "rules need"} your check</> : null}.
      </p>
      <ul className="wrv-askl">
        <li>A conflict is a place where the AI read different values for one thing in one section of the bill, or where only one of two AI readers found the rule. One of them may be wrong.</li>
        <li>These rules are never approved by default, so the rules cannot be committed and the model cannot run until you decide each one.</li>
        <li>A wrong value here changes the result for every parcel it applies to: deciding them first is the fastest way to a correct run.</li>
      </ul>
      <div className="wb-dlgacts">
        <span className="wb-fill" aria-hidden="true" />
        <button type="button" className="btn secondary m" onClick={() => go(ask)}>{`Show ${label(ask)} anyway`}</button>
        <button type="button" className="btn primary m" onClick={() => setAsk(null)}>Stay on Conflicts</button>
      </div>
    </Modal>
  ) : null;

  return (
    <div className="wrv" onKeyDown={onKey}>
      <section className="wrv-bar" aria-label="Review rules">
        <div className="wrv-sum">
          {pageHeading ? <h1 className="wrv-title" tabIndex={-1}>Review rules</h1> : <h2 className="wrv-title">Review rules</h2>}
          <p className="wrv-counts" role="status">
            <span className={openCount ? "warn" : undefined}><strong>{openCount}</strong> {openCount === 1 ? "conflict" : "conflicts"} to decide</span>
            {checks.length ? <span><strong>{checks.length}</strong> need your check</span> : null}
            <span><strong>{counts.byDefault}</strong> approved by default</span>
            <span><strong>{counts.approved}</strong> approved</span>
            <span><strong>{counts.edited}</strong> edited</span>
            <span><strong>{rejected}</strong> rejected</span>
          </p>
          <p className="wrv-help">Decide the conflicts first. Every other rule is approved unless you edit or reject it. Keys: J or K to move, E to edit, R to reject.</p>
        </div>
        <div className="wrv-who">{reviewerField}</div>
        <div className="wrv-commit">
          {gated}
          {left.total ? <p className="wq-blocked" id={blockedId}>{`Blocked: ${left.total} ${left.total === 1 ? "decision" : "decisions"} left (${left.conflicts} ${left.conflicts === 1 ? "conflict" : "conflicts"}, ${left.checks} ${left.checks === 1 ? "check" : "checks"})`}</p> : null}
        </div>
        {notice}
      </section>
      <div className="wrv-tabs" role="tablist" aria-label="Rules to show">
        {tabs.map(([f, name, n]) => (
          <button key={f} type="button" role="tab" id={`wrv-tab-${f}`} aria-selected={filter === f} aria-controls="wrv-panel" className={`wrv-tab ${f}${f === "conflicts" && openCount ? " hot" : ""}`} onClick={() => pick(f)}>
            <span>{name}</span>
            <strong>{n}</strong>
          </button>
        ))}
      </div>
      <p className="wrv-tabhelp">{TAB_HELP[filter]}</p>
      <div className="wrv-panes" id="wrv-panel" role="tabpanel" aria-labelledby={`wrv-tab-${filter}`}>
        <div className="wrv-bill">
          <BillReader projectId={projectId} rules={all} rule={active} bill={bill} onFocus={bringUp} smooth />
        </div>
        <div className="wrv-rules">
          <div className="wrv-list" ref={list} onScroll={onScroll} tabIndex={0} aria-label={filter === "conflicts" ? "Conflicts, in bill order" : "Rules, in bill order"}>
            {filter === "conflicts" ? (
              <>
                {groups.map((g) => <ConflictGroup key={`${g.c.kind}|${g.c.section}|${g.c.field}|${g.c.rule_ids.join(",")}`} c={g.c} of={g.of} card={card} off={off} why={why} onDecide={onDecide} />)}
                {checks.length ? (
                  <section role="group" aria-label="Needs your check" className="wrv-group">
                    <h3 className="wrv-ghead">Needs your check: the number is not in the quote</h3>
                    <p className="wrv-gsay warn">The code could not find this rule's number in its quote. Approve it, edit it or reject it.</p>
                    {checks.map((r) => card(r))}
                  </section>
                ) : null}
                {!groups.length && !checks.length ? <p className="wrv-empty">No conflict: the AI found one value for each thing the bill sets.</p> : null}
              </>
            ) : (
              <>
                {shown.map((r) => card(r))}
                {shown.length === 0 ? <p className="wrv-empty">No rule in this view.</p> : null}
              </>
            )}
          </div>
        </div>
      </div>
      {leaveDialog}
    </div>
  );
}
