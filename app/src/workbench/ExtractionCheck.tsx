// The AI extraction check at the top of the review page: how many bill pieces and cited questions the model was asked, how many
// answers held rules, none or nothing usable, every question not answered, and a card per conflict (rules of one statute section giving
// one field different values). A conflict is never approved by default: a named reviewer keeps one value or keeps both. Made by the lead
// for step 4 of the extraction proof plan (2026-11-23).
import { useId, useState } from "react";
import type { CompileLog, DraftView, Rule } from "../api/workbench";
import { Button } from "../kit/Controls";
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
};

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

function ConflictCard({ c, rules, canAct, busy, whyId, onDecide }: { c: Conflict; rules: Rule[]; canAct: boolean; busy: boolean; whyId: string; onDecide: Props["onDecide"] }): React.JSX.Element {
  const headId = useId();
  const of = rules.filter((r) => c.rule_ids.includes(r.id));
  const off = !canAct || busy;
  const why = canAct ? undefined : whyId;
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
            <span className="wb-xclause">§ {r.citation.clause}</span>
            {r.evidence_quote ? <q>{r.evidence_quote}</q> : null}
            {c.resolved ? null : (
              <Button kind="secondary" size="m" disabled={off} aria-describedby={why} onClick={() => onDecide([r.id], c.rule_ids.filter((x) => x !== r.id))}>
                Keep this value ({r.id})
              </Button>
            )}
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

export function ExtractionCheck({ draft, log, canAct, busy, whyId, onDecide }: Props): React.JSX.Element | null {
  const headId = useId();
  const conflicts = draft.conflicts ?? [];
  const pieces = log?.pieces ? log : null;
  if (!pieces && !conflicts.length) return null;
  const open = conflicts.filter((c) => !c.resolved).length;
  return (
    <section className="wb-xcheck" aria-labelledby={headId}>
      <h2 id={headId}>AI extraction check</h2>
      {pieces ? <Coverage log={pieces} /> : null}
      {conflicts.length ? (
        <>
          <p className={open ? "warn" : "ok"}>
            {open ? `${open} conflicts need a decision before the rules can be committed.` : "Every conflict is decided."}
          </p>
          {conflicts.map((c) => (
            <ConflictCard key={`${c.section}|${c.field}|${c.rule_ids.join(",")}`} c={c} rules={draft.rules_file.rules} canAct={canAct} busy={busy} whyId={whyId} onDecide={onDecide} />
          ))}
        </>
      ) : null}
    </section>
  );
}
