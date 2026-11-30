// The bill panel of the Draft rules page (live test 2026-11-30, fix round 1 job J11, BUG-9, BUG-11, BUG-21): what the API found in the
// added bill (state check, bill number, year, status, effective date per section, sunset with its scope, amended and created sections,
// warnings in plain words, the bill text, the pieces count), plus the draft's live progress line (BUG-14) and the readers of the last
// draft (BUG-13, BUG-15). It reads the new API fields through local typed extensions, so it compiles before and after types regenerate.
import { useState } from "react";
import type { BillInfo, CompileLog, Job } from "../api/workbench";
import { vocabLabel } from "../api/vocab";
import { elapsed, useApi, useLoad } from "./client";

/** BillMetadata plus the fields the API sends since 2026-11-30 (not yet in the generated types). */
type MetaLive = NonNullable<BillInfo["metadata"]> & { section_effective?: Record<string, string> | null; sunset_scope?: string | null };
/** One reader of a draft in the compile log (BUG-15, 2026-11-30). */
/** role names the reader ("reader 1", "reader 2", "tie-breaker"); label is the model id its votes carry (assemble.py ReaderLog). */
export type ReaderUse = {
  role: string; label: string; host?: string | null; model: string; calls: number; retries: number; errors: number; timeouts?: number | null;
  tokens?: number | null; prompt_tokens?: number | null; completion_tokens?: number | null;
};
const NOT_FOUND = vocabLabel("source_status", "not_found");
export type LogLive = CompileLog & { roles?: ReaderUse[] | null };
/** A job's live progress (BUG-14, 2026-11-30): what it does now, done of total (null while starting), model requests, what Stop keeps. */
export type JobProgress = { stage: string; unit: string; done: number; total: number | null; requests: number; on_stop: string };
export type JobLive = Job & { progress?: JobProgress | null; stopping?: boolean };

