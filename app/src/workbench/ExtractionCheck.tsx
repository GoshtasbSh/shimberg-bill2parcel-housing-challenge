// The AI extraction check at the top of the review page: how many bill pieces and cited questions the model was asked, how many
// answers held rules, none or nothing usable, every question not answered, and a card per conflict (rules of one statute section giving
// one field different values). A conflict is never approved by default: a named reviewer keeps one value or keeps both. Made by the lead
// for step 4 of the extraction proof plan (2026-11-23). Team lead 2026-11-25: each value of a conflict shows its bill lines around the
// quote and is decided like any rule card (Approve, Edit, Reject, Show in the bill), besides Keep this value and Keep all.
import { useId, useState } from "react";
import type { BillLine, CompileLog, DraftView, Rule } from "../api/workbench";
import { Button } from "../kit/Controls";
import { quotePieces } from "./billLines";
import { kindOf, reviewReasons } from "./byQuestion";
import { valueText } from "./review";

/** The question file asks 36 cited questions and the catch-all ("no question fits") of every piece. */
type Conflict = DraftView["conflicts"][number];
type Props = {
  draft: DraftView;
  log: CompileLog | null;
  canAct: boolean;
  busy: boolean;
  whyId: string;
  /** Approve the first ids, reject the second ones (in that order), each as the named reviewer. */
  onDecide: (approve: string[], reject: string[]) => void;
  /** The bill's numbered lines, for the context of each conflicting value (the quote alone without them). */
  lines?: BillLine[];
  /** One value of a conflict decided like any rule card, or brought up in the bill reader. */
  onRule?: (ruleId: string, act: RuleAct) => void;
  /** The review page (team lead 2026-11-29): the conflicts live in the review tabs, so this block shows only how the AI read the
   * bill, folded under one summary line. */
  folded?: boolean;
};
export type RuleAct = "approve" | "edit" | "reject" | "show";
const CONTEXT = 1; // lines shown above and below a quote's own lines

/** A value's bill lines with one line of context each side and its quote marked; the quote alone without the lines. */
function InBill({ rule, lines }: { rule: Rule; lines: BillLine[] | undefined }): React.JSX.Element | null {
  const from = rule.citation?.line_start ?? null;
  const to = rule.citation?.line_end ?? from;
  if (!lines?.length || from === null || to === null) return rule.evidence_quote ? <q>{rule.evidence_quote}</q> : null;
  const shown = lines.filter((l) => l.number >= from - CONTEXT && l.number <= to + CONTEXT);
  if (!shown.length) return rule.evidence_quote ? <q>{rule.evidence_quote}</q> : null;
  const marks = rule.evidence_quote ? quotePieces(lines, from, to, rule.evidence_quote) : new Map();
  const first = shown[0].number;
  const last = shown[shown.length - 1].number;
  return (
    <figure className="wb-xctx" aria-label={`${rule.id} in the bill, lines ${first} to ${last}`}>
      {shown.map((l) => (
        <div key={l.number} className={`wb-xline${l.number >= from && l.number <= to ? " cited" : ""}`}>
          <span className="wb-xno" aria-hidden="true">{l.number}</span>
          <span>{(marks.get(l.number) ?? [{ text: l.text, mark: false }]).map((p: { text: string; mark: boolean }, i: number) => (p.mark ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>))}</span>
        </div>
      ))}
    </figure>
  );
}

const OPS: Record<string, string> = {
  set: "sets the value",
  at_least: "at least",
  at_most: "at most",
  reference: "the highest the local code allows",
  scale_of_reference: "times the highest the local code allows",
};

function opText(rule: Rule): string {
  const op = rule.op ?? "set";
  if (op === "reference") return rule.value == null ? OPS.reference : `${OPS.reference}, or ${valueText(rule)} if higher`;
  if (op === "scale_of_reference") return `${String(rule.value)} ${OPS.scale_of_reference}`;
  return op === "set" ? valueText(rule) : `${OPS[op] ?? op} ${valueText(rule)}`;
}

