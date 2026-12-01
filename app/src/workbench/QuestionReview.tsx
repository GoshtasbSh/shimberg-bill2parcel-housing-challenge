// The review by question (team lead 2026-11-29, Figma "W3 · Review rules by question v3"): QuestionNav is the question tree nested
// under Review rules in the sidebar (four work steps, one square per rule in its state), QuestionReview is the work area: the one
// legend, the commit gate, the chosen question (its final rules with the conflict choices, how the model uses them, every finding
// grouped by value, possible gaps) and, on the right, one bill excerpt per cited clause with context lines and every quote marked.
// The lead made it; byQuestion.ts holds the logic, ReviewPage.tsx the API calls.
import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";
import type { BillLine, CompileLog, DraftView, Rule, RuleOptions } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { type Choice, type ConflictItem, decisionCount, reviewReasons, excerptMarks, excerptsOf, opWords, type QuestionView, type RuleState, ruleState, shortClause, type Step } from "./byQuestion";
import { NEW_COPY } from "./copy";
import { fieldWords } from "./ScrollReview";

export const STATE: Record<RuleState, { label: string; icon: keyof typeof FIGMA_ICONS; why: string }> = {
  conflict: { label: "Conflict", icon: "alert", why: "the AI gave different values, or the code holds a rule for a person: keep one, keep all, or combine when two quotes are halves of one sentence; never approved by default" },
  check: { label: "Needs check", icon: "alert", why: "the code could not confirm it" },
  dflt: { label: "Not reviewed", icon: "circle-dashed", why: "nobody looked yet: approved by default at commit unless you edit or reject it" },
  ok: { label: "Approved", icon: "check-circle", why: "a person approved it" },
  edit: { label: "Edited", icon: "sliders", why: "a person changed it" },
  rej: { label: "Rejected", icon: "circle-slash", why: "a person removed it" },
};
const ORDER: RuleState[] = ["conflict", "check", "dflt", "ok", "edit", "rej"];
const STEPS: Array<{ id: Step; label: string }> = [
  { id: "decide", label: "Decide" },
  { id: "lookover", label: "Look over" },
  { id: "missing", label: "Check what is missing" },
  { id: "other", label: "Other rules" },
];

export function Badge({ s, text }: { s: RuleState; text?: string }): React.JSX.Element {
  const Glyph = FIGMA_ICONS[STATE[s].icon];
  return (
    <span className={`wq-badge ${s}`}>
      <Glyph size={12} aria-hidden="true" />
      {text ?? STATE[s].label}
    </span>
  );
}

