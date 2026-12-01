// The question setup of the Draft rules page (team lead approval 2026-11-25, Figma W2a before a draft and W2c after it): the 36 cited
// questions in nine topics, each asked by default with an Ask box the user may clear to skip it (team lead 2026-11-25), a topic opened to
// its questions and sources, the catch-all (always asked), and the user's own questions with an optional engine field. After a draft
// the same tiles show what each topic found. The lead made it on 2026-11-25; the parts render apart so own questions sit in the side column.
// Live test 2026-11-30 fix round 1 (J11, BUG-12, BUG-16, BUG-19): counts say what they count ("of 55 pieces", the catch-all reconciled
// with the log), engine fields in words, a notice per unmapped question, the reason Add question is off, and the terms defined.
import { useId, useMemo, useState } from "react";
import { Link } from "react-router";
import type { CompileLog, CustomQuestion, ProjectQuestions, QuestionList } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";

type Answer = CustomQuestion["answer"];
const ANSWERS: Array<[Answer, string]> = [
  ["yes_no", "Yes / No"],
  ["number", "Number"],
  ["date", "Date"],
  ["text", "Text"],
];
const CATCH_ALL = "no_question_fits";

type Props = {
  list: QuestionList;
  setup: ProjectQuestions;
  log: CompileLog | null;
  editable: boolean;
  onChange: (next: ProjectQuestions) => void;
  busy?: boolean;
  /** Which part to draw: the topic grid, the own questions, or both (the page draws them in two columns). */
  part?: "topics" | "own" | "both";
  /** The Review rules page, linked from the pieces no question fits (after a draft). */
  reviewTo?: string;
};

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const piecesText = (n: number, of?: number) => (n ? (of ? `Rules in ${n} of ${plural(of, "piece")}` : `Rules in ${plural(n, "piece")}`) : "None");
/** An engine field in words ("adu_parking_spaces" reads "Adu parking spaces"); the id stays the saved value. */
const fieldWords = (f: string) => {
  const w = f.replace(/_/g, " ");
  return w.charAt(0).toUpperCase() + w.slice(1);
};

/** A custom question id from its words: custom_ plus up to 40 lowercase letters, digits and underscores; a taken id gets _2, _3. */
export function customId(ask: string, taken: string[]): string {
  const slug = ask.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "question";
  for (let n = 1; ; n++) {
    const suffix = n === 1 ? "" : `_${n}`;
    const id = `custom_${slug.slice(0, 40 - suffix.length).replace(/_+$/, "")}${suffix}`;
    if (!taken.includes(id)) return id;
  }
}

/** The pieces of the last draft with a rule for a question id. */
function piecesWithRules(log: CompileLog | null, ids: string[]): number {
  const table = log?.coverage_table ?? {};
  return Object.values(table).filter((row) => ids.some((id) => row[id] === "rules")).length;
}

/** Per topic id, how many pieces of the last draft held a rule for any of its questions. */
export function topicResults(list: QuestionList, log: CompileLog | null): Record<string, number> {
  return Object.fromEntries(list.topics.map((t) => [t.id, piecesWithRules(log, t.questions.map((q) => q.id))]));
}