/** Live step names (one term: piece). Figma mode keeps COPY.steps, the design text. */
export const LIVE_STEPS: Record<string, string> = {
  split: "Split the bill into pieces",
  cross_check: "Cross-check the pieces against the bill text",
  resolve_statute: "Fetch the statute text the bill cites",
  statute_check: "Compare each piece with the current statute",
  extract: "Draft rules with quotes",
  attach_quotes: "Check every quote word for word",
  score: "Score each rule",
  flag: "Flag rules for the reviewer",
};

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
/** "2027-01-01" reads "1 January 2027"; any other text (such as "upon becoming a law") is kept as written. */
export function longDate(v: string): string {
  return ISO_DAY.test(v) ? new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${v}T00:00:00Z`)) : v;
}

/** The effective date of each bill section, grouped by date: "Sections 1, 2, 3: 1 January 2027". */
export function effectiveLines(meta: MetaLive): string[] {
  const per = meta.section_effective;
  if (per && Object.keys(per).length) {
    const groups = new Map<string, string[]>();
    for (const s of Object.keys(per).sort((a, b) => parseInt(a, 10) - parseInt(b, 10) || a.localeCompare(b))) groups.set(per[s], [...(groups.get(per[s]) ?? []), s]);
    return [...groups].map(([when, ss]) => `${ss.length === 1 ? "Section" : "Sections"} ${ss.join(", ")}: ${longDate(when)}`);
  }
  return meta.effective_date ? [`Effective ${longDate(meta.effective_date)}`] : [`Effective date: ${NOT_FOUND} in the bill text`];
}

/** The sunset and what it covers: "1 July 2031, section 163.31803 only", or the whole act when the API names no scope. */
export function sunsetLine(meta: MetaLive): string | null {
  if (!meta.sunset_date) return null;
  const scope = meta.sunset_scope?.trim();
  const where = scope ? `${scope.replace(/^ss\.\s*/, "sections ").replace(/^s\.\s*/, "section ")} only` : "the whole act";
  return `${longDate(meta.sunset_date)}, ${where}`;
}

/** A bill warning code in plain words; an unknown code is shown in words as sent. */
export function plainWarning(code: string): string {
  if (code === "struck_text_undetectable")
    return "This file does not mark struck-through text, so words the bill deletes from the statute may read as if they stay. Check each quote against the bill.";
  const m = /^sunset_applies_to_(\w+)$/.exec(code);
  if (m) return `The sunset covers only this ${m[1]}, not the whole section.`;
  return cap(code.replace(/_/g, " "));
}

const KIND: Record<string, string> = { pdf: "from a PDF file", text: "from pasted text", url: "from a web address" };
/** "Enrolled bill from a web address": the bill's status and how it was added (the Project tasks row, BUG-12). */
export function billSource(b: BillInfo): string {
  const status = b.metadata?.status;
  return `${status ? `${cap(status)} bill` : "Bill"} ${KIND[b.kind] ?? b.kind}`;
}

function BillText({ projectId }: { projectId: string }): React.JSX.Element {
  const api = useApi();
  const text = useLoad(() => api.billLines(projectId), [api, projectId]);
  if (text.state === "pending") return <p className="wb-billnote">Loading the bill text…</p>;
  if (text.state === "error") return <p className="wb-billnote">The bill text could not be read.</p>;
  return (
    <ol className="wb-billtext" aria-label="Bill text">
      {text.data.lines.map((l) => <li key={l.number} value={l.number}>{l.text}</li>)}
    </ol>
  );
}

/** The added bill as the API read it. pieces: the last draft's split count, null before a draft. */
export function BillPanel({ bill, projectId, pieces }: { bill: BillInfo; projectId: string; pieces: number | null }): React.JSX.Element {
  const [show, setShow] = useState(false);
  const meta = (bill.metadata ?? { amended_sections: [], created_sections: [] }) as MetaLive;
  const check = bill.check;
  const sunset = sunsetLine(meta);
  const facts: Array<[string, string]> = [
    ["Bill", [meta.bill_number ?? `number ${NOT_FOUND}`, meta.session_year ? String(meta.session_year) : null, meta.status ? cap(meta.status) : null].filter(Boolean).join(" · ")],
    ...(meta.title ? [["Title", meta.title] as [string, string]] : []),
    ["Takes effect", effectiveLines(meta).join("; ")],
    ["Sunset", sunset ?? "none found in the bill text"],
    ["Amends sections", meta.amended_sections?.length ? meta.amended_sections.join(", ") : "none found"],
    ["Creates sections", meta.created_sections?.length ? meta.created_sections.join(", ") : "none found"],
  ];
  return (
    <section id="bill" className="wb-card wb-billpanel" aria-labelledby="wb-bill-h">
      <h2 id="wb-bill-h">The bill</h2>
      {check ? (
        <p className="wb-billcheck">
          {check.kind === "bill" || check.kind === "statute" ? `${check.state ?? "Unknown state"} ${check.kind}` : "Not a bill"}
          {check.marks?.length ? `: marks found: ${check.marks.join(", ")}` : ""}
        </p>
      ) : null}
      <dl className="wb-billfacts">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {bill.warnings?.length ? (
        <ul className="wb-billwarn" aria-label="Warnings">
          {bill.warnings.map((w) => <li key={w}>{plainWarning(w)}</li>)}
        </ul>
      ) : null}
      <p className="wb-billnote">
        {pieces !== null
          ? `Split into ${plural(pieces, "piece")}. A piece is one numbered part of the bill (a section, subsection or paragraph) the AI reads on its own.`
          : "Not split yet: the draft splits the bill into pieces, one numbered part each, and the AI reads each piece on its own."}
      </p>
      <div className="wb-billacts">
        {bill.url ? (
          <a className="btn secondary m" href={bill.url} target="_blank" rel="noreferrer">Open the bill text (source)</a>
        ) : null}
        <button type="button" className="btn ghost m" aria-expanded={show} onClick={() => setShow((s) => !s)}>{show ? "Hide the text as read" : "Show the text as read"}</button>
      </div>
      {show ? <BillText projectId={projectId} /> : null}
    </section>
  );
}

/** The draft's live progress line: piece N of M (or starting), model requests, seconds since the job started, stopping. */
export function progressText(job: JobLive, seconds: number, stopping: boolean): string {
  const p = job.progress;
  const parts: string[] = [];
  if (stopping || job.stopping) parts.push("Stopping: the draft ends before its next model request");
  else if (!p || p.total === null || p.stage === "starting") parts.push("Starting: splitting the bill into pieces");
  else parts.push(`${p.stage === "tie-break" ? "Tie-breaker: " : ""}${cap(p.unit === "clauses" ? "clause" : "piece")} ${p.done} of ${p.total}`);
  if (p) parts.push(plural(p.requests, "model request"));
  parts.push(elapsed(seconds));
  return parts.join(" · ");
}

/** The readers of the last draft from the compile log: role, model, host, calls, retries, errors, timeouts and tokens when counted. */
export function ReadersUsed({ log }: { log: LogLive }): React.JSX.Element | null {
  const roles = log.roles ?? [];
  if (!roles.length) return null;
  return (
    <section className="wb-card wb-readers" aria-labelledby="wb-readers-h">
      <h2 id="wb-readers-h">Readers of the last draft</h2>
      <ul>
        {roles.map((r) => (
          <li key={`${r.role}-${r.model}`}>
            <strong>{cap(r.role)}</strong> {r.model}
            {r.host ? ` on ${r.host}` : ""}
            <span className="wb-rowsub">
              {[plural(r.calls, "call"), plural(r.retries, "retry", "retries"), plural(r.errors, "error"), r.timeouts != null ? plural(r.timeouts, "timeout") : null, r.tokens != null ? `${plural(r.tokens, "token")}${r.prompt_tokens != null && r.completion_tokens != null ? ` (${r.prompt_tokens.toLocaleString("en-US")} prompt, ${r.completion_tokens.toLocaleString("en-US")} answer)` : ""}` : null]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
