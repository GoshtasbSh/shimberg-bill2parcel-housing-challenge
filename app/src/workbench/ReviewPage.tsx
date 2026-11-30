// Review rules (/workbench/projects/:id/review): W3 on the desktop (review bar, clause text, rule queue with the focused rule) with the
// W3c commit dialog, the W3d reject dialog and the W3e edit panel, and M8 (one rule) at phone width. Session F5 made it (WP1: M8 shell;
// WP2: W3, the dialogs and every decision). Reads GET /projects/{id}, /draft, /rules, /runs, /jobs, /layers; writes PATCH /draft/rules/{rule_id}
// and POST /rules/commit with base_hash from the last DraftView. One rule at a time by a named reviewer: there is no bulk approval.
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ApiError, type BillLine, type CompileLog, type DraftView, type QuestionList, type RuleOptions, type Job, type LayerOut, type Project, type Rule, type RulesVersion, type RunSummary } from "../api/workbench";
import { Button } from "../kit/Controls";
import { ClauseQuote } from "../kit/Evidence";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { GlyphText } from "../kit/GlyphText";
import { Brand } from "../kit/Marks";
import { designOr, designTexts, FIGMA, keyer, setFigmaState, useApi, useLoad } from "./client";
import { COPY, FIGMA_COPY, NAV, NEW_COPY, ratingLine, REVIEW } from "./copy";
import { Modal } from "./Modal";
import { sideState } from "./ProjectPage";
import { vocabGloss } from "../api/vocab";
import { type Meaning, approveBody, commitBody, QUEUE_ORDER_NOTE, editBody, fieldErrors, nextMinor, OTHER, parseValue, pendingRuleIds, queueOrder, REJECT_REASONS, rejectBody, rejectReason, reviewerOk, valueText } from "./review";
import { Shell, SideMenu, trayFor } from "./Shell";
import { Empty, ErrorBox, ErrorState, Pending } from "./states";
import { BillReader } from "./BillReader";
import { ScrollReview } from "./ScrollReview";
import { ExtractionCheck } from "./ExtractionCheck";
import { MeaningFields } from "./MeaningFields";
import { buildQuestions, decisionCount, stableOrder } from "./byQuestion";
import { QuestionNav, QuestionReview } from "./QuestionReview";
import "./workbench.css";

type Data = {
  project: Project;
  draft: DraftView | null;
  rules: RulesVersion[];
  runs: RunSummary[];
  jobs: Job[];
  layers: LayerOut[] | null;
  log: CompileLog | null;
  options: RuleOptions | null;
  lines?: BillLine[] | null;
  questions?: QuestionList | null;
};
type K = (p?: string) => string | undefined;
type DialogKind = "commit" | "reject" | "edit";
/** The figma frame and state_id each dialog is (routes.json, links.json W3 -> W3c / W3d / W3e). */
const DIALOG_FRAME: Record<DialogKind, { frame: string; state: string }> = {
  commit: { frame: "w3c", state: "commit-dialog" },
  reject: { frame: "w3d", state: "reject-dialog" },
  edit: { frame: "w3e", state: "edit-panel" },
};
const PHONE = "(max-width: 480px)";
/** DC-3: the model's own rating always carries this gloss (the live line prints it; the frames' text says the same). */
const GLOSS = vocabGloss("terms", "confidence");

function usePhone(): boolean {
  const [phone, set] = useState(() => typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(PHONE);
    const on = (): void => set(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return phone;
}

/** A call whose 404 or 409 means "not there yet" (no draft): null instead of an error. */
async function absent<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 409)) return null;
    throw e;
  }
}

const total = (d: DraftView) => Object.values(d.counts).reduce((a, b) => a + b, 0);
const STATUS: Record<string, { text: string; tone: string }> = {
  pending: { text: REVIEW.pending, tone: "warn" },
  approved: { text: REVIEW.approved, tone: "ok" },
  edited: { text: NEW_COPY.edited, tone: "stamp" },
  rejected: { text: NEW_COPY.rejected, tone: "warn" },
};
const statusOf = (r: Rule) => STATUS[r.status] ?? { text: r.status, tone: "" };
/** Figma mode: a chip's tone from the frame text it draws. */
function toneOf(text: string): string {
  if (/NOT FOUND/.test(text)) return "bad";
  if (/^Pending/.test(text)) return "warn";
  if (/edited/i.test(text)) return "stamp";
  if (/^Approved/.test(text)) return "ok";
  if (/^Rejected/.test(text)) return "warn";
  return "";
}
/** What the Read check is bound to: it clears when the bill text or this rule changes. */
const readSig = (rule: Rule, project: Project) => `${project.bill?.sha256 ?? ""}|${JSON.stringify({ ...rule, reviewer: null, reviewed_at: null, status: null })}`;

/** The reviewer TextField: page memory only (React state), never stored, logged or put in a URL. */
function ReviewerField({ value, onChange, whyId, error }: { value: string; onChange: (v: string) => void; whyId: string; error: string[] }): React.JSX.Element {
  const id = useId();
  const valid = reviewerOk(value);
  return (
    <div className={`wb-rev${FIGMA ? " abs" : ""}`}>
      <label htmlFor={id}>{NEW_COPY.reviewerName}</label>
      <input id={id} type="text" autoComplete="off" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} aria-invalid={error.length ? true : undefined} aria-describedby={!valid || error.length ? whyId : undefined} />
      {!valid && !FIGMA ? <p className="wb-why" id={whyId}>{NEW_COPY.needReviewer}</p> : null}
      {valid && !error.length && !FIGMA ? <p className="wb-why ok" role="status">{NEW_COPY.reviewerSet(value.trim())}</p> : null}
      {error.length && valid ? <p className="wb-why bad" id={whyId}>{error.join(" ")}</p> : null}
    </div>
  );
}

/** The Read check (W3 "Read", M8 "I have read the clause and the value"); live it is a real checkbox, it gates Approve. */
function ReadCheck({ k, base, label, note, checked, onChange }: { k: K; base: string; label: string; note?: string; checked: boolean; onChange: (v: boolean) => void }): React.JSX.Element {
  const Check = FIGMA_ICONS.check;
  return (
    <label className="wb-read" {...fk(k(base))}>
      <span className="wb-cbwrap">
        <input type="checkbox" className="wb-cb" checked={checked} onChange={(e) => onChange(e.target.checked)} {...fk(k(`${base}/${FIGMA && !note ? "Rectangle" : "Frame"}[0]`))} />
        {checked ? <Check size={12} aria-hidden="true" {...fk(k(`${base}/Frame[0]/Icon/check[0]`))} /> : null}
      </span>
      <span {...fk(k(`${base}/${label}[0]`))}>{label}</span>
      {note ? <span className="wb-readnote" {...fk(k(`${base}/${note}[0]`))}>{note}</span> : null}
    </label>
  );
}

function Chip({ k, at, text, tone, size = "s" }: { k: K; at: string; text: string; tone: string; size?: "s" | "m" | "p" }): React.JSX.Element {
  return (
    <span className={`wb-chip ${size}${tone ? ` ${tone}` : ""}`} {...fk(k(at))}>
      <span {...fk(k(`${at}/${text}[0]`))}><GlyphText text={text} /></span>
    </span>
  );
}

// ---------------------------------------------------------------------------------------------------------------------------- W3 parts

const C = "Main[0]/Content[0]";
const RB = `${C}/Review bar[0]`;
const F0 = `${C}/Frame[0]`;
const CT = `${F0}/Clause text[0]`;
const Q = `${F0}/Rule queue[0]`;
const FR = `${Q}/Focused rule[0]`;