function Squares({ q, held }: { q: QuestionView; held: Set<string> }): React.JSX.Element {
  return (
    <span className="wq-sqs" aria-hidden="true">
      {q.rules.slice(0, 40).map((r) => <span key={r.id} className={`wq-sq ${ruleState(r, held)}`} />)}
    </span>
  );
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
/** A question's rules counted by state, in words that add up to its rule count (the squares show the same rules); a conflict also
 *  says how many decisions its rules make (two rules that disagree are one decision). */
export function stateParts(q: QuestionView): Array<[RuleState, string]> {
  const words: Record<RuleState, (n: number) => string> = {
    conflict: (n) => {
      // A rule in a conflict owned by another question names that question, so the counts here and in the sidebar agree (BUG-25).
      const parts = [...(q.conflicts.length ? [plural(q.conflicts.length, "decision", "decisions")] : []), ...new Set(q.elsewhere.map((e) => `decided in ${e.ownerName}`))];
      return `${n} in conflict${parts.length ? ` (${parts.join(", ")})` : ""}`;
    },
    check: (n) => `${n} ${n === 1 ? "needs" : "need"} a check`,
    dflt: (n) => `${n} approved by default`,
    ok: (n) => `${n} approved`,
    edit: (n) => `${n} edited`,
    rej: (n) => `${n} rejected`,
  };
  return ORDER.filter((s) => q.counts[s]).map((s) => [s, words[s](q.counts[s])]);
}
const countWords = (q: QuestionView): string => stateParts(q).map(([, t]) => t).join(", ") || "no rule found";

/** The question tree nested under Review rules: the four work steps, each open or folded, each question one row. */
export function QuestionNav({ questions, held, selected, onSelect }: { questions: QuestionView[]; held: Set<string>; selected: string | null; onSelect: (id: string) => void }): React.JSX.Element {
  const sel = questions.find((q) => q.info.id === selected);
  const [open, setOpen] = useState<Set<Step>>(() => new Set([sel?.step ?? "decide"]));
  useEffect(() => {
    if (sel) setOpen((o) => (o.has(sel.step) ? o : new Set([...o, sel.step])));
  }, [sel]);
  const Down = FIGMA_ICONS["chevron-down"];
  const Right = FIGMA_ICONS["chevron-right"];
  const Engine = FIGMA_ICONS.engine;
  return (
    <div className="wq-nav" role="group" aria-label="Questions, in the order to work">
      {STEPS.map((st, i) => {
        const qs = questions.filter((q) => q.step === st.id);
        if (!qs.length) return null;
        const isOpen = open.has(st.id);
        const n = st.id === "decide" ? qs.reduce((a, q) => a + q.conflicts.length + q.counts.check, 0) : qs.length;
        return (
          <div key={st.id} className="wq-step">
            <button type="button" className={`wq-stepbtn${st.id === sel?.step ? " on" : ""}`} aria-expanded={isOpen} onClick={() => setOpen((o) => { const x = new Set(o); if (x.has(st.id)) x.delete(st.id); else x.add(st.id); return x; })}>
              {isOpen ? <Down size={12} aria-hidden="true" /> : <Right size={12} aria-hidden="true" />}
              <span className="wq-stepl">{`${i + 1}  ${st.label}`}</span>
              <span className={`wq-stepn${st.id === "decide" && n ? " hot" : ""}`}>{st.id === "decide" ? `${n} ${n === 1 ? "decision" : "decisions"}` : st.id === "other" ? `${qs.reduce((a, q) => a + q.rules.length, 0)} rules` : `${qs.length} ${qs.length === 1 ? "question" : "questions"}`}</span>
            </button>
            {isOpen ? (
              <ul className="wq-qs">
                {qs.map((q) => (
                  <li key={q.info.id}>
                    <button type="button" className="wq-q" aria-current={q.info.id === selected ? "true" : undefined} onClick={() => onSelect(q.info.id)}>
                      <span className="wq-qline">
                        <span className="wq-qname">{q.info.dimension}</span>
                        <span className="sr">{`: ${countWords(q)}${q.feeds ? ", feeds the model" : ""}`}</span>
                        {q.feeds ? <Engine size={12} className="wq-eng" aria-hidden="true" /> : null}
                        <span className="wq-qn" aria-hidden="true">{`${q.rules.length} ${q.rules.length === 1 ? "rule" : "rules"}`}</span>
                      </span>
                      <span className="wq-qline sub" aria-hidden="true">
                        {stateParts(q).map(([s, text]) => <span key={s} className={`wq-qpart ${s}`}>{text}</span>)}
                      </span>
                      {q.rules.length ? <Squares q={q} held={held} /> : null}
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        );
      })}
      <div className="wq-navkey">
        <p>Each square is one rule the AI found:</p>
        <ul>
          {ORDER.map((s) => <li key={s}><span className={`wq-sq ${s}`} aria-hidden="true" />{s === "dflt" ? "not reviewed (approved by default)" : STATE[s].label.toLowerCase()}</li>)}
          <li><Engine size={12} aria-hidden="true" /> the question feeds the model</li>
        </ul>
        <p>"To decide": conflicts and checks you must settle before commit.</p>
      </div>
    </div>
  );
}

type Props = {
  draft: DraftView;
  questions: QuestionView[];
  held: Set<string>;
  selected: QuestionView | null;
  onSelect: (id: string) => void;
  lines: BillLine[] | undefined;
  log: CompileLog | null;
  options: RuleOptions | null;
  bill: string;
  canAct: boolean;
  busy: boolean;
  whyId: string;
  reviewerField: React.ReactNode;
  commit: React.ReactNode;
  /** The id of the "Blocked: n decisions left" line, so a disabled Commit can point at it. */
  blockedId?: string;
  notice: React.ReactNode;
  onAct: (ruleId: string, act: "edit" | "reject") => void;
  onApprove: (ruleIds: string[]) => void;
  onDecide: (keep: string[], drop: string[]) => void;
  onCombine: (rule: string, value: number, unit: string, drop: string[]) => void;
};

/** The readers line of a rule's note ("found by a, b" or "readers disagree: only a found it"). */
function readers(r: Rule): string | null {
  const n = r.note ?? "";
  const d = /readers disagree: only ([^;]+) found it/.exec(n);
  if (d) return `found by 1 AI reader (${d[1].trim()})`;
  const f = /found by ([^;]+)/.exec(n);
  return f ? `found by ${f[1].split(",").length} AI readers` : null;
}

function ConflictCard({ c, props }: { c: ConflictItem; props: Props }): React.JSX.Element {
  const name = useId();
  const headId = useId();
  const first = c.choices.find((x) => x.suggested) ?? null;
  const [pick, setPick] = useState<string | null>(first?.id ?? null);
  const off = !props.canAct || props.busy;
  const why = props.canAct ? undefined : props.whyId;
  const chosen = c.choices.find((x) => x.id === pick) ?? null;
  // Keep one of several rejects the others: ask first, naming them (BUG-25 (2)); Combine and a single rule's choice write at once.
  const [asking, setAsking] = useState<Choice | null>(null);
  const use = (x: Choice): void => {
    setAsking(null);
    if (x.combine) props.onCombine(x.combine.rule, x.combine.value, x.combine.unit, x.drop);
    else props.onDecide(x.keep, x.drop);
  };
  const tryUse = (x: Choice): void => (x.drop.length && x.keep.length && !x.combine ? setAsking(x) : use(x));
  const byId = new Map(c.rules.map((r) => [r.id, r]));
  const dropped = (x: Choice): string => [...new Set(x.drop.map((id) => shortClause(byId.get(id)?.citation?.clause ?? "")).filter(Boolean))].join(" · ");
  const where = [...new Set(c.rules.map((r) => shortClause(r.citation?.clause ?? "")))].join(" · ");
  return (
    <section className="wq-conf" role="group" aria-labelledby={headId}>
      <header className="wq-confh">
        <h4 id={headId}>{fieldWords(c.field)}</h4>
        <span className="wq-chip">{where}</span>
        <Badge s="conflict" text={c.kind === "review" ? "Needs a person" : undefined} />
      </header>
      {c.kind === "readers" ? <p className="wq-confnote">Only one of the two AI readers found this rule, and the tie-breaker did not confirm it.</p> : null}
      {c.kind === "review" ? <p className="wq-confnote">The code holds this rule for a person: it is never approved by default. Read the quote, then approve, edit or reject it.</p> : null}
      {c.reasons.length ? (
        <ul className="wq-reasons" aria-label="Why a person must check it">
          {c.reasons.map((x) => <li key={x}>{x}</li>)}
        </ul>
      ) : null}
      <fieldset className="wq-choices">
        <legend className="sr">Choose how to settle {fieldWords(c.field)}</legend>
        {c.choices.map((x) => (
          <label key={x.id} className={`wq-choice${pick === x.id ? " on" : ""}`}>
            <input type="radio" name={name} value={x.id} checked={pick === x.id} onChange={() => setPick(x.id)} />
            <span className="wq-choicet">
              <span className="wq-choicel">
                {x.label}
                {x.suggested ? <span className="wq-chip sug">suggested</span> : null}
              </span>
              <span className="wq-choiced">{x.detail}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="wq-acts">
        <button type="button" className="btn primary m" disabled={off || !chosen} aria-describedby={why} onClick={() => chosen && tryUse(chosen)}>Use this choice</button>
        <button type="button" className="btn ghost m" disabled={off} aria-describedby={why} onClick={() => props.onAct(c.rules[0].id, "edit")}>Edit by hand</button>
        {props.canAct ? null : <span className="wq-need">{NEW_COPY.needReviewer}</span>}
      </div>
      {asking ? (
        <div className="wq-confirm" role="alert">
          <p>{`This rejects ${asking.drop.join(", ")}${dropped(asking) ? ` (${dropped(asking)})` : ""}. Rules from other clauses may apply to different cases: keep all if so.`}</p>
          <div className="wq-acts">
            <button type="button" className="btn primary m" disabled={off} aria-describedby={why} onClick={() => use(asking)}>{`Reject ${asking.drop.join(", ")} and keep ${asking.keep.join(", ")}`}</button>
            <button type="button" className="btn ghost m" onClick={() => setAsking(null)}>Back</button>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function howUsed(field: string, options: RuleOptions | null, notUsed: Set<string>, q: QuestionView): { feeds: boolean; text: string } {
  const opt = options?.fields.find((f) => f.name === field);
  if (opt && !notUsed.has(field)) return { feeds: true, text: `${field}${opt.step ? ` · step: ${opt.step.replace(/_/g, " ")}` : ""} · ${opt.description}` };
  const cond = q.info.conditions.find((c) => c.name === field);
  return { feeds: false, text: `Context only: kept in the rules file and the report, not simulated${cond ? `. ${cond.meaning}` : ""}` };
}

/** One bill excerpt per cited clause, with context lines and every quote of the question marked by its rule's state. */
function Excerpts({ q, lines, held, bill, flash, refs }: { q: QuestionView; lines: BillLine[] | undefined; held: Set<string>; bill: string; flash: string | null; refs: React.MutableRefObject<Map<string, HTMLElement>> }): React.JSX.Element {
  const ex = useMemo(() => excerptsOf(q.rules, lines), [q.rules, lines]);
  const state = new Map(q.rules.map((r) => [r.id, ruleState(r, held)]));
  if (!q.rules.length) return <p className="wq-empty">No clause of {bill} answered this question.</p>;
  return (
    <div className="wq-excerpts">
      <p className="wq-exhead">{`${ex.length} ${ex.length === 1 ? "place" : "places"} in ${bill}: each with ${3} lines above and below`}</p>
      {ex.map((e) => {
        const marks = lines && e.first ? excerptMarks(e, lines) : null;
        const ids = e.rules.map((r) => r.id);
        const on = flash !== null && ids.includes(flash);
        return (
          <section key={e.clause} className={`wq-ex${on ? " on" : ""}`} ref={(el) => { for (const id of ids) { if (el) refs.current.set(id, el); } }} aria-label={`${e.clause}, lines ${e.first} to ${e.last}`}>
            <header className="wq-exh">
              <span className="wq-exc">§ {shortClause(e.clause)}</span>
              <span className="wq-exids">{ids.join(" · ")}</span>
            </header>
            {marks ? (
              <ol className="wq-exl">
                {[...marks.entries()].map(([n, ms]) => (
                  <li key={n} className={n >= e.from && n <= e.to ? "cited" : undefined}>
                    <span className="wq-exno" aria-hidden="true">{n}</span>
                    <span>{ms.map((m, i) => (m.ids.length ? <mark key={i} className={state.get(m.ids[0]) ?? "dflt"} title={m.ids.join(", ")}>{m.text}</mark> : <Fragment key={i}>{m.text}</Fragment>))}</span>
                  </li>
                ))}
              </ol>
            ) : (
              e.rules.map((r) => (r.evidence_quote ? <q key={r.id} className="wq-exq">{r.evidence_quote}</q> : null))
            )}
          </section>
        );
      })}
    </div>
  );
}

export function QuestionReview(props: Props): React.JSX.Element {
  const { draft, questions, held, selected: q, options, log, canAct, busy, whyId, bill } = props;
  const notUsed = useMemo(() => new Set(draft.not_consumed ?? []), [draft.not_consumed]);
  const refs = useRef(new Map<string, HTMLElement>());
  const [flash, setFlash] = useState<string | null>(null);
  const off = !canAct || busy;
  const why = canAct ? undefined : whyId;
  const all = draft.rules_file.rules;
  const total: Record<RuleState, number> = { conflict: 0, check: 0, dflt: 0, ok: 0, edit: 0, rej: 0 };
  for (const r of all) total[ruleState(r, held)] += 1;
  const decisions = useMemo(() => decisionCount(draft), [draft]);
  const pane = useRef<HTMLElement>(null);
  /** Bring the excerpt of a rule into view inside the bill pane (never scrolling the page) and mark it; hover and focus call it. */
  const show = (id: string): void => {
    setFlash(id);
    const el = refs.current.get(id);
    const box = pane.current;
    if (!el || !box) return;
    const top = el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - 8;
    if (typeof box.scrollTo === "function") box.scrollTo({ top, behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  const hover = (id: string | undefined) => (id ? { onMouseEnter: () => show(id), onFocus: () => show(id) } : {});
  const index = q ? questions.indexOf(q) + 1 : 0;
  const stepNo = q ? STEPS.findIndex((s) => s.id === q.step) + 1 : 0;
  const pending = q ? q.rules.filter((r) => ruleState(r, held) === "dflt").map((r) => r.id) : [];
  const blocked = q ? q.conflicts.length + q.counts.check : 0;
  const fields = q ? [...new Set(q.rules.map((r) => r.field))] : [];
  const noRule = (log?.no_rule ?? []).filter((n) => n.word_net);
  const reviewIds = new Set(q ? q.conflicts.filter((c) => c.kind === "review").flatMap((c) => c.rules.map((r) => r.id)) : []);
  return (
    <div className="wq">
      <section className="wq-bar" aria-label="Review rules">
        <ul className="wq-legend" aria-label="What each state means">
          {ORDER.map((s) => <li key={s}><Badge s={s} /> <span>{STATE[s].why}</span></li>)}
        </ul>
        <div className="wq-gate">
          <div className="wq-gatel">
            <div className="wq-stack" role="img" aria-label={`All ${all.length} rules by state`}>
              {ORDER.map((s) => (total[s] ? <span key={s} className={`wq-seg ${s}`} style={{ flexGrow: total[s] }} /> : null))}
            </div>
            <p className="wq-gatec" role="status">
              <span className="wq-gatet">{`${all.length} rules:`}</span>
              {ORDER.map((s) => <Badge key={s} s={s} text={s === "conflict" ? `${total[s]} in conflict` : s === "dflt" ? `${total[s]} not reviewed (approved by default)` : `${total[s]} ${STATE[s].label.toLowerCase()}`} />)}
            </p>
          </div>
          <div className="wq-who">{props.reviewerField}</div>
          <div className="wq-commit">
            {props.commit}
            {decisions.total ? <p className="wq-blocked" id={props.blockedId}>{`Blocked: ${plural(decisions.total, "decision", "decisions")} left (${plural(decisions.conflicts, "conflict", "conflicts")}, ${plural(decisions.checks, "check", "checks")})`}</p> : null}
          </div>
        </div>
        {props.notice}
      </section>
      {q ? (
        <div className="wq-body">
          <article className="wq-detail" aria-labelledby="wq-title">
            <p className="wq-over">{`Step ${stepNo} · ${STEPS[stepNo - 1]?.label ?? ""} · Question ${index} of ${questions.length}`}</p>
            <header className="wq-head">
              <h2 id="wq-title">{q.info.dimension}</h2>
              {q.state === "decide" ? <Badge s="conflict" text={plural(blocked, "decision", "decisions")} /> : q.state === "lookover" && q.counts.dflt ? <Badge s="dflt" text={`${q.counts.dflt} approved by default`} /> : q.state === "done" ? <Badge s="ok" text="Every rule decided" /> : null}
              {q.elsewhere.length ? <Badge s="conflict" text={`${plural(q.elsewhere.length, "conflict", "conflicts")} decided in another question`} /> : null}
            </header>
            {q.info.ask ? <p className="wq-ask">{`Asked of every piece: “${q.info.ask}”`}</p> : null}
            {q.info.cites[0] ? <p className="wq-cite">{`Question source: ${q.info.cites[0].title}, ${q.info.cites[0].item}, ${q.info.cites[0].locator}`}</p> : null}
            <p className="wq-counts">
              <span className="wq-chip">{`${plural(q.rules.length, "rule", "rules")} from ${plural(q.clauses, "clause", "clauses")}:`}</span>
              {stateParts(q).map(([s, text]) => <Badge key={s} s={s} text={text} />)}
            </p>

            {q.rules.length ? (
              <>
                <section className="wq-card main" aria-labelledby="wq-c1">
                  <header className="wq-cardh"><h3 id="wq-c1">1  Final rules: what goes into the model</h3><span>one row per thing the bill sets; same values merged</span></header>
                  {canAct ? null : <p className="wq-need">{NEW_COPY.needReviewer}</p>}
                  {q.conflicts.map((c) => <div key={c.key} {...hover(c.rules[0]?.id)}><ConflictCard c={c} props={props} /></div>)}
                  {q.elsewhere.map((e) => (
                    <div key={e.item.key} className="wq-away" {...hover(e.item.rules.find((r) => q.rules.includes(r))?.id)}>
                      <Badge s="conflict" />
                      <span>{`${e.item.rules.filter((r) => q.rules.includes(r)).map((r) => r.id).join(", ")} ${e.item.rules.filter((r) => q.rules.includes(r)).length === 1 ? "is" : "are"} in a conflict with ${e.item.rules.filter((r) => !q.rules.includes(r)).map((r) => r.id).join(", ")} on ${fieldWords(e.item.field)}, decided in the question ${e.ownerName}.`}</span>
                      <button type="button" className="wq-btn" onClick={() => props.onSelect(e.owner)}>{`Decide it in ${e.ownerName}`}</button>
                    </div>
                  ))}
                  {q.rows.map((row) => {
                    const u = howUsed(row.field, options, notUsed, q);
                    const ids = row.rules.map((r) => r.id);
                    const pend = row.rules.filter((r) => ruleState(r, held) === "dflt" || ruleState(r, held) === "check").map((r) => r.id);
                    return (
                      <div key={row.key} className={`wq-row ${row.state}`} {...hover(row.rules[0]?.id)}>
                        <div className="wq-roww">
                          <strong>{fieldWords(row.field)}</strong>
                          <span>{[...new Set(row.rules.map((r) => shortClause(r.citation?.clause ?? "")))].join(" · ")}</span>
                        </div>
                        <div className="wq-rowv" title={row.value}>{row.value}</div>
                        <div className="wq-rowf"><code>{ids.join(" · ")}</code>{ids.length > 1 ? <span>same value, merged</span> : null}</div>
                        <div className={`wq-rowu${u.feeds ? " feeds" : ""}`}>{u.feeds ? <FIGMA_ICONS.engine size={14} aria-hidden="true" /> : null}<span>{u.text}</span></div>
                        <div className="wq-rows">
                          <Badge s={row.state} />
                          {pend.length ? <button type="button" className="wq-btn" disabled={off} aria-describedby={why} onClick={() => props.onApprove(pend)} aria-label={`Approve ${pend.join(", ")}`}>Approve</button> : null}
                        </div>
                      </div>
                    );
                  })}
                  <div className="wq-final">
                    <button type="button" className="btn primary m" disabled={off || blocked > 0 || pending.length === 0} aria-describedby={why} onClick={() => props.onApprove(pending)}>{`Finalize ${q.info.dimension}${pending.length ? ` (approves its ${pending.length} not-reviewed ${pending.length === 1 ? "rule" : "rules"})` : ""}`}</button>
                    {canAct ? null : <span className="wq-need">{NEW_COPY.needReviewer}</span>}
                    <span>{blocked ? `Unlocks once the ${blocked} ${blocked === 1 ? "decision is" : "decisions are"} made above.` : pending.length ? `Approves the ${pending.length} not-reviewed ${pending.length === 1 ? "rule" : "rules"} of this question.` : q.elsewhere.length ? `Its rules in conflict are decided in ${[...new Set(q.elsewhere.map((e) => e.ownerName))].join(", ")}.` : "Every rule of this question is decided."}</span>
                  </div>
                </section>

                <section className="wq-card" aria-labelledby="wq-c2">
                  <header className="wq-cardh"><h3 id="wq-c2">2  How the model uses the final values</h3></header>
                  <ul className="wq-use">
                    {fields.map((f) => {
                      const u = howUsed(f, options, notUsed, q);
                      return <li key={f} className={u.feeds ? "feeds" : undefined}>{u.feeds ? <FIGMA_ICONS.engine size={14} aria-hidden="true" /> : null}<code>{f}</code><span>{u.feeds ? u.text.slice(f.length + 3) : u.text}</span></li>;
                    })}
                  </ul>
                </section>

                <section className="wq-card" aria-labelledby="wq-c3">
                  <header className="wq-cardh"><h3 id="wq-c3">{`3  Every finding, grouped by value (${q.rules.length})`}</h3><span>Show in the bill marks it on the right</span></header>
                  {[...q.conflicts.flatMap((c) => c.rules.map((r) => [r])), ...q.rows.map((row) => row.rules)].map((rs) => (
                    <div key={rs.map((r) => r.id).join()} className="wq-group">
                      <p className="wq-groupv">{opWords(rs[0])}<span>{`${fieldWords(rs[0].field)} · found in ${rs.length} ${rs.length === 1 ? "clause" : "clauses"}`}</span></p>
                      {rs.map((r) => {
                        const st = ruleState(r, held);
                        const reasons = reviewReasons(r.note);
                        return (
                          <div key={r.id} className={`wq-find ${st}`} {...hover(r.id)}>
                            <code className="wq-fid">{r.id}</code>
                            <div className="wq-fbody">
                              <span className="wq-fclause">§ {r.citation?.clause ?? "no clause"}{r.citation?.line_start ? ` · lines ${r.citation.line_start} to ${r.citation.line_end ?? r.citation.line_start}` : ""}</span>
                              {r.evidence_quote ? <q>{r.evidence_quote}</q> : <em>No quote from the bill</em>}
                              {reasons.length && st !== "rej" ? <ul className="wq-reasons" aria-label={`Why a person must check ${r.id}`}>{reasons.map((x) => <li key={x}>{x}</li>)}</ul> : null}
                              <span className="wq-fmeta"><Badge s={st} text={st === "conflict" && reviewIds.has(r.id) ? "Needs a person" : undefined} />{readers(r) ? <span className="wq-chip">{readers(r)}</span> : null}</span>
                            </div>
                            <div className="wq-facts">
                              <button type="button" className="wq-btn ghost" onClick={() => show(r.id)} aria-label={`Show in the bill: ${r.id}`}>Show in the bill</button>
                              {st === "rej" ? (
                                <button type="button" className="wq-btn" disabled={off} aria-describedby={why} onClick={() => props.onApprove([r.id])} aria-label={`Restore ${r.id}`}>Restore</button>
                              ) : (
                                <>
                                  <button type="button" className="wq-btn" disabled={off} aria-describedby={why} onClick={() => props.onAct(r.id, "edit")} aria-label={`Edit ${r.id}`}>Edit</button>
                                  <button type="button" className="wq-btn bad" disabled={off} aria-describedby={why} onClick={() => props.onAct(r.id, "reject")} aria-label={`Reject ${r.id}`}>Reject</button>
                                </>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </section>

                {q.gaps.length ? (
                  <section className="wq-card gaps" aria-labelledby="wq-c4">
                    <header className="wq-cardh"><h3 id="wq-c4"><FIGMA_ICONS.alert size={16} aria-hidden="true" /> 4  Possible gaps</h3></header>
                    <ul>{q.gaps.map((g) => <li key={g}>{g}</li>)}</ul>
                  </section>
                ) : null}
              </>
            ) : (
              <section className="wq-card gaps" aria-labelledby="wq-c0">
                <header className="wq-cardh"><h3 id="wq-c0">No rule found for this question</h3></header>
                <p>{`No piece of ${bill} answered “${q.info.dimension}”. If the bill does set it, add the rule by drafting again or edit a rule by hand.`}</p>
                {noRule.length ? (
                  <>
                    <p>{`${noRule.length} ${noRule.length === 1 ? "piece holds" : "pieces hold"} rule words (shall, must, may not, percent, feet, stories) and no rule: read ${noRule.length === 1 ? "it" : "them"}.`}</p>
                    <ul>{noRule.map((n) => <li key={n.piece}>{n.piece}</li>)}</ul>
                  </>
                ) : null}
              </section>
            )}
          </article>
          <aside className="wq-billpane" ref={pane} aria-label={`Where ${bill} says it`} tabIndex={0}>
            <Excerpts q={q} lines={props.lines} held={held} bill={bill} flash={flash} refs={refs} />
          </aside>
        </div>
      ) : (
        <p className="wq-empty">No question to show.</p>
      )}
    </div>
  );
}