function Topics({ list, setup, log, editable, onChange, busy, reviewTo }: Props): React.JSX.Element {
  const [open, setOpen] = useState<string | null>(null);
  const titleId = useId();
  const Lock = FIGMA_ICONS.lock;
  const Down = FIGMA_ICONS["chevron-down"];
  const Alert = FIGMA_ICONS.alert;
  const skipped = new Set(setup.skipped);
  const found = log?.coverage_table ? topicResults(list, log) : null;
  const total = list.topics.reduce((n, t) => n + t.questions.length, 0);
  const asked = (ids: string[]) => !ids.every((id) => skipped.has(id));
  const offTopics = list.topics.filter((t) => !asked(t.questions.map((q) => q.id)));
  const offQuestions = list.topics.reduce((n, t) => n + t.questions.filter((q) => skipped.has(q.id)).length, 0);
  const onTopics = list.topics.length - offTopics.length;
  const noFit = log?.coverage_table ? piecesWithRules(log, [CATCH_ALL]) : 0;
  // BUG-16: the log's extract step counts pieces whose only rules sit under the catch-all; the tile counts every piece with a catch-all
  // rule. Both come from the coverage table, so the page says both.
  const rows = Object.values(log?.coverage_table ?? {});
  const onlyCatch = rows.filter((row) => row[CATCH_ALL] === "rules" && Object.values(row).filter((v) => v === "rules").length === 1).length;
  const noRule = rows.filter((row) => !Object.values(row).includes("rules")).length;
  const pieces = log?.pieces || undefined;
  const askedNow = total - offQuestions + 1 + setup.custom.length;
  const toggle = (ids: string[], on: boolean): void => {
    const next = new Set(setup.skipped);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    onChange({ ...setup, skipped: [...next].sort() });
  };
  const opened = list.topics.find((t) => t.id === open) ?? null;
  return (
    <section className="wb-card wq" aria-labelledby={titleId}>
      <div className="wq-head">
        <div className="wq-headtext">
          <h2 id={titleId}>{found ? "What each question found" : "Questions the AI asks every piece"}</h2>
          <p className="wq-sub">
            {total} cited questions in {list.topics.length} topics, plus the catch-all{setup.custom.length ? ` and your ${plural(setup.custom.length, "question")}` : ""}:{" "}
            {plural(askedNow, "question")} asked of each piece · sources: National Zoning Atlas, Terner Center, HUD form 27300, Bartik-Gupta-Milo
          </p>
        </div>
        {editable && setup.skipped.length ? (
          <button type="button" className="btn ghost m" disabled={busy} onClick={() => onChange({ ...setup, skipped: [] })}>
            Ask all
          </button>
        ) : null}
      </div>
      {offTopics.length ? (
        <p className="wq-legend warn">
          <Alert size={14} aria-hidden="true" /> Skipping {plural(offTopics.length, "topic")} ({plural(offQuestions, "question")}): a rule there can be
          missed. The catch-all is still asked, so it may surface there.
        </p>
      ) : (
        <p className="wq-legend accent">All {list.topics.length} topics are asked. Clear a topic's Ask box to skip it in the next draft.</p>
      )}
      {found ? (
        <p className="wq-legend">
          <span className="wq-pill good">Rules</span> pieces with a rule · <span className="wq-pill none">None</span> the bill is silent ·{" "}
          <span className="wq-pill warn">Check</span> read by hand
        </p>
      ) : null}
      <div className="wq-grid">
        {list.topics.map((t) => {
          const ids = t.questions.map((q) => q.id);
          const on = asked(ids);
          const fields = [...new Set(t.questions.flatMap((q) => q.fields))];
          const n = found ? found[t.id] : null;
          const last = on && onTopics === 1;
          return (
            <div key={t.id} role="group" aria-label={t.name} className={`wq-tile${on ? "" : " off"}${n === 0 ? " quiet" : ""}`}>
              <div className="wq-tiletop">
                <span className="wq-name">{t.name}</span>
                <label className="wq-ask-box" title={last ? "At least one topic must be asked" : undefined}>
                  <input type="checkbox" checked={on} disabled={!editable || busy || last} onChange={() => toggle(ids, on)} aria-label={`Ask ${t.name}`} />
                  Ask
                </label>
              </div>
              {!on ? <span className="wq-pill none">Not asked</span> : n !== null ? <span className={`wq-pill ${n ? "good" : "none"}`}>{piecesText(n, pieces)}</span> : null}
              <span className="wq-count">{plural(t.questions.length, "question")}</span>
              <span className="wq-fields" title={fields.join(", ")}>
                {fields.length ? `${fields.slice(0, 3).join(" · ")}${fields.length > 3 ? ` · +${fields.length - 3} more` : ""}` : "no engine field: noted with quotes"}
              </span>
              <button
                type="button"
                className="wq-open"
                aria-expanded={open === t.id}
                aria-label={`${open === t.id ? "Hide questions" : "Show questions"}: ${t.name}`}
                onClick={() => setOpen(open === t.id ? null : t.id)}
              >
                {open === t.id ? "Hide questions" : "Show questions"}
              </button>
            </div>
          );
        })}
      </div>
      {opened ? (
        <div className="wq-panel" aria-label={`Questions of ${opened.name}`}>
          <p className="wq-panelhead">
            <Down size={14} aria-hidden="true" /> {opened.name} · {plural(opened.questions.length, "question")}
          </p>
          <ul>
            {opened.questions.map((q) => (
              <li key={q.id}>
                <span className="wq-ask">{q.ask}</span>
                <span className="wq-src">{q.cites.map((c) => `${c.title} · ${c.item} · ${c.locator}`).join("; ")}</span>
                {found ? <span className="wq-src">{piecesText(piecesWithRules(log, [q.id]), pieces)}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {found ? (
        <div className={`wq-catch${noFit ? " warn" : ""}`}>
          <span className={`wq-pill ${noFit ? "warn" : "none"}`}>{noFit ? "Check" : "None"}</span>
          <span>
            {noFit ? (
              <>
                {`${plural(noRule + onlyCatch, "piece")} gave no question a rule: ${noRule} gave no rule at all, ${onlyCatch} only a no-question-fits rule; ${plural(noFit, "piece has", "pieces have")} at least one no-question-fits rule: `}
                {reviewTo ? <Link to={reviewTo}>read {noFit === 1 ? "it" : "them"} by hand in Review</Link> : `read ${noFit === 1 ? "it" : "them"} by hand in Review`}.
              </>
            ) : (
              "Every rule found fits a question."
            )}
          </span>
        </div>
      ) : (
        <p className="wq-catch">
          <Lock size={14} aria-hidden="true" /> Catch-all, always asked: "{list.catch_all}" Its answers are checked by hand.
        </p>
      )}
    </section>
  );
}

function Own({ list, setup, log, editable, onChange, busy }: Props): React.JSX.Element {
  const titleId = useId();
  const askId = useId();
  const fieldId = useId();
  const [ask, setAsk] = useState("");
  const [answer, setAnswer] = useState<Answer>("yes_no");
  const [field, setField] = useState("");
  const fields = useMemo(() => [...new Set(list.topics.flatMap((t) => t.questions.flatMap((q) => q.fields)))].sort(), [list]);
  const full = setup.custom.length >= list.custom_max;
  const words = ask.trim().replace(/\s+/g, " ");
  const canAdd = editable && !busy && !full && words.length >= 3;
  const why = full ? `At most ${list.custom_max} questions: remove one to add another.` : busy ? "Saving the questions…" : words.length < 3 ? "Write at least 3 characters to add a question." : null;
  const asks = useMemo(() => new Map(list.topics.flatMap((t) => t.questions.flatMap((q) => q.fields.map((f) => [f, q.ask] as [string, string]))).reverse()), [list]);
  const ran = !!log?.coverage_table;
  const add = (e: React.FormEvent): void => {
    e.preventDefault();
    if (!canAdd) return;
    const id = customId(words, [...setup.custom.map((c) => c.id), ...list.topics.flatMap((t) => t.questions.map((q) => q.id))]);
    onChange({ ...setup, custom: [...setup.custom, { id, ask: words, answer, field: field || null }] });
    setAsk("");
    setField("");
  };
  const remove = (id: string): void => onChange({ ...setup, custom: setup.custom.filter((c) => c.id !== id) });
  return (
    <section className="wb-card wq-own" aria-labelledby={titleId}>
      <h2 id={titleId}>Your questions</h2>
      <p className="wq-sub">Asked of every piece after the cited set · saved with this project</p>
      <ul className="wq-defs">
        <li>Piece: one numbered part of the bill (a section, subsection or paragraph) the AI reads on its own.</li>
        <li>Cited set: the {list.topics.reduce((n, t) => n + t.questions.length, 0)} questions above, each from a cited source.</li>
        <li>Engine field: an input the housing model reads by name; a question without one is kept as a cited note.</li>
      </ul>
      {editable ? (
        <form className="wq-form" onSubmit={add}>
          <label htmlFor={askId} className="wq-label">Your question</label>
          <textarea id={askId} rows={3} maxLength={400} value={ask} placeholder="Ask the bill something the list does not cover" onChange={(e) => setAsk(e.target.value)} />
          <fieldset className="wq-segbox">
            <legend className="wq-label">Answer type</legend>
            <div className="wq-seg">
              {ANSWERS.map(([v, label]) => (
                <label key={v} className={answer === v ? "on" : undefined}>
                  <input type="radio" name={`${askId}-answer`} value={v} checked={answer === v} onChange={() => setAnswer(v)} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <label htmlFor={fieldId} className="wq-label">Engine field (optional)</label>
          <select id={fieldId} value={field} onChange={(e) => setField(e.target.value)}>
            <option value="">None: keep as a cited note, not modelled</option>
            {fields.map((f) => <option key={f} value={f} title={asks.get(f)}>{fieldWords(f)}</option>)}
          </select>
          {field && asks.get(field) ? <span className="wq-sub">{`Asked in the cited set as: ${asks.get(field)}`}</span> : null}
          <div className="wq-addrow">
            <span className="wq-sub">{log?.pieces ? `+1 answer per piece (${plural(log.pieces, "piece")} in the last draft)` : "+1 answer per piece"}</span>
            <button type="submit" className="btn secondary m" disabled={!canAdd} aria-describedby={why ? `${askId}-why` : undefined}>Add question</button>
          </div>
          {why ? <span className="wq-sub" id={`${askId}-why`}>{why}</span> : null}
        </form>
      ) : null}
      {setup.custom.length ? (
        <ul className="wq-mine">
          {setup.custom.map((c) => {
            const n = piecesWithRules(log, [c.id]);
            return (
              <li key={c.id} aria-label={c.ask}>
                <span className="wq-ask strong">{c.ask}</span>
                <span className="wq-mrow">
                  {c.field ? <span className="wq-pill good" title={c.field}>{fieldWords(c.field)}</span> : <span className="wq-pill warn">Not modelled</span>}
                  {ran ? <span className={`wq-pill ${n ? "good" : "none"}`}>{piecesText(n, log?.pieces || undefined)}</span> : null}
                  <span className="wb-fill" aria-hidden="true" />
                  {editable ? (
                    <button type="button" className="wq-link" disabled={busy} onClick={() => remove(c.id)} aria-label={`Remove ${c.ask}`}>
                      Remove
                    </button>
                  ) : null}
                </span>
                {c.field ? null : (
                  <span className="wq-warn">
                    Not modelled: the answer keeps its quote and shows in Review, but cannot change the number of homes; if the bill has no answer
                    the reader returns not found.
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

export function QuestionSetup(props: Props): React.JSX.Element {
  const part = props.part ?? "both";
  return (
    <>
      {part !== "own" ? <Topics {...props} /> : null}
      {part !== "topics" ? <Own {...props} /> : null}
    </>
  );
}