/** Figma mode: the clause text the frame draws (no API serves the bill text by line; TEAM NOTE). Live: the focused rule's quote. */
function ClausePanel({ frame, k, rule, bill }: { frame: string; k: K; rule: Rule | null; bill: string }): React.JSX.Element {
  if (!FIGMA) {
    const c = rule?.citation;
    return (
      <section className="wb-clause" aria-label={c ? `§ ${c.clause}` : NAV.review}>
        {rule?.evidence_quote && c ? (
          <ClauseQuote section={`§ ${c.clause}`} source={c.line_start && c.line_end ? `${bill}, lines ${c.line_start} to ${c.line_end}` : bill} quote={`“${rule.evidence_quote}”`} review={c.line_start && c.line_end ? REVIEW.quoteLines(c.line_start, c.line_end) : NEW_COPY.quoteChecked} />
        ) : (
          <p className="wb-readnote">{NEW_COPY.quoteNotChecked}</p>
        )}
      </section>
    );
  }
  const head = designOr(frame, CT, "");
  const lines: Array<{ i: number; texts: string[]; chip: string | null }> = [];
  for (let i = 0; ; i++) {
    const texts = designTexts(frame, `${CT}/Frame[0]/Frame[${i}]`).map((t) => t.value);
    if (!texts.length) break;
    const chip = designTexts(frame, `${CT}/Frame[0]/Frame[${i}]/Frame[0]`)[0]?.value ?? null;
    // The frame marks a subsection start "(b) ..." that no rule covers with "no rule drafted" (frame copy, not in the design fixture).
    if (!chip && /^\(/.test(texts[1] ?? "")) texts.push(FIGMA_COPY.noRule);
    lines.push({ i, texts, chip });
  }
  const from = rule?.citation.line_start ?? -1;
  const to = rule?.citation.line_end ?? -1;
  let covered = false;
  return (
    <section className="wb-clause drawn" aria-label={head} {...fk(k(CT))}>
      <p className="wb-clhead" {...fk(k(`${CT}/${head}[0]`))}>{head}</p>
      <ol className="wb-cllines" {...fk(k(`${CT}/Frame[0]`))}>
        {lines.map(({ i, texts, chip }) => {
          const [no, text, note] = texts;
          if (chip) covered = true;
          if (note) covered = false;
          const n = Number(no);
          const focus = n >= from && n <= to;
          const lk = `${CT}/Frame[0]/Frame[${i}]`;
          const cls = `wb-clline${focus ? " focus" : ""}${covered ? " covered" : " open"}`;
          return (
            <li key={i} className={cls} {...fk(k(lk))}>
              <span className="wb-clbar" aria-hidden="true" {...fk(k(`${lk}/Rectangle[0]`))} />
              <span className="wb-clno" {...fk(k(`${lk}/${no}[0]`))}>{no}</span>
              <span className="wb-cltext" {...fk(k(`${lk}/${text}[0]`))}>{text}</span>
              {note ? <span className="wb-clnote" {...fk(k(`${lk}/${note}[0]`))}>{note}</span> : null}
              {chip ? <span className={`wb-clchip${focus ? " focus" : ""}`} {...fk(k(`${lk}/Frame[0]`))}><span {...fk(k(`${lk}/Frame[0]/${chip}[0]`))}>{chip}</span></span> : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

type Acts = { canAct: boolean; whyId: string; busy: boolean; read: boolean; setRead: (v: boolean) => void; approve: () => void; open: (kind: DialogKind) => void };

/** anchor=false (the M8 review disclosure's copy, F5r WP-C run 3): no id, so the phone card keeps the only rule-<id> anchor. */
function FocusedRule({ frame, k, rule, acts, anchor = true }: { frame: string; k: K; rule: Rule; acts: Acts; anchor?: boolean }): React.JSX.Element {
  const headId = useId();
  const st = statusOf(rule);
  const pill = st.text;
  const title = rule.note ?? rule.field;
  const c = rule.citation;
  const live: Array<[string, string]> = [[NEW_COPY.value, valueText(rule)]];
  const scope = [...(rule.narrowing?.zoning_classes ?? []), ...(rule.narrowing?.use_codes ?? [])];
  if (scope.length) live.push([REVIEW.appliesTo, scope.join(", ")]);
  if (rule.lookup_table) live.push([NEW_COPY.lookupTable, rule.lookup_table]);
  const rows: Array<[string, string]> = FIGMA
    ? [
        [NEW_COPY.value, valueText(rule)],
        [REVIEW.appliesTo, FIGMA_COPY.appliesTo],
        [FIGMA_COPY.direction, FIGMA_COPY.directionValue],
        [FIGMA_COPY.coverage, designOr(frame, `${FR}/Frame[1]/Frame[3]`, "")],
      ]
    : live;
  const quote = designOr(frame, `${FR}/Frame[2]`, rule.evidence_quote ? (c.line_start && c.line_end ? REVIEW.quoteLines(c.line_start, c.line_end) : NEW_COPY.quoteChecked) : NEW_COPY.quoteNotChecked);
  const rating = FIGMA ? FIGMA_COPY.ratingW3 : ratingLine(rule.confidence);
  const label = (i: number, live: string) => (FIGMA ? FIGMA_COPY.buttons[i] : live);
  const Ok = FIGMA_ICONS["check-circle"];
  const Alert = FIGMA_ICONS.alert;
  const why = acts.canAct ? undefined : acts.whyId;
  const lookup = FIGMA ? FIGMA_COPY.openLookup : undefined;
  return (
    <section className="wb-focus" aria-labelledby={headId} data-rule-id={rule.id} id={anchor ? `rule-${rule.id}` : undefined} {...fk(k(FR))}>
      <div className="wb-fhead" {...fk(k(`${FR}/Frame[0]`))}>
        <span className="wb-fid" {...fk(k(`${FR}/Frame[0]/Frame[0]`))}><span {...fk(k(`${FR}/Frame[0]/Frame[0]/${rule.id}[0]`))}>{rule.id}</span></span>
        <span className="wb-ffield" {...fk(k(`${FR}/Frame[0]/${rule.field}[0]`))}>{rule.field}</span>
        <span className="wb-fill" aria-hidden="true" />
        {/* The frames draw the pending pill at 13 px (W3) and a decided one at 12 px (W3c). */}
        <Chip k={k} at={`${FR}/Frame[0]/Frame[2]`} text={pill} tone={FIGMA ? toneOf(pill) : st.tone} size={rule.status === "pending" ? "m" : "p"} />
      </div>
      <h2 className="wb-ftitle" id={headId}><span className="sr">{rule.id}: </span><span {...fk(k(`${FR}/${title}[0]`))}>{title}</span></h2>
      {rows.length ? (
        <dl className="wb-fdl" {...fk(k(`${FR}/Frame[1]`))}>
          {rows.map(([dt, dd], j) => (
            <div key={j} {...fk(k(`${FR}/Frame[1]/Frame[${j}]`))}>
              <dt {...fk(k(`${FR}/Frame[1]/Frame[${j}]/${dt}[0]`))}>{dt}</dt>
              <dd {...fk(k(`${FR}/Frame[1]/Frame[${j}]/${dd}[0]`))}><GlyphText text={dd} /></dd>
            </div>
          ))}
        </dl>
      ) : null}
      <p className={`wb-fquote${rule.evidence_quote ? "" : " no"}`} {...fk(k(`${FR}/Frame[2]`))}>
        {rule.evidence_quote ? <Ok size={14} {...fk(k(`${FR}/Frame[2]/Icon/check-circle[0]`))} /> : null}
        <span {...fk(k(`${FR}/Frame[2]/${quote}[0]`))}>{quote}</span>
      </p>
      <p className="wb-frating" title={GLOSS} {...fk(k(`${FR}/Frame[3]`))}>
        <Alert size={16} {...fk(k(`${FR}/Frame[3]/Icon/alert[0]`))} />
        <span {...fk(k(`${FR}/Frame[3]/${rating}[0]`))}>{rating}</span>
      </p>
      {/* Team lead 2026-11-23: live, a rule is approved by default unless rejected or edited, so no Read box and no Approve button. */}
      {FIGMA ? <ReadCheck k={k} base={`${FR}/Frame[4]`} label={REVIEW.read} note={REVIEW.readNote} checked={acts.read} onChange={acts.setRead} /> : null}
      <div className="wb-facts" {...fk(k(`${FR}/Frame[5]`))}>
        {FIGMA ? (
          <Button kind="primary" size="m" disabled={false} aria-describedby={why} onClick={acts.approve} figmaKey={k(`${FR}/Frame[5]/Button[0]`)}>
            <span className="wb-pre" {...fk(k(`${FR}/Frame[5]/Button[0]/Label[0]`))}>{label(0, COPY.approve)}</span>
          </Button>
        ) : null}
        <Button kind="secondary" size="m" disabled={!FIGMA && (!acts.canAct || acts.busy)} aria-describedby={why} onClick={() => acts.open("edit")} figmaKey={k(`${FR}/Frame[5]/Button[1]`)}>
          <span className="wb-pre" {...fk(k(`${FR}/Frame[5]/Button[1]/Label[0]`))}>{label(1, COPY.edit)}</span>
        </Button>
        <Button kind="secondary" size="m" disabled={!FIGMA && (!acts.canAct || acts.busy)} aria-describedby={why} onClick={() => acts.open("reject")} figmaKey={k(`${FR}/Frame[5]/Button[2]`)}>
          <span className="wb-pre" {...fk(k(`${FR}/Frame[5]/Button[2]/Label[0]`))}>{label(2, COPY.reject)}</span>
        </Button>
        {lookup ? (
          <>
            <span className="wb-fill" aria-hidden="true" />
            <Button kind="ghost" size="m" figmaKey={k(`${FR}/Frame[5]/Button[3]`)}><span {...fk(k(`${FR}/Frame[5]/Button[3]/Label[0]`))}>{lookup}</span></Button>
          </>
        ) : null}
      </div>
    </section>
  );
}

function QueueRow({ frame, k, i, rule, onFocus, anchor = true }: { frame: string; k: K; i: number; rule: Rule; onFocus: () => void; anchor?: boolean }): React.JSX.Element {
  const at = `${Q}/Frame[${i}]`;
  const st = statusOf(rule);
  const live = [...(rule.evidence_quote ? [] : [{ text: NEW_COPY.quoteNotChecked, tone: "bad" }]), st];
  // Figma mode: the frame's chip words (copy) plus the drawn value change of an edited rule (design fixture text).
  const drawn = [
    ...(rule.evidence_quote ? [] : [FIGMA_COPY.quoteNotFound]),
    ...[1, 2].map((j) => designTexts(frame, `${at}/Frame[${j}]`)[0]?.value).filter((t): t is string => !!t),
    rule.status === "edited" ? FIGMA_COPY.edited : st.text,
  ];
  const chips = FIGMA ? drawn.map((text) => ({ text, tone: toneOf(text) })) : live;
  // The box is ticked for an accepted rule (approved or edited); a rejected one keeps the empty box (W3c R-22).
  const done = rule.status === "approved" || rule.status === "edited";
  const Check = FIGMA_ICONS.check;
  const label = rule.note ?? rule.field;
  return (
    <li>
      <button type="button" className="wb-qrow" data-rule-id={rule.id} id={anchor ? `rule-${rule.id}` : undefined} onClick={onFocus} {...fk(k(at))}>
        <span className={`wb-qbox${done ? " on" : ""}`} aria-hidden="true" {...fk(k(`${at}/Frame[0]`))}>{done ? <Check size={12} {...fk(k(`${at}/Frame[0]/Icon/check[0]`))} /> : null}</span>
        <span className="wb-qid" {...fk(k(`${at}/${rule.id}[0]`))}>{rule.id}</span>
        <span className="wb-qlabel"><span {...fk(k(`${at}/${label}[0]`))}><GlyphText text={label} /></span></span>
        {chips.map((c, j) => <Chip key={j} k={k} at={`${at}/Frame[${j + 1}]`} text={c.text} tone={c.tone} size={j === chips.length - 1 ? "p" : "s"} />)}
      </button>
    </li>
  );
}

// ------------------------------------------------------------------------------------------------------------------------------ dialogs

type DlgProps = { frame: string; k: K; busy: boolean; error: unknown; onClose: () => void; onPending: (id: string) => void; ruleIds: string[] };

/** The API refusal inside a dialog: reason and items as sent, minus the 422 field items the dialog shows under their own field. */
function DialogError({ error, ruleIds, onPending, inline = [] }: { error: unknown; ruleIds: string[]; onPending: (id: string) => void; inline?: string[] }): React.JSX.Element | null {
  if (!error) return null;
  const general = error instanceof ApiError && error.status === 422 ? error.items.filter((i) => !inline.some((f) => i.startsWith(`body.${f}: `))) : null;
  const ids = error instanceof ApiError && error.code === "rules_pending" ? pendingRuleIds(error.items, ruleIds) : [];
  const shown = general && error instanceof ApiError ? new ApiError(error.status, { code: error.code, reason: error.reason, items: general }) : error;
  return (
    <div className="wb-dlgerr">
      <ErrorBox error={shown} compact />
      {ids.length ? (
        <p className="wb-plinks">
          {NEW_COPY.pendingLinks}{" "}
          {ids.map((id, n) => (
            <span key={id}>
              {n ? ", " : ""}
              <a href={`#rule-${id}`} onClick={(e) => { e.preventDefault(); onPending(id); }}>{id}</a>
            </span>
          ))}
        </p>
      ) : null}
    </div>
  );
}

function Actions({ k, at, cancel, okLabel, okDisabled, onOk, onCancel }: { k: K; at: string; cancel: string; okLabel: string; okDisabled: boolean; onOk: () => void; onCancel: () => void }): React.JSX.Element {
  return (
    <div className="wb-dlgacts" {...fk(k(at))}>
      <span className="wb-fill" aria-hidden="true" />
      <Button kind="secondary" onClick={onCancel} figmaKey={k(`${at}/Button[0]`)}><span {...fk(k(`${at}/Button[0]/Label[0]`))}>{cancel}</span></Button>
      <Button kind="primary" onClick={onOk} disabled={okDisabled} figmaKey={k(`${at}/Button[1]`)}><span {...fk(k(`${at}/Button[1]/Label[0]`))}>{okLabel}</span></Button>
    </div>
  );
}

function CommitDialog({ frame, k, busy, error, onClose, onPending, ruleIds, draft, version, reviewer, onCommit }: DlgProps & { draft: DraftView; version: string; reviewer: string; onCommit: (note: string) => void }): React.JSX.Element {
  const noteId = useId();
  const errId = useId();
  const designNote = designTexts(frame, "Dialog[0]/Frame[1]")[0]?.value ?? "";
  const [note, setNote] = useState(designNote);
  const title = designOr(frame, "Dialog[0]", REVIEW.commitRules(version));
  const counts = draft.counts;
  const totals: Array<[string, string]> = [
    [String(counts.approved ?? 0), REVIEW.totals[0]],
    [String(counts.edited ?? 0), FIGMA ? REVIEW.totals[1] : NEW_COPY.totalEdited],
    [String(counts.rejected ?? 0), REVIEW.totals[2]],
    [String(counts.pending ?? 0), FIGMA ? REVIEW.totals[3] : NEW_COPY.defaultTotal],
  ];
  const pending = counts.pending ?? 0;
  const openConflicts = (draft.conflicts ?? []).filter((c) => !c.resolved).length;
  const line = FIGMA
    ? FIGMA_COPY.reviewerLine
    : pending
      ? NEW_COPY.defaultLine(pending, counts.approved ?? 0, counts.edited ?? 0, counts.rejected ?? 0, reviewer.trim())
      : NEW_COPY.reviewerLine(reviewer.trim());
  const noteErr = fieldErrors(error).note ?? [];
  const ok = designOr(frame, "Dialog[0]/Frame[2]/Button[1]", REVIEW.commitV(version));
  return (
    <Modal title={title} onClose={onClose} k={k} scrim="black">
      <ul className="wb-totals" aria-label={NEW_COPY.decisions} {...fk(k("Dialog[0]/Frame[0]"))}>
        {totals.map(([n, label], j) => (
          <li key={j} {...fk(k(`Dialog[0]/Frame[0]/Frame[${j}]`))}>
            <strong {...fk(k(`Dialog[0]/Frame[0]/Frame[${j}]/${n}[0]`))}>{n}</strong>
            <span {...fk(k(`Dialog[0]/Frame[0]/Frame[${j}]/${label}[0]`))}>{label}</span>
          </li>
        ))}
      </ul>
      <label className="wb-dlglabel" htmlFor={noteId} {...fk(k(`Dialog[0]/${REVIEW.changelogNote}[0]`))}>{REVIEW.changelogNote}</label>
      {FIGMA ? (
        <div className="wb-ta note" id={noteId} {...fk(k("Dialog[0]/Frame[1]"))}><span {...fk(k(`Dialog[0]/Frame[1]/${note}[0]`))}>{note}</span></div>
      ) : (
        <textarea id={noteId} className="wb-ta note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} aria-invalid={noteErr.length ? true : undefined} aria-describedby={noteErr.length ? errId : undefined} />
      )}
      {noteErr.length ? <p className="wb-why bad" id={errId}>{noteErr.join(" ")}</p> : null}
      <p className="wb-dlgsmall" {...fk(k(`Dialog[0]/${line}[0]`))}>{line}</p>
      {/* Step 4 of the extraction proof plan: rules in an open conflict are never approved by default; the commit waits for them. */}
      {!FIGMA && openConflicts ? <p className="wb-why bad">{`${openConflicts} conflicts are not decided yet; their rules are not approved by default, so the commit will be refused until you decide them in the AI extraction check.`}</p> : null}
      <DialogError error={error} ruleIds={ruleIds} onPending={onPending} inline={["note"]} />
      <Actions k={k} at="Dialog[0]/Frame[2]" cancel={REVIEW.cancel} okLabel={ok} okDisabled={!FIGMA && (busy || note.length === 0)} onOk={() => onCommit(note)} onCancel={onClose} />
    </Modal>
  );
}

function RejectDialog({ frame, k, busy, error, onClose, onPending, ruleIds, rule, onReject }: DlgProps & { rule: Rule; onReject: (reason: string) => void }): React.JSX.Element {
  const name = useId();
  const noteId = useId();
  const [choice, setChoice] = useState<string | null>(FIGMA ? REJECT_REASONS[0] : null);
  const [note, setNote] = useState("");
  const title = designOr(frame, "Dialog[0]", REVIEW.rejectTitle(rule.id));
  const sub = FIGMA ? FIGMA_COPY.rejectSub : `${rule.note ?? rule.field}${rule.evidence_quote ? "" : ` · ${NEW_COPY.quoteNotChecked}`}`;
  const legend = REVIEW.reasonRequired;
  const after = FIGMA ? FIGMA_COPY.rejectAudit : NEW_COPY.rejectSaved;
  const reason = rejectReason(choice, note);
  const ok = designOr(frame, "Dialog[0]/Frame[5]/Button[1]", REVIEW.rejectButton(rule.id));
  return (
    <Modal title={title} onClose={onClose} k={k}>
      <p className="wb-dlgsub" {...fk(k(`Dialog[0]/${sub}[0]`))}>{sub}</p>
      <fieldset className="wb-radios">
        <legend className="wb-dlglabel" {...fk(k(`Dialog[0]/${legend}[0]`))}>{legend}</legend>
        {REJECT_REASONS.map((r, j) => {
          const text = r;
          return (
            <label key={r} className="wb-radio" {...fk(k(`Dialog[0]/Frame[${j}]`))}>
              <input type="radio" name={name} value={r} checked={choice === r} onChange={() => setChoice(r)} {...fk(k(`Dialog[0]/Frame[${j}]/Ellipse[0]`))} />
              <span {...fk(k(`Dialog[0]/Frame[${j}]/${text}[0]`))}>{text}</span>
            </label>
          );
        })}
      </fieldset>
      {choice === OTHER && !FIGMA ? (
        <>
          <label className="wb-dlglabel" htmlFor={noteId}>{NEW_COPY.otherNote}</label>
          <textarea id={noteId} className="wb-ta" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
        </>
      ) : null}
      <p className="wb-dlgsmall" {...fk(k(`Dialog[0]/${after}[0]`))}>{after}</p>
      <DialogError error={error} ruleIds={ruleIds} onPending={onPending} />
      <Actions k={k} at="Dialog[0]/Frame[5]" cancel={REVIEW.cancel} okLabel={ok} okDisabled={!FIGMA && (busy || !reason)} onOk={() => reason && onReject(reason)} onCancel={onClose} />
    </Modal>
  );
}

function EditDialog({ frame, k, busy, error, onClose, onPending, ruleIds, rule, options, onSave }: DlgProps & { rule: Rule; options: RuleOptions | null; onSave: (value: string, unit: string | null, meaning: Meaning, reason: string) => void }): React.JSX.Element {
  const fieldId = useId();
  const valueId = useId();
  const unitId = useId();
  const whyId = useId();
  const sentId = useId();
  const [value, setValue] = useState(rule.value === null ? "" : String(rule.value));
  const [unit, setUnit] = useState(rule.unit);
  const [meaning, setMeaning] = useState<Meaning>({});
  const [why, setWhy] = useState(FIGMA ? FIGMA_COPY.why : "");
  const title = designOr(frame, "Dialog[0]", REVIEW.editTitle(rule.id, rule.field));
  const diffTop = FIGMA ? [...FIGMA_COPY.diffField, ...designTexts(frame, "Dialog[0]/Frame[0]/Frame[0]").map((t) => t.value)] : [`− value: ${valueText(rule)}`];
  const diffLast = FIGMA ? (designTexts(frame, "Dialog[0]/Frame[0]")[0]?.value ?? "") : `+ value: ${valueText({ value: parseValue(value), unit })}`;
  const field = FIGMA ? FIGMA_COPY.fieldNew : rule.field;
  const saveNote = FIGMA ? FIGMA_COPY.saveNote : NEW_COPY.editSaveNote;
  const fieldErr = fieldErrors(error);
  const ok = REVIEW.saveEdit;
  const line = (t: string, key: string) => <p key={key} className={`wb-diffl ${t.startsWith("+") ? "add" : "del"}`} {...fk(k(`${key}/${t}[0]`))}>{t}</p>;
  return (
    <Modal title={title} onClose={onClose} k={k} className="edit">
      <div className="wb-diff" {...fk(k("Dialog[0]/Frame[0]"))}>
        <div className="wb-diffg" {...fk(k("Dialog[0]/Frame[0]/Frame[0]"))}>{diffTop.map((t) => line(t, "Dialog[0]/Frame[0]/Frame[0]"))}</div>
        {line(diffLast, "Dialog[0]/Frame[0]")}
      </div>
      {FIGMA || !options ? <label className="wb-dlglabel" htmlFor={fieldId} {...fk(k(`Dialog[0]/${REVIEW.field}[0]`))}>{REVIEW.field}</label> : null}
      {FIGMA ? (
        <div className="wb-ta mono" id={fieldId} {...fk(k("Dialog[0]/Frame[1]"))}><span {...fk(k(`Dialog[0]/Frame[1]/${field}[0]`))}>{field}</span></div>
      ) : options ? null : (
        <input id={fieldId} className="wb-ta mono" type="text" readOnly value={field} />
      )}
      {/* Step 7 of the extraction proof plan: field, op, zoning limit and distance column (live only, with the options loaded). */}
      {!FIGMA && options ? (
        <MeaningFields
          rule={rule}
          options={options}
          onChange={(m, u) => {
            setMeaning(m);
            if (u !== null) setUnit(u);
          }}
        />
      ) : null}
      {!FIGMA ? (
        <div className="wb-dlgrow">
          <div>
            <label className="wb-dlglabel" htmlFor={valueId}>{NEW_COPY.value}</label>
            <input id={valueId} className="wb-ta" type="text" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} aria-invalid={fieldErr.value ? true : undefined} aria-describedby={fieldErr.value ? `${valueId}-e` : undefined} />
            {fieldErr.value ? <p className="wb-why bad" id={`${valueId}-e`}>{fieldErr.value.join(" ")}</p> : null}
          </div>
          <div>
            <label className="wb-dlglabel" htmlFor={unitId}>{NEW_COPY.unit}</label>
            <input id={unitId} className="wb-ta" type="text" autoComplete="off" value={unit} onChange={(e) => setUnit(e.target.value)} aria-invalid={fieldErr.unit ? true : undefined} aria-describedby={fieldErr.unit ? `${unitId}-e` : undefined} />
            {fieldErr.unit ? <p className="wb-why bad" id={`${unitId}-e`}>{fieldErr.unit.join(" ")}</p> : null}
          </div>
        </div>
      ) : null}
      <label className="wb-dlglabel" htmlFor={whyId} {...fk(k(`Dialog[0]/${REVIEW.why}[0]`))}>{REVIEW.why}</label>
      {FIGMA ? (
        <div className="wb-ta why" id={whyId} {...fk(k("Dialog[0]/Frame[2]"))}><span {...fk(k(`Dialog[0]/Frame[2]/${why}[0]`))}>{why}</span></div>
      ) : (
        <>
          <textarea id={whyId} className="wb-ta" rows={2} value={why} onChange={(e) => setWhy(e.target.value)} aria-describedby={sentId} />
          <p className="wb-why" id={sentId}>{NEW_COPY.editReasonSent}</p>
        </>
      )}
      <p className="wb-dlgsmall warn" {...fk(k(`Dialog[0]/${saveNote}[0]`))}>{saveNote}</p>
      <DialogError error={error} ruleIds={ruleIds} onPending={onPending} inline={["value", "unit"]} />
      <Actions k={k} at="Dialog[0]/Frame[3]" cancel={REVIEW.cancel} okLabel={ok} okDisabled={!FIGMA && busy} onOk={() => onSave(value, unit === "" ? null : unit, meaning, FIGMA ? "" : why.trim())} onCancel={onClose} />
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------------------------------------ M8 phone

const PHONE_NAV: Array<{ label: string; icon: keyof typeof FIGMA_ICONS; to: string | null }> = [
  { label: COPY.phoneNav[0], icon: "grid", to: "" },
  { label: COPY.phoneNav[1], icon: "map", to: "/review" },
  { label: COPY.phoneNav[2], icon: "file-text", to: null },
  { label: COPY.phoneNav[3], icon: "menu", to: null },
];

function PhoneRule({ rule, bill, k, acts, reader }: { rule: Rule; bill: string; k: K; acts: Acts; reader?: React.ReactNode }): React.JSX.Element {
  const c = rule.citation;
  const source = c.line_start && c.line_end ? `${bill}, lines ${c.line_start} to ${c.line_end}` : bill;
  const head = `${rule.id} · ${rule.field}`;
  const title = rule.note ?? rule.field;
  const rating = FIGMA ? FIGMA_COPY.ratingM8 : ratingLine(rule.confidence);
  const value = `Value: ${valueText(rule)}`;
  const Alert = FIGMA_ICONS.alert;
  return (
    <>
      {reader ? <div className="wbp-gap">{reader}</div> : rule.evidence_quote ? (
        <div className="wbp-gap">
          <ClauseQuote figmaKey={k("Scroll[0]/Clause quote[0]")} section={`§ ${c.clause}`} source={source} quote={`“${rule.evidence_quote}”`} review={COPY.quoteFound} />
        </div>
      ) : null}
      <article className="wbp-rule" aria-labelledby={`rule-${rule.id}`} {...fk(k("Scroll[0]/Frame[1]"))}>
        <p className="wbp-rid" {...fk(k(`Scroll[0]/Frame[1]/${head}[0]`))}>{head}</p>
        <h2 id={`rule-${rule.id}`}><span {...fk(k(`Scroll[0]/Frame[1]/${title}[0]`))}>{title}</span></h2>
        <p className="wbp-rating" title={GLOSS} {...fk(k("Scroll[0]/Frame[1]/Frame[0]"))}>
          <Alert size={14} {...fk(k("Scroll[0]/Frame[1]/Frame[0]/Icon/alert[0]"))} />
          <span {...fk(k(`Scroll[0]/Frame[1]/Frame[0]/${rating}[0]`))}>{rating}</span>
        </p>
        <p className="wbp-value" {...fk(k(`Scroll[0]/Frame[1]/${value}[0]`))}><GlyphText text={value} /></p>
        {FIGMA ? <ReadCheck k={k} base="Scroll[0]/Frame[1]/Frame[1]" label={COPY.readClause} checked={acts.read} onChange={acts.setRead} /> : null}
      </article>
    </>
  );
}

function Phone({ d, draft, rule, k, acts, reviewer, version, review, reader, live }: { d: Data; draft: DraftView; rule: Rule | null; k: K; acts: Acts; reviewer: React.ReactNode; version: string; review: React.ReactNode; reader?: React.ReactNode; live?: React.ReactNode }): React.JSX.Element {
  const base = `/workbench/projects/${encodeURIComponent(d.project.id)}`;
  const bill = d.project.bill?.metadata?.bill_number ?? d.project.title;
  const n = total(draft);
  const count = `${n - (draft.counts.pending ?? 0)} of ${n}`;
  const Chevron = FIGMA_ICONS["chevron-down"];
  const why = acts.canAct ? undefined : acts.whyId;
  const [menu, setMenu] = useState(false);
  const menuId = useId();
  const chip = useRef<HTMLButtonElement>(null);
  // Escape closes the disclosure and returns focus to the chip; while the project switcher's own list is open, Escape closes that first.
  const onMenuKey = (e: React.KeyboardEvent): void => {
    if (e.key !== "Escape" || !menu || (e.currentTarget as HTMLElement).querySelector(".wb-menu")) return;
    setMenu(false);
    chip.current?.focus();
  };
  // F5r WP-C run 3 (WCAG 1.4.10, ruling "F5 w3 on phone" (a)): the drawn page heading is the disclosure of the desktop review controls.
  const [panel, setPanel] = useState(false);
  const panelId = useId();
  const headBtn = useRef<HTMLButtonElement>(null);
  const onPanelKey = (e: React.KeyboardEvent): void => {
    if (e.key !== "Escape" || !panel) return;
    e.stopPropagation();
    setPanel(false);
    headBtn.current?.focus();
  };
  return (
    <div className="wbp" {...fk(k())}>
      <header className="wbp-top" onKeyDown={onMenuKey} {...fk(k("Phone top bar[0]"))}>
        <Brand variant="mark" figmaKey={k("Phone top bar[0]/Brand[0]")} />
        <span className="wb-tag" {...fk(k("Phone top bar[0]/Frame[0]"))}><span {...fk(k("Phone top bar[0]/Frame[0]/Workbench[0]"))}>{COPY.workbench}</span></span>
        <span className="wb-fill" aria-hidden="true" />
        {/* F5r WP-C (WCAG 1.4.10): the drawn bill chip is the disclosure of the workbench sidebar (switcher and sections). */}
        <button ref={chip} type="button" className="wbp-sel" aria-expanded={menu} aria-controls={menuId} onClick={() => setMenu((m) => !m)} {...fk(k("Phone top bar[0]/Frame[2]"))}>
          <span {...fk(k(`Phone top bar[0]/Frame[2]/${bill}[0]`))}>{bill}</span>
          {FIGMA ? <Chevron size={12} {...fk(k("Phone top bar[0]/Frame[2]/Icon/chevron-down[0]"))} /> : null}
        </button>
        {menu ? (
          <div className="wbp-menu" id={menuId}>
            <SideMenu k={() => undefined} project={d.project} active="review" side={sideState({ ...d, draft })} />
          </div>
        ) : null}
      </header>
      <main className={`wbp-body${live ? " wbp-live" : ""}`} {...fk(k("Scroll[0]"))}>
        {live ?? (<>
        <div onKeyDown={onPanelKey}>
          <div className="wbp-head" {...fk(k("Scroll[0]/Frame[0]"))}>
            <h1>
              <button ref={headBtn} type="button" className="wbp-disc" aria-expanded={panel} aria-controls={panelId} onClick={() => setPanel((p) => !p)}>
                <span {...fk(k(`Scroll[0]/Frame[0]/${NAV.review}[0]`))}>{NAV.review}</span>
              </button>
            </h1>
            <span className="wb-fill" aria-hidden="true" />
            <span className="wbp-count" {...fk(k(`Scroll[0]/Frame[0]/${count}[0]`))}>{count}</span>
          </div>
          {panel ? <div className="wbp-panel" id={panelId}>{review}</div> : null}
        </div>
        {rule ? <PhoneRule rule={rule} bill={bill} k={k} acts={acts} reader={reader} /> : <Empty text={NEW_COPY.emptyReview} />}
        {reviewer}
        {/* 1.4.10 (WP2): once every rule is decided the phone offers the same commit as the desktop review bar (no frame draws it). */}
        {!rule && !FIGMA && n > 0 ? (
          <Button kind="primary" className="wbp-commit" disabled={!acts.canAct || acts.busy} aria-describedby={why} onClick={() => acts.open("commit")}>{REVIEW.commitRules(version)}</Button>
        ) : null}
        {rule ? (
          <div className="wbp-bar" {...fk(k("Decision bar[0]"))}>
            <Button kind="secondary" disabled={!FIGMA && (!acts.canAct || acts.busy)} aria-describedby={why} onClick={() => acts.open("reject")} figmaKey={k("Decision bar[0]/Button[0]")}><span {...fk(k("Decision bar[0]/Button[0]/Label[0]"))}>{COPY.reject}</span></Button>
            <Button kind="secondary" disabled={!FIGMA && (!acts.canAct || acts.busy)} aria-describedby={why} onClick={() => acts.open("edit")} figmaKey={k("Decision bar[0]/Button[1]")}><span {...fk(k("Decision bar[0]/Button[1]/Label[0]"))}>{COPY.edit}</span></Button>
            {FIGMA ? (
              <Button kind="primary" disabled={!acts.read} aria-describedby={why} onClick={acts.approve} figmaKey={k("Decision bar[0]/Button[2]")}><span {...fk(k("Decision bar[0]/Button[2]/Label[0]"))}>{COPY.approve}</span></Button>
            ) : null}
          </div>
        ) : null}
        </>)}
      </main>
      <nav className="wbp-nav" aria-label={NEW_COPY.sections} {...fk(k("Bottom nav[0]"))}>
        {PHONE_NAV.map((nv, i) => {
          if (nv.to === null && !FIGMA) return null;
          const Glyph = FIGMA_ICONS[nv.icon];
          const ik = `Bottom nav[0]/Frame[${i}]`;
          const inner = (
            <>
              <span className="wbp-ico" {...fk(k(`${ik}/Frame[0]`))}><Glyph size={20} {...fk(k(`${ik}/Frame[0]/Icon/${nv.icon}[0]`))} /></span>
              <span {...fk(k(`${ik}/${nv.label}[0]`))}>{nv.label}</span>
            </>
          );
          return nv.to !== null ? (
            <Link key={nv.label} className="wbp-navi" to={`${base}${nv.to}`} aria-current={nv.to === "/review" ? "page" : undefined} {...fk(k(ik))}>{inner}</Link>
          ) : (
            <span key={nv.label} className="wbp-navi" {...fk(k(ik))}>{inner}</span>
          );
        })}
      </nav>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------------------------------------ the page

export default function ReviewPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const api = useApi();
  const phone = usePhone();
  const load = useLoad<Data>(async () => {
    const project = await api.getProject(id);
    const [draft, rules, runs, jobs, layers, log, options] = await Promise.all([absent(api.getDraft(id)), api.listRules(id), api.listRuns(id), api.listJobs(id), absent(api.listLayers()), absent(api.compileLog(id)), absent(api.ruleOptions())]);
    // Team lead 2026-11-25: the conflict cards show each value in its bill lines (live only; a bill that cannot be read shows quotes).
    const lines = FIGMA || !draft ? null : await api.billLines(id).then((b) => b.lines, () => null);
    // Team lead 2026-11-29: the review by question names each question (dimension, ask, source, fields, side conditions).
    const questions = FIGMA || !draft ? null : await api.questionList().catch(() => null);
    return { project, draft, rules, runs, jobs, layers, log, options, lines, questions };
  }, [api, id]);
  const [patched, setPatched] = useState<DraftView | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [focusId, setFocusId] = useState<string | null>(null);
  const [reads, setReads] = useState<Record<string, string>>({});
  const [dialog, setDialog] = useState<DialogKind | null>(null);
  const [busy, setBusy] = useState(false);
  const [dlgError, setDlgError] = useState<unknown>(null);
  const [notice, setNotice] = useState<{ error?: unknown; ok?: string } | null>(null);
  const [reviewerErr, setReviewerErr] = useState<string[]>([]);
  const [show, setShow] = useState<{ id: string; n: number } | null>(null);
  const [params, setParams] = useSearchParams();
  const whyId = useId();
  const undecidedId = useId();
  const blockedId = useId();
  const figmaRead = useRef(FIGMA && !phone); // the W3 frame draws Read checked; the M8 frame draws it unchecked
  const reload = load.reload;
  const refresh = useCallback(async (): Promise<void> => {
    await reload();
    setPatched(null);
  }, [reload]);

  const data = load.state === "ready" ? load.data : null;
  const draft = patched ?? data?.draft ?? null;
  const ordered = useMemo(() => (draft ? queueOrder(draft.rules_file.rules) : []), [draft]);
  const focused = ordered.find((r) => r.id === focusId) ?? ordered.find((r) => r.status === "pending") ?? null;
  const canAct = reviewerOk(reviewer);
  // The question order of the first build of each load stays put while decisions patch the draft (BUG-23: stable numbers, same URL q).
  const qOrder = useRef<{ data: Data; ids: string[] } | null>(null);
  const byQ = useMemo(() => {
    if (!draft || !data) return [];
    const prev = qOrder.current?.data === data ? qOrder.current.ids : null;
    const out = stableOrder(buildQuestions(draft, data.questions ?? null, data.log, data.options), prev);
    if (!prev) qOrder.current = { data, ids: out.map((q) => q.info.id) };
    return out;
  }, [draft, data]);
  const left = useMemo(() => (draft ? decisionCount(draft).total : 0), [draft]);
  const held = useMemo(() => new Set((draft?.conflicts ?? []).filter((c) => !c.resolved).flatMap((c) => c.rule_ids)), [draft]);

  if (!data) {
    const body = load.state === "pending" ? <Pending /> : <ErrorState error={load.state === "error" ? load.error : null} />;
    return phone ? <main className="wbp wbp-body">{body}</main> : <Shell frame="w3" active="review" project={null} side={{}} title={NAV.review} tray={trayFor(null)}>{body}</Shell>;
  }
  const d = data;
  const frame = FIGMA && dialog && !phone ? DIALOG_FRAME[dialog].frame : phone ? "m8" : "w3";
  const k = keyer(frame);
  const bill = d.project.bill?.metadata?.bill_number ?? d.project.title;
  const version = nextMinor(d.rules);
  const read = focused ? (figmaRead.current && FIGMA) || reads[focused.id] === readSig(focused, d.project) : false;
  const setRead = (v: boolean): void => {
    figmaRead.current = false;
    if (focused) setReads((r) => ({ ...r, [focused.id]: v ? readSig(focused, d.project) : "" }));
  };

  /** A refusal: draft_changed reloads GET /draft and shows the API message; anything else is shown where it happened. */
  const refused = async (e: unknown, inDialog: boolean): Promise<void> => {
    const err = e instanceof ApiError ? e : new ApiError(0, { code: "network", reason: e instanceof Error ? e.message : String(e), items: [] });
    setReviewerErr(err.status === 422 ? (fieldErrors(err).reviewer ?? []) : []);
    if (inDialog) setDlgError(err);
    else setNotice({ error: err });
    if (err.code === "draft_changed") await refresh();
  };
  const closeDialog = (): void => {
    setDialog(null);
    setDlgError(null);
    if (FIGMA) {
      setFigmaState(null);
      void refresh();
    }
  };
  const open = (kind: DialogKind): void => {
    if (focused) setFocusId(focused.id);
    setDlgError(null);
    setNotice(null);
    if (FIGMA && !phone) {
      // Figma mode: the dialog is its own frame (W3c, W3d, W3e); serve that frame's fixture, then open on its data.
      setFigmaState(DIALOG_FRAME[kind].state);
      void refresh().then(() => setDialog(kind));
      return;
    }
    setDialog(kind);
  };
  const patch = async (ruleId: string, body: Parameters<typeof api.patchRule>[2], inDialog: boolean): Promise<boolean> => {
    if (!draft) return false;
    setBusy(true);
    if (!inDialog) setNotice(null);
    try {
      setPatched(await api.patchRule(id, ruleId, body));
      setFocusId(null);
      return true;
    } catch (e) {
      await refused(e, inDialog);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const approve = (): void => {
    if (focused && draft) void patch(focused.id, approveBody(draft.hash, reviewer), false);
  };
  const acts: Acts = { canAct: FIGMA || canAct, whyId, busy, read, setRead, approve, open };
  const afterDialogWrite = (ok: boolean): void => {
    if (ok) closeDialog();
  };
  const commit = async (note: string): Promise<void> => {
    if (!draft) return;
    setBusy(true);
    setDlgError(null);
    try {
      const v = await api.commitRules(id, commitBody(version, note, reviewer, draft.hash, (draft.counts.pending ?? 0) > 0));
      setDialog(null);
      if (FIGMA) setFigmaState(null);
      await refresh();
      setNotice({ ok: NEW_COPY.committed(v.version) });
    } catch (e) {
      await refused(e, true);
      if (e instanceof ApiError && e.code === "version_exists") void refresh();
    } finally {
      setBusy(false);
    }
  };
  /** A conflict card's decision (step 4 of the extraction proof plan): approve the kept rules, reject the others, one PATCH at a time,
   * each on the hash the last one returned. */
  const decide = async (keep: string[], drop: string[]): Promise<void> => {
    if (!draft) return;
    setBusy(true);
    setNotice(null);
    let hash = draft.hash;
    try {
      for (const ruleId of keep) {
        const v = await api.patchRule(id, ruleId, approveBody(hash, reviewer));
        hash = v.hash;
        setPatched(v);
      }
      for (const ruleId of drop) {
        const v = await api.patchRule(id, ruleId, rejectBody(hash, reviewer, keep.length ? `conflict: kept ${keep.join(", ")}` : "AI readers disagree: rejected by the reviewer"));
        hash = v.hash;
        setPatched(v);
      }
    } catch (e) {
      await refused(e, false);
    } finally {
      setBusy(false);
    }
  };
  /** Approve several rules, one PATCH at a time on the hash the last one returned (a merged row, a finalized question). */
  const approveMany = async (ids: string[]): Promise<void> => {
    if (!draft) return;
    setBusy(true);
    setNotice(null);
    let hash = draft.hash;
    try {
      for (const ruleId of ids) {
        const v = await api.patchRule(id, ruleId, approveBody(hash, reviewer));
        hash = v.hash;
        setPatched(v);
      }
    } catch (e) {
      await refused(e, false);
    } finally {
      setBusy(false);
    }
  };
  /** Combine (team lead 2026-11-29): the "highest allowed" rule takes the other rule's number as its floor; the other is rejected. */
  const combine = async (ruleId: string, value: number, unit: string, drop: string[]): Promise<void> => {
    if (!draft) return;
    setBusy(true);
    setNotice(null);
    let hash = draft.hash;
    try {
      const v = await api.patchRule(id, ruleId, editBody(hash, reviewer, String(value), unit));
      hash = v.hash;
      setPatched(v);
      for (const other of drop) {
        const w = await api.patchRule(id, other, rejectBody(hash, reviewer, `combined into ${ruleId}`));
        hash = w.hash;
        setPatched(w);
      }
    } catch (e) {
      await refused(e, false);
    } finally {
      setBusy(false);
    }
  };
  const goPending = (ruleId: string): void => {
    setDialog(null);
    setDlgError(null);
    setFocusId(ruleId);
  };
  const ruleIds = draft?.rules_file.rules.map((r) => r.id) ?? [];
  const dlg: DlgProps = { frame, k, busy, error: dlgError, onClose: closeDialog, onPending: goPending, ruleIds };
  const dialogs =
    draft && dialog ? (
      dialog === "commit" ? (
        <CommitDialog {...dlg} draft={draft} version={version} reviewer={reviewer} onCommit={(note) => void commit(note)} />
      ) : focused ? (
        dialog === "reject" ? (
          <RejectDialog {...dlg} rule={focused} onReject={(reason) => void patch(focused.id, rejectBody(draft.hash, reviewer, reason), true).then(afterDialogWrite)} />
        ) : (
          <EditDialog {...dlg} rule={focused} options={d.options} onSave={(value, unit, meaning, reason) => void patch(focused.id, reason ? { ...editBody(draft.hash, reviewer, value, unit, meaning), reason } : editBody(draft.hash, reviewer, value, unit, meaning), true).then(afterDialogWrite)} />
        )
      ) : null
    ) : null;
  const onReviewer = (v: string): void => {
    setReviewer(v);
    setReviewerErr([]);
  };
  const reviewerField = <ReviewerField value={reviewer} onChange={onReviewer} whyId={whyId} error={reviewerErr} />;
  const noticeEl = notice ? (
    notice.error ? <div className="wb-notice"><ErrorBox error={notice.error} compact /></div> : <p className="wb-notice ok" role="status">{notice.ok}</p>
  ) : null;

  // Team lead 2026-11-23: the live page is one scroll through the whole bill and every rule; a rule is approved by default unless edited
  // or rejected. The figma-mode W3/M8 frames keep the one-rule layout below.
  const scroll =
    draft && !FIGMA ? (
      <ScrollReview
        pageHeading={phone}
        show={show}
        projectId={id}
        bill={bill}
        draft={draft}
        canAct={canAct}
        busy={busy}
        whyId={whyId}
        reviewerField={reviewerField}
        notice={
          <>
            {noticeEl}
            <ExtractionCheck
              folded
              draft={draft}
              log={d.log}
              lines={d.lines ?? undefined}
              canAct={canAct}
              busy={busy}
              whyId={whyId}
              onDecide={(keep, drop) => void decide(keep, drop)}
              onRule={(ruleId, act) => {
                if (act === "approve") void patch(ruleId, approveBody(draft.hash, reviewer), false);
                else if (act === "show") setShow({ id: ruleId, n: Date.now() });
                else {
                  open(act);
                  setFocusId(ruleId); // after open, which pins the old focus
                }
              }}
            />
          </>
        }
        commit={
          <Button kind="primary" disabled={!canAct || busy || total(draft) === 0} aria-describedby={!canAct ? whyId : undefined} onClick={() => open("commit")}>
            {REVIEW.commitRules(version)}
          </Button>
        }
        onAct={(ruleId, kind) => {
          open(kind);
          setFocusId(ruleId); // after open, which pins the old focus
        }}
        onRestore={(ruleId) => void patch(ruleId, approveBody(draft.hash, reviewer), false)}
        onDecide={(keep, drop) => void decide(keep, drop)}
      />
    ) : null;

  if (phone) {
    if (!draft) return <main className="wbp wbp-body"><Empty text={NEW_COPY.emptyDraft} /></main>;
    // The M8 review disclosure (F5r WP-C run 3): the W3 review bar's reviewer field (figma mode, where M8 draws none) and Commit, then
    // the W3 rule queue with the focused rule, built by the desktop parts on the W3 design texts, so each control keeps its W3 name.
    const pn = total(draft);
    const pCanCommit = canAct && pn > 0 && !busy; // pending rules are approved by default at commit (team lead 2026-11-23)
    const pCommit = designOr("w3", `${RB}/Frame[4]/Button[0]`, REVIEW.commitRules(version));
    const bodyCommit = !focused && !FIGMA && pn > 0; // the phone body already offers Commit then
    const none = (): undefined => undefined;
    const review = (
      <>
        {FIGMA ? <div className="wbp-rev">{reviewerField}</div> : null}
        {bodyCommit ? null : (
          <Button kind="primary" className="wbp-commit" disabled={!FIGMA && !pCanCommit} aria-describedby={!canAct ? whyId : undefined} onClick={() => open("commit")}>{pCommit}</Button>
        )}
        <ul className="wb-qlist wbp-qlist" aria-label={NEW_COPY.ruleQueue} title={QUEUE_ORDER_NOTE}>
          {focused ? <li><FocusedRule frame="w3" k={none} rule={focused} acts={acts} anchor={false} /></li> : null}
          {ordered.filter((r) => r !== focused).map((r, i) => <QueueRow key={r.id} frame="w3" k={none} i={i} rule={r} onFocus={() => setFocusId(r.id)} anchor={false} />)}
        </ul>
      </>
    );
    return (
      <>
        <Phone d={d} draft={draft} rule={focused} k={k} acts={acts} version={version} review={review} live={scroll ?? undefined} reader={FIGMA ? undefined : <BillReader projectId={id} rules={ordered} rule={focused} bill={d.project.bill?.metadata?.bill_number ?? d.project.title} onFocus={setFocusId} />} reviewer={FIGMA ? null : <div className="wbp-rev">{reviewerField}{noticeEl}</div>} />
        {dialogs}
      </>
    );
  }

  const side = sideState({ ...d, draft });
  const qId = params.get("q");
  const selectedQ = byQ.find((x) => x.info.id === qId) ?? byQ[0] ?? null;
  const pickQ = (qid: string): void => setParams((p) => { const n = new URLSearchParams(p); n.set("q", qid); return n; }, { replace: true });
  const live = !FIGMA && draft && byQ.length > 0;
  const sub = live ? <QuestionNav questions={byQ} held={held} selected={selectedQ?.info.id ?? null} onSelect={pickQ} /> : undefined;
  const shell = (children: React.ReactNode) => (
    <Shell frame={frame} active="review" project={d.project} side={side} title={NAV.review} tray={trayFor(d.jobs)} contentClass="wb-review" sub={sub}>
      {/* The frame shows the page name in the top bar only; the heading is for screen readers (no layout box). */}
      <h1 className="sr">{NAV.review}</h1>
      {children}
    </Shell>
  );
  if (!draft) return shell(<Empty text={NEW_COPY.emptyDraft} />);
  if (live && draft) {
    return shell(
      <>
        <QuestionReview
          draft={draft}
          questions={byQ}
          held={held}
          selected={selectedQ}
          onSelect={pickQ}
          lines={d.lines ?? undefined}
          log={d.log}
          options={d.options}
          bill={bill}
          canAct={canAct}
          busy={busy}
          whyId={whyId}
          reviewerField={reviewerField}
          notice={noticeEl}
          blockedId={blockedId}
          commit={
            // Blocked: open decisions (conflicts, review holds, checks) refuse the commit, so the button is disabled and says why (BUG-23 (3)).
            <Button kind="primary" disabled={!canAct || busy || total(draft) === 0 || left > 0} aria-describedby={!canAct ? whyId : left > 0 ? blockedId : undefined} onClick={() => open("commit")}>
              {REVIEW.commitRules(version)}
            </Button>
          }
          onAct={(ruleId, kind) => {
            open(kind);
            setFocusId(ruleId); // after open, which pins the old focus
          }}
          onApprove={(ids) => void approveMany(ids)}
          onDecide={(keep, drop) => void decide(keep, drop)}
          onCombine={(ruleId, value, unit, drop) => void combine(ruleId, value, unit, drop)}
        />
        {dialogs}
      </>,
    );
  }
  if (scroll) return shell(<>{scroll}{dialogs}</>);

  const n = total(draft);
  const pendingIds = ordered.filter((r) => r.status === "pending").map((r) => r.id);
  const decided = n - pendingIds.length;
  const canCommit = canAct && n > 0 && !busy; // pending rules are approved by default at commit (team lead 2026-11-23)
  const others = ordered.filter((r) => r !== focused);
  const chips = FIGMA ? [0, 1, 2, 3].map((j) => designTexts(frame, `${RB}/Frame[1]/Frame[${j}]`)[0]?.value).filter((t): t is string => !!t) : [REVIEW.chip(REVIEW.pending, draft.counts.pending ?? 0), REVIEW.chip(NEW_COPY.edited, draft.counts.edited ?? 0)];
  const progress = designOr(frame, `${RB}/Frame[0]`, NEW_COPY.decidedOf(decided, n));
  const barTexts = designTexts(frame, `${RB}/Frame[4]`).map((t) => t.value);
  const reason = FIGMA ? (barTexts[0] ?? "") : pendingIds.length ? NEW_COPY.notReviewed(pendingIds) : REVIEW.allDecided(n);
  const noBulk = FIGMA ? REVIEW.noBulkShort : NEW_COPY.defaultShort;
  const commitLabel = designOr(frame, `${RB}/Frame[4]/Button[0]`, REVIEW.commitRules(version));
  const shortcuts = FIGMA ? FIGMA_COPY.shortcuts : undefined;
  const Info = FIGMA_ICONS.info;
  const commitDim = FIGMA && pendingIds.length > 0;
  return shell(
    <>
      <section className="wb-rbar" aria-label={NAV.review} {...fk(k(RB))}>
        <div className="wb-prog" {...fk(k(`${RB}/Frame[0]`))}>
          <p {...fk(k(`${RB}/Frame[0]/${progress}[0]`))}>{progress}</p>
          <span className="wb-progbar" role="presentation" {...fk(k(`${RB}/Frame[0]/Frame[0]`))}>
            <span style={{ width: FIGMA ? "100%" : `${n ? (100 * decided) / n : 0}%` }} />
            {/* The frame's track holds an unpainted 285.4 px rectangle (clipped); drawn in figma mode only so geometry coverage is whole. */}
            {FIGMA ? <span className="wb-progrect" {...fk(k(`${RB}/Frame[0]/Frame[0]/Rectangle[0]`))} /> : null}
          </span>
        </div>
        <div className="wb-chips" {...fk(k(`${RB}/Frame[1]`))}>
          {chips.map((c, j) => <Chip key={j} k={k} at={`${RB}/Frame[1]/Frame[${j}]`} text={c} tone={j === 0 ? "inv" : "line"} size="m" />)}
        </div>
        <span className="wb-fill" aria-hidden="true" />
        {shortcuts ? (
          <span className="wb-short" {...fk(k(`${RB}/Frame[3]`))}>
            <span className="wb-toggle" aria-hidden="true" {...fk(k(`${RB}/Frame[3]/Frame[0]`))}><span {...fk(k(`${RB}/Frame[3]/Frame[0]/Ellipse[0]`))} /></span>
            <span {...fk(k(`${RB}/Frame[3]/${shortcuts}[0]`))}>{shortcuts}</span>
          </span>
        ) : null}
        {reviewerField}
        <div className="wb-commit" {...fk(k(`${RB}/Frame[4]`))}>
          <Button kind="primary" size="m" className={commitDim ? "wb-dim" : undefined} disabled={!FIGMA && !canCommit} aria-describedby={!canAct ? whyId : pendingIds.length ? undecidedId : undefined} onClick={() => open("commit")} figmaKey={k(`${RB}/Frame[4]/Button[0]`)}>
            <span {...fk(k(`${RB}/Frame[4]/Button[0]/Label[0]`))}>{commitLabel}</span>
          </Button>
          <p className={pendingIds.length ? "warn" : "ok"} id={undecidedId} {...fk(k(`${RB}/Frame[4]/${reason}[0]`))}>{reason}</p>
          <p {...fk(k(`${RB}/Frame[4]/${noBulk}[0]`))}>{noBulk}</p>
        </div>
      </section>
      {noticeEl}
      <div className="wb-rmain" {...fk(k(F0))}>
        {FIGMA ? <ClausePanel frame={frame} k={k} rule={focused} bill={bill} /> : <BillReader projectId={id} rules={ordered} rule={focused} bill={bill} onFocus={setFocusId} />}
        <div className="wb-queue" {...fk(k(Q))}>
          <ul className="wb-qlist" aria-label={NEW_COPY.ruleQueue} title={QUEUE_ORDER_NOTE}>
            <li>{focused ? <FocusedRule frame={frame} k={k} rule={focused} acts={acts} /> : <Empty text={NEW_COPY.emptyReview} />}</li>
            {others.map((r, i) => <QueueRow key={r.id} frame={frame} k={k} i={i} rule={r} onFocus={() => setFocusId(r.id)} />)}
          </ul>
          <p className="wb-qinfo" {...fk(k(`${Q}/Frame[${others.length}]`))}>
            <Info size={16} {...fk(k(`${Q}/Frame[${others.length}]/Icon/info[0]`))} />
            <span {...fk(k(`${Q}/Frame[${others.length}]/${REVIEW.noBulk}[0]`))}>{FIGMA ? REVIEW.noBulk : NEW_COPY.defaultLong}</span>
          </p>
        </div>
      </div>
      {dialogs}
    </>,
  );
}