function Coverage({ log }: { log: CompileLog }): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const c = log.coverage ?? {};
  const asked = (c.rules ?? 0) + (c.none ?? 0) + (c["not answered"] ?? 0);
  const questions = log.pieces ? Math.round(asked / log.pieces) : 0;
  const missing = log.not_answered ?? [];
  return (
    <div className="wb-xcov">
      <p>
        The AI read <strong>{log.pieces} pieces</strong> of the bill and answered <strong>{questions} questions</strong> for each ({asked} answers):{" "}
        {c.rules ?? 0} with rules, {c.none ?? 0} none, <strong className={missing.length ? "warn" : "ok"}>{c["not answered"] ?? 0} not answered</strong>.
      </p>
      {missing.length ? (
        <>
          <button type="button" className="wb-xlink" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Show"} the {missing.length} not answered
          </button>
          {open ? (
            <ul className="wb-xmiss">
              {missing.map((m) => <li key={m}>{m}</li>)}
            </ul>
          ) : null}
          <p className="wb-xnote">A question not answered is not read as "no rule": check that piece of the bill by hand.</p>
        </>
      ) : null}
    </div>
  );
}

/** Step 6: a rule only one AI reader gave and the tie-breaker did not confirm; a person keeps or rejects it. */
function ReadersCard({ c, rules, canAct, busy, whyId, onDecide }: { c: Conflict; rules: Rule[]; canAct: boolean; busy: boolean; whyId: string; onDecide: Props["onDecide"] }): React.JSX.Element {
  const headId = useId();
  const r = rules.find((x) => x.id === c.rule_ids[0]);
  const off = !canAct || busy;
  const why = canAct ? undefined : whyId;
  const votes = r?.note?.split("; ").find((n) => n.startsWith("readers disagree")) ?? "";
  // Fix round 1 (2026-11-30): a "review" hold (the code keeps one rule for a person) uses this card with its reasons in plain words.
  const review = kindOf(c) === "review";
  const reasons = reviewReasons(r?.note);
  return (
    <section role="group" aria-labelledby={headId} className={`wb-xcard${c.resolved ? " done" : ""}`}>
      <h3 id={headId}>
        {c.field} in {c.section ?? "the bill"}: {review ? "needs a person" : "AI readers disagree"}
      </h3>
      <p className={c.resolved ? "ok" : "warn"}>
        {c.resolved ? "Kept: decided by a reviewer." : review ? "The code holds this rule for a person. It is never approved by default." : "Only one AI reader found this rule and the tie-breaker did not confirm it. It is never approved by default."}
      </p>
      {reasons.length ? <ul className="wq-reasons" aria-label="Why a person must check it">{reasons.map((x) => <li key={x}>{x}</li>)}</ul> : null}
      {r ? (
        <ul>
          <li>
            <span className="wb-xval">
              {r.id}: {opText(r)}
            </span>
            <span className="wb-xclause">§ {r.citation.clause}</span>
            {votes ? <span className="wb-xclause">{votes}</span> : null}
            {r.evidence_quote ? <q>{r.evidence_quote}</q> : null}
          </li>
        </ul>
      ) : null}
      {c.resolved || !r ? null : (
        <div className="wb-xacts">
          <Button kind="secondary" size="m" disabled={off} aria-describedby={why} onClick={() => onDecide([r.id], [])}>
            Keep this rule ({r.id})
          </Button>
          <Button kind="secondary" size="m" disabled={off} aria-describedby={why} onClick={() => onDecide([], [r.id])}>
            Reject it ({r.id})
          </Button>
        </div>
      )}
    </section>
  );
}

/** Step 7: per question, the pieces whose answer held rules; a question no piece answered with a rule is marked, and the pieces with
 * no rule for any question are counted. Read from the compile log's coverage table. */
