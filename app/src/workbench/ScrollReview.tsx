// The live review screen (team lead live check 2026-11-23): the whole bill and every drafted rule side by side, read by scrolling. Each
// rule is approved by default unless the reviewer edits or rejects it, so a card offers only Edit and Reject (Restore after a reject);
// a rule whose number is not in its quote (plan step 5, audit 2026-11-24) is held for the reviewer and also offers Approve.
// Scrolling the rules makes the card at the top current and moves the bill pane (its own scroll box, never the one being scrolled) to
// that rule's lines with the quote marked; a rule tag in the bill brings its card up. Keys: J or Down next, K or Up previous, E edit,
// R reject. The figma-mode W3/M8 frames keep the earlier one-rule layout; this file draws only the live page.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DraftView, Rule } from "../api/workbench";
import { BillReader } from "./BillReader";
import { valueText } from "./review";

export type Act = "edit" | "reject";
export type Filter = "all" | "numbers" | "changed";

/** The rules a review tab shows, in the order given. */
export function reviewFilter(all: Rule[], filter: Filter, notUsed: Set<string>): Rule[] {
  if (filter === "numbers") return all.filter((r) => !notUsed.has(r.field));
  if (filter === "changed") return all.filter((r) => r.status === "rejected" || r.status === "edited");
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
export function statusWords(rule: Rule): string {
  if (needsCheck(rule)) return "Needs your check: the number is not in the quote";
  if (rule.status === "pending") return "Approved by default";
  if (rule.status === "approved") return (rule.note ?? "").includes("approved by default") ? "Approved by default" : "Approved";
  if (rule.status === "edited") return "Edited";
  const why = /reviewer rejected: ([^;]+)/.exec(rule.note ?? "")?.[1] ?? /rejected: ([^;]+)/.exec(rule.note ?? "")?.[1];
  return why ? `Rejected: ${why.trim()}` : "Rejected";
}

const reduced = (): boolean => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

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
  onRestore: (ruleId: string) => void;
  /** The phone page has no other heading, so there the title is the page's h1; the desktop shell already gives one. */
  pageHeading?: boolean;
  /** Bring this rule up in the panes (a conflict card's "Show in the bill"); n changes on every request, so the same rule can repeat. */
  show?: { id: string; n: number } | null;
};

export function ScrollReview({ projectId, bill, draft, canAct, busy, whyId, reviewerField, commit, notice, onAct, onRestore, pageHeading = false, show = null }: Props): React.JSX.Element {
  const notUsed = useMemo(() => new Set(draft.not_consumed ?? []), [draft.not_consumed]);
  const all = useMemo(() => billOrder(draft.rules_file.rules), [draft.rules_file.rules]);
  const [filter, setFilter] = useState<Filter>("all");
  const shown = useMemo(() => reviewFilter(all, filter, notUsed), [all, filter, notUsed]);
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

  // A conflict card asked to show a rule: the filter goes back to All (the rule may be hidden), the panes come into view, the rule comes up.
  useEffect(() => {
    if (!show) return;
    setFilter("all");
    const t = window.setTimeout(() => {
      list.current?.closest(".wrv-panes")?.scrollIntoView?.({ behavior: reduced() ? "auto" : "smooth", block: "start" });
      bringUp(show.id);
    }, 0);
    return () => window.clearTimeout(t);
  }, [show, bringUp]);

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

  const counts = {
    byDefault: all.filter((r) => r.status === "pending" && !needsCheck(r)).length,
    needCheck: all.filter(needsCheck).length,
    approved: all.filter((r) => r.status === "approved").length,
    edited: all.filter((r) => r.status === "edited").length,
    rejected: all.filter((r) => r.status === "rejected").length,
  };
  const numbers = all.filter((r) => !notUsed.has(r.field)).length;
  const why = canAct ? undefined : whyId;
  const tabs: Array<[Filter, string]> = [
    ["all", `All ${all.length}`],
    ["numbers", `Changes the numbers ${numbers}`],
    ["changed", `Rejected or edited ${counts.rejected + counts.edited}`],
  ];

  return (
    <div className="wrv" onKeyDown={onKey}>
      <section className="wrv-bar" aria-label="Review rules">
        <div className="wrv-sum">
          {pageHeading ? <h1 className="wrv-title" tabIndex={-1}>Review rules</h1> : <h2 className="wrv-title">Review rules</h2>}
          <p className="wrv-counts" role="status">
            <span><strong>{counts.byDefault}</strong> approved by default</span>
            {counts.needCheck ? <span><strong>{counts.needCheck}</strong> need your check</span> : null}
            <span><strong>{counts.approved}</strong> approved</span>
            <span><strong>{counts.edited}</strong> edited</span>
            <span><strong>{counts.rejected}</strong> rejected</span>
          </p>
          <p className="wrv-help">Scroll to read. Every rule is approved unless you edit or reject it, except one marked "needs your check". Keys: J or K to move, E to edit, R to reject.</p>
        </div>
        <div className="wrv-who">{reviewerField}</div>
        <div className="wrv-commit">{commit}</div>
        {notice}
      </section>
      <div className="wrv-panes">
        <div className="wrv-bill">
          <BillReader projectId={projectId} rules={all} rule={active} bill={bill} onFocus={bringUp} smooth />
        </div>
        <div className="wrv-rules">
          <div className="wrv-filter" role="group" aria-label="Show">
            {tabs.map(([f, label]) => (
              <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>{label}</button>
            ))}
          </div>
          <div className="wrv-list" ref={list} onScroll={onScroll} tabIndex={0} aria-label="Rules, in bill order">
            {shown.map((r) => {
              const uses = !notUsed.has(r.field);
              const flags = r.note ?? "";
              return (
                <article
                  key={r.id}
                  data-rule={r.id}
                  tabIndex={-1}
                  className={`wrv-card ${r.status}${active?.id === r.id ? " on" : ""}`}
                  aria-current={active?.id === r.id ? "true" : undefined}
                  aria-label={`${r.id} ${fieldWords(r.field)}`}
                  onClick={() => setActiveId(r.id)}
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
                    <span className={`wrv-status ${r.status}`}>{statusWords(r)}</span>
                    {r.status === "rejected" ? (
                      <button type="button" className="wrv-btn" disabled={!canAct || busy} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onRestore(r.id); }} aria-label={`Restore ${r.id}`}>Restore</button>
                    ) : (
                      <>
                        {needsCheck(r) ? (
                          <button type="button" className="wrv-btn" disabled={!canAct || busy} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onRestore(r.id); }} aria-label={`Approve ${r.id}`}>Approve</button>
                        ) : null}
                        <button type="button" className="wrv-btn" disabled={!canAct || busy} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onAct(r.id, "edit"); }} aria-label={`Edit ${r.id}`}>Edit</button>
                        <button type="button" className="wrv-btn bad" disabled={!canAct || busy} aria-describedby={why} onClick={(e) => { e.stopPropagation(); onAct(r.id, "reject"); }} aria-label={`Reject ${r.id}`}>Reject</button>
                      </>
                    )}
                  </footer>
                </article>
              );
            })}
            {shown.length === 0 ? <p className="wrv-empty">No rule in this view.</p> : null}
          </div>
        </div>
      </div>
    </div>
  );
}
