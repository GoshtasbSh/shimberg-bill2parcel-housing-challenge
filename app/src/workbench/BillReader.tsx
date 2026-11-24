// The bill reader of the review page (lead walk 2026-11-23): the whole bill, each line with its printed number, the lines each rule
// cites marked with tags that bring that rule up, the current rule's lines and exact quote highlighted, scrolled into view (smoothly
// unless the user asks for reduced motion). Falls back to the quote alone when the bill cannot be read.
import { Fragment, useEffect, useMemo, useRef } from "react";
import type { Rule } from "../api/workbench";
import { ClauseQuote } from "../kit/Evidence";
import { citedBy, quotePieces } from "./billLines";
import { useApi, useLoad } from "./client";
import { NAV, NEW_COPY } from "./copy";

/** Lead walk 2026-11-23: the whole bill on the left, every line with its printed number. Lines a rule cites carry a soft mark and a tag
 * naming the rules (a tag focuses that rule); the focused rule's lines are marked strongly, its exact quote highlighted, and the reader
 * scrolls there, so the reviewer reads the quote in its full context above and below. Falls back to the quote alone if the bill cannot
 * be read. */
export function BillReader({ projectId, rules, rule, bill, onFocus, smooth = false }: { projectId: string; rules: Rule[]; rule: Rule | null; bill: string; onFocus: (id: string) => void; smooth?: boolean }): React.JSX.Element {
  const api = useApi();
  const text = useLoad(() => api.billLines(projectId), [api, projectId]);
  const box = useRef<HTMLDivElement>(null);
  const c = rule?.citation;
  const from = c?.line_start ?? -1;
  const to = c?.line_end ?? from;
  const lines = text.state === "ready" ? text.data.lines : [];
  const marks = useMemo(() => (rule?.evidence_quote && from > 0 ? quotePieces(lines, from, to, rule.evidence_quote) : new Map()), [lines, from, to, rule?.evidence_quote]);
  const by = useMemo(() => citedBy(rules), [rules]);
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>(`[data-line="${from}"]`);
    if (!box.current || !el) return;
    const top = Math.max(0, box.current.scrollTop + el.getBoundingClientRect().top - box.current.getBoundingClientRect().top - box.current.clientHeight / 4);
    const still = !smooth || !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (typeof box.current.scrollTo === "function") box.current.scrollTo({ top, behavior: still ? "auto" : "smooth" });
    else box.current.scrollTop = top;
  }, [from, lines.length, rule?.id, smooth]);
  const head = c ? `§ ${c.clause}` : NAV.review;
  if (text.state === "error") {
    return (
      <section className="wb-clause" aria-label={head}>
        {rule?.evidence_quote && c ? <ClauseQuote section={head} source={bill} quote={`“${rule.evidence_quote}”`} review={NEW_COPY.quoteChecked} /> : <p className="wb-readnote">{NEW_COPY.quoteNotChecked}</p>}
      </section>
    );
  }
  const found = [...marks.values()].flat().some((p) => p.mark);
  return (
    <section className="wb-clause wb-reader" aria-label={head}>
      <p className="wb-reader-head">
        <strong>{head}</strong> <span>{bill}{c?.line_start ? `, lines ${c.line_start} to ${c.line_end ?? c.line_start}` : ""}</span>
      </p>
      {rule?.evidence_quote ? <p className="wb-reader-quote">{found ? "Highlighted below: " : "Quote (not found in the cited lines): "}“{rule.evidence_quote}”</p> : null}
      <div className="wb-reader-box" ref={box} tabIndex={0} aria-label={`Full text of ${bill}`}>
        {text.state !== "ready" ? <p className="wb-readnote">Loading the bill…</p> : lines.map((l) => {
          const on = l.number >= from && l.number <= to;
          const ids: string[] = by.get(l.number) ?? [];
          const starts = ids.filter((id) => !(by.get(l.number - 1) ?? []).includes(id));
          const pieces = marks.get(l.number) ?? [{ text: l.text, mark: false }];
          return (
            <div key={l.number} data-line={l.number} className={`wb-bl${on ? " on" : ids.length ? " cited" : ""}`}>
              <span className="wb-bln" aria-hidden="true">{l.number}</span>
              <span className="wb-blt">
                {pieces.map((p: { text: string; mark: boolean }, i: number) => (p.mark ? <mark key={i}>{p.text}</mark> : <Fragment key={i}>{p.text}</Fragment>))}
                {starts.map((id) => <button key={id} type="button" className={`wb-bltag${id === rule?.id ? " cur" : ""}`} onClick={() => onFocus(id)} aria-label={`Review ${id}`}>{id}</button>)}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