function ByQuestion({ log }: { log: CompileLog }): React.JSX.Element | null {
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const table = log.coverage_table ?? {};
  const questions = log.questions ?? [];
  const pieces = Object.keys(table);
  if (!questions.length || !pieces.length) return null;
  const empty = pieces.filter((p) => !Object.values(table[p]).includes("rules"));
  return (
    <div className="wb-xbyq">
      <button type="button" className="wb-xlink" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide coverage by question" : "Show coverage by question"}
      </button>
      {open ? (
        <>
          <table className="wb-xtable" aria-label="Coverage by question">
            <thead>
              <tr>
                <th scope="col">Question</th>
                <th scope="col">Status</th>
                <th scope="col">Pieces with rules</th>
              </tr>
            </thead>
            <tbody>
              {questions.map((q) => {
                const hits = pieces.filter((p) => table[p][q.id] === "rules");
                const unanswered = pieces.some((p) => table[p][q.id] === "not answered");
                const status = hits.length ? "Found" : unanswered ? "Needs your decision" : "Not in this bill";
                return (
                  <tr key={q.id} className={hits.length ? "" : "none"}>
                    <th scope="row">{q.dimension}</th>
                    <td className={unanswered && !hits.length ? "warn" : undefined}>{status}</td>
                    <td>
                      {hits.length}
                      {hits.length ? (
                        <button type="button" className="wb-xlink" aria-expanded={shown === q.id} onClick={() => setShown(shown === q.id ? null : q.id)}>
                          {shown === q.id ? "hide" : "which"}
                        </button>
                      ) : (
                        <span className="wb-xnone"> no piece: check the bill does not cover it</span>
                      )}
                      {shown === q.id ? <span className="wb-xclause">{hits.join("; ")}</span> : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="wb-xnote">{`${empty.length} ${empty.length === 1 ? "piece has" : "pieces have"} no rule for any question (headings, definitions or text with no rule): ${empty.join("; ")}`}</p>
        </>
      ) : null}
    </div>
  );
}

/** Plan steps 4 and 7 (audit 2026-11-24): the pieces left with no rule. Those holding rule words ("shall", "may not", percent, feet,
 *  stories, also in their lead-in) are listed first for a check; then the fixed random sample of the others to glance at. */
function NoRule({ log }: { log: CompileLog }): React.JSX.Element | null {
  const all = log.no_rule ?? [];
  if (!all.length) return null;
  const net = all.filter((n) => n.word_net);
  const sample = all.filter((n) => n.sample);
  const shown = [...net, ...sample];
  return (
    <section className="wb-xnorule" aria-label="Pieces with no rule">
      <p className={net.length ? "warn" : "ok"}>
        {`${all.length} ${all.length === 1 ? "piece has" : "pieces have"} no rule. `}
        {net.length ? `${net.length} ${net.length === 1 ? "piece holds" : "pieces hold"} rule words (shall, must, may not, percent, feet, stories): check ${net.length === 1 ? "it" : "them"} first. ` : "None holds rule words. "}
        {sample.length ? `Then glance at ${sample.length} chosen at random.` : null}
      </p>
      {shown.length ? (
        <ul className="wb-xclause">
          {shown.map((n) => <li key={n.piece}>{n.piece}</li>)}
        </ul>
      ) : null}
    </section>
  );
}

function ConflictCard({ c, rules, canAct, busy, whyId, onDecide, lines, onRule }: { c: Conflict; rules: Rule[]; canAct: boolean; busy: boolean; whyId: string; onDecide: Props["onDecide"]; lines?: BillLine[]; onRule?: Props["onRule"] }): React.JSX.Element {
  const headId = useId();
  const of = rules.filter((r) => c.rule_ids.includes(r.id));
  const off = !canAct || busy;
  const why = canAct ? undefined : whyId;
  if (kindOf(c) !== "values") return <ReadersCard c={c} rules={rules} canAct={canAct} busy={busy} whyId={whyId} onDecide={onDecide} />;
  return (
    <section role="group" aria-labelledby={headId} className={`wb-xcard${c.resolved ? " done" : ""}`}>
      <h3 id={headId}>
        {c.field} in {c.section ?? "the bill"}: {of.length} different values
      </h3>
      <p className={c.resolved ? "ok" : "warn"}>{c.resolved ? "Kept both: decided by a reviewer." : "Conflict: needs your decision. It is never approved by default."}</p>
      <ul>
        {of.map((r) => (
          <li key={r.id}>
            <span className="wb-xval">
              {r.id}: {opText(r)}
            </span>
            <span className="wb-xclause">§ {r.citation.clause} · {r.status === "pending" ? "approved by default" : r.status}</span>
            <InBill rule={r} lines={lines} />
            <span className="wb-xacts">
              {c.resolved ? null : (
                <Button kind="secondary" size="m" disabled={off} aria-describedby={why} onClick={() => onDecide([r.id], c.rule_ids.filter((x) => x !== r.id))}>
                  Keep this value ({r.id})
                </Button>
              )}
              {onRule ? (
                <>
                  <button type="button" className="btn ghost m" disabled={off} aria-describedby={why} aria-label={`Approve ${r.id}`} onClick={() => onRule(r.id, "approve")}>Approve</button>
                  <button type="button" className="btn ghost m" disabled={off} aria-describedby={why} aria-label={`Edit ${r.id}`} onClick={() => onRule(r.id, "edit")}>Edit</button>
                  <button type="button" className="btn ghost m" disabled={off} aria-describedby={why} aria-label={`Reject ${r.id}`} onClick={() => onRule(r.id, "reject")}>Reject</button>
                  <button type="button" className="btn ghost m" aria-label={`Show ${r.id} in the bill`} onClick={() => onRule(r.id, "show")}>Show in the bill</button>
                </>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
      {c.resolved ? null : (
        <Button kind="secondary" size="m" disabled={off} aria-describedby={why} onClick={() => onDecide(c.rule_ids, [])}>
          {c.rule_ids.length > 2 ? `Keep all ${c.rule_ids.length} (they apply to different cases)` : "Keep both (they apply to different cases)"}
        </Button>
      )}
    </section>
  );
}

export function ExtractionCheck({ draft, log, canAct, busy, whyId, onDecide, lines, onRule, folded = false }: Props): React.JSX.Element | null {
  const headId = useId();
  const conflicts = draft.conflicts ?? [];
  const pieces = log?.pieces ? log : null;
  if (folded) {
    if (!pieces) return null;
    const c = pieces.coverage ?? {};
    const asked = (c.rules ?? 0) + (c.none ?? 0) + (c["not answered"] ?? 0);
    const q = pieces.pieces ? Math.round(asked / pieces.pieces) : 0;
    const n = draft.rules_file.rules.length;
    return (
      <details className="wb-xcheck folded">
        <summary>
          <h2 id={headId}>How the AI read the bill</h2>
          <span>{`${pieces.pieces} pieces × ${q} questions = ${asked} answers; ${c.rules ?? 0} answers held rules, ${n} rules in all (one answer can hold several)`}</span>
        </summary>
        <section aria-labelledby={headId}>
          <Coverage log={pieces} />
          <ByQuestion log={pieces} />
          <NoRule log={pieces} />
        </section>
      </details>
    );
  }
  if (!pieces && !conflicts.length) return null;
  const open = conflicts.filter((c) => !c.resolved).length;
  return (
    <section className="wb-xcheck" aria-labelledby={headId}>
      <h2 id={headId}>AI extraction check</h2>
      {pieces ? <Coverage log={pieces} /> : null}
      {pieces ? <ByQuestion log={pieces} /> : null}
      {pieces ? <NoRule log={pieces} /> : null}
      {conflicts.length ? (
        <>
          <p className={open ? "warn" : "ok"}>
            {open ? `${open} conflicts need a decision before the rules can be committed.` : "Every conflict is decided."}
          </p>
          {conflicts.map((c) => (
            <ConflictCard key={`${c.section}|${c.field}|${c.rule_ids.join(",")}`} c={c} rules={draft.rules_file.rules} canAct={canAct} busy={busy} whyId={whyId} onDecide={onDecide} lines={lines} onRule={onRule} />
          ))}
        </>
      ) : null}
    </section>
  );
}
