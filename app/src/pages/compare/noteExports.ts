// The Housing Impact Note downloads (06-DESIGN D-3.8): a tagged PDF of the Note as the page shows it (title, the disclaimer, the answer
// rounded as on the page, its stamp as text, excluded counties, section 4 "what this analysis cannot tell you") and a CSV of the same
// validated state Figure with its tier and status columns and every cannot-say line. Session V23 (lead GO 2026-11-23) made it; no new number.
import type { StateFigure } from "../../api/figure";
import { vocabLabel } from "../../api/vocab";
import { about } from "../../charts/chartUtil";
import { csvCell } from "../results/csv";
import { NOTE_TITLE } from "./NoteSpecimen";
import { taggedPdf, type Block } from "./taggedPdf";

export const DISCLAIMER = "This is not an official legislative staff analysis.";
export const LIMITS = "4. What this analysis cannot tell you";
export const ANSWER = "1. The answer";
export const EXCLUDED = "Excluded counties";
/** V23: the results pages' rounding ("about 200"); the exact numbers are in the compare page's CSV and PDF downloads. */
export const rounded = (n: number | null): string => (n === null ? vocabLabel("empty_value", "no_value") : about(n));

/** The answer lines the page and the PDF share. */
export function answerLines(figure: StateFigure): string[] {
  const out = [`Median ${vocabLabel("terms", "change_in_homes")}: about ${rounded(figure.median)}.`];
  if (figure.p10 !== null && figure.p90 !== null) out.push(`80% simulation interval: ${rounded(figure.p10)} to ${rounded(figure.p90)}.`);
  return out;
}

/** The Figure's stamp and labels as text (D-3.8 "stamps as text"), the lines the page and the PDF show under the answer. */
export function faceLines(figure: StateFigure): string[] {
  return [...(figure.stamp ? [`Status: ${vocabLabel("stamp", figure.stamp)}`] : []), ...(figure.labels ?? [])];
}

/** The Note as a tagged PDF; countyNames maps an excluded county's FIPS to its name; scope is the run's place words (null: statewide). */
export function notePdf(figure: StateFigure, run_hash: string, countyNames: ReadonlyMap<string, string>, scope: string | null): Uint8Array<ArrayBuffer> {
  const blocks: Block[] = [
    { tag: "H1", text: NOTE_TITLE },
    { tag: "P", text: DISCLAIMER },
    { tag: "P", text: `${scope ?? "Statewide"} results, run ${run_hash}` },
    { tag: "Blank" },
    { tag: "H2", text: ANSWER },
    ...answerLines(figure).map((text): Block => ({ tag: "P", text })),
  ];
  for (const text of faceLines(figure)) blocks.push({ tag: "P", text });
  if (figure.excluded_counties.length > 0) {
    blocks.push({ tag: "Blank" }, { tag: "H2", text: EXCLUDED }, { tag: "L", items: figure.excluded_counties.map((f) => countyNames.get(f) ?? f) });
  }
  blocks.push({ tag: "Blank" }, { tag: "H2", text: LIMITS }, { tag: "L", items: figure.cannot_say });
  blocks.push({ tag: "Blank" }, { tag: "P", text: "Numbers are rounded as on the Note page; the exact numbers are in the compare page's CSV and PDF downloads." });
  return taggedPdf(NOTE_TITLE, blocks, { wrap: true, bold: true });
}

/** The Note CSV: "# run_hash,<hash>", the state Figure row as stored (tier and status columns, D-3.8), a blank line, then one row per
 * cannot-say line under the header what_this_cannot_tell_you. */
export function noteCsv(figure: StateFigure, run_hash: string): string {
  const head = ["scenario", "median", "p10", "p90", "coverage_tier", "pooled_gate_passed", "source_status", "stamp", "excluded_counties"];
  const row = [figure.scenario, figure.median, figure.p10, figure.p90, figure.coverage_tier, figure.pooled_gate_passed, figure.source_status,
    figure.stamp, figure.excluded_counties.join(" ")];
  return [`# run_hash,${csvCell(run_hash)}`, head.join(","), row.map(csvCell).join(","), "", "what_this_cannot_tell_you",
    ...figure.cannot_say.map(csvCell)].join("\r\n") + "\r\n";
}
