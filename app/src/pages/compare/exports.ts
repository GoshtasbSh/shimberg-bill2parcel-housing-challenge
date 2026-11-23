// The comparison downloads of the compare page (D-3.16, RUNBOOK-v3 section 5.0 Actions "Download the comparison (PDF)" and "CSV"): the
// validated state rows the page shows and their ranks across builder response, with the run_hash. Session V27 made it so the judged
// static site has them, not the figma frame only. No new number: cells are the Figure values as stored; the PDF prints them as the page does.
import { NO_VALUE } from "../../api/emptyValue";
import { vocabLabel } from "../../api/vocab";
import { fmt } from "../../charts/chartUtil";
import { ranksAcrossBeta, type BetaSweep, type RankRow } from "../../charts/RankAcrossBeta";
import { csvCell } from "../results/csv";

type Ranks = ReturnType<typeof ranksAcrossBeta>;
const ranks = (sweep: BetaSweep | null): Ranks => (sweep ? ranksAcrossBeta(sweep) : []);

/** The CSV: "# run_hash,<hash>", then one row per scenario (median, p10, p90 as stored, the no-value reason) and its rank at each point. */
export function comparisonCsv(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string): string {
  const r = ranks(sweep);
  const header = ["scenario", "median", "p10", "p90", "no_value", ...r.map((p) => `rank at ${p.label}`)];
  const body = rows.map((x) => [x.scenario, x.median, x.p10, x.p90, x.no_value_reason, ...r.map((p) => p.rank[x.scenario] ?? null)]);
  return [`# run_hash,${csvCell(run_hash)}`, header.map(csvCell).join(","), ...body.map((c) => c.map(csvCell).join(","))].join("\r\n") + "\r\n";
}

/** PDF text: ASCII only (anything else becomes "?"), with the string delimiters ( ) \ escaped. */
const pdfText = (s: string): string => s.replace(/[^\x20-\x7e]/g, "?").replace(/[\\()]/g, (c) => `\\${c}`);

const LINES_PER_PAGE = 60;

/** The lines the PDF prints, in page order. */
function lines(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string, scope: string | null): string[] {
  const out = [`Compare scenarios: ${vocabLabel("terms", "change_in_homes")} over five years, ${scope ?? "statewide"}`, `Run ${run_hash}`, "",
    "Scenario: median (8 in 10 range)"];
  for (const x of rows) {
    const v = x.median === null ? (x.no_value_reason ?? NO_VALUE) : fmt(x.median);
    out.push(`${x.scenario}: ${v}${x.p10 !== null && x.p90 !== null ? ` (${fmt(x.p10)} to ${fmt(x.p90)})` : ""}`);
  }
  out.push("", "Ranking across builder response");
  const r = ranks(sweep);
  if (!sweep || !r.length) out.push(`${vocabLabel("source_status", "not_computed")} (it needs the beta sweep of the run)`);
  else {
    out.push(`Rule: ${sweep.rule}`);
    for (const p of r) out.push(`${p.label}${p.changed ? " (order changes)" : ""}: ${p.order.map((n) => `${p.rank[n] ?? "-"}. ${n}`).join(", ")}`);
    if (sweep.planted) out.push("Planted sweep: these ranks are test data.");
  }
  out.push("", "Every number is the published run's validated Figure; nothing is computed in this file.");
  return out;
}

/** A PDF 1.4 file (US letter, Helvetica 10 pt, 60 lines a page) of the comparison; the xref holds each object's byte offset. */
/** scope: the run's place words (content/scope.ts scopeName), null for a statewide run (V23). */
export function comparisonPdf(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string, scope: string | null = null): Uint8Array<ArrayBuffer> {
  const all = lines(rows, sweep, run_hash, scope);
  const pages: string[][] = [];
  for (let i = 0; i < all.length; i += LINES_PER_PAGE) pages.push(all.slice(i, i + LINES_PER_PAGE));
  // Objects: 1 catalog, 2 pages, 3 font, then a page and its content stream per page.
  const objs: string[] = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  const kids: string[] = [];
  for (const page of pages) {
    const stream = ["BT", "/F1 10 Tf", "12 TL", "54 750 Td", ...page.map((l) => `(${pdfText(l)}) Tj T*`), "ET"].join("\n");
    const pageNo = objs.length + 1;
    kids.push(`${pageNo} 0 R`);
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${pageNo + 1} 0 R >>`);
    objs.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  }
  objs[1] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${pages.length} >>`;
  let body = "%PDF-1.4\n";
  const offsets: number[] = [];
  objs.forEach((o, i) => {
    offsets.push(body.length); // ASCII only, so a char is a byte
    body += `${i + 1} 0 obj\n${o}\nendobj\n`;
  });
  const xref = body.length;
  body += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  body += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(body);
}

/** Saves bytes or text as a file through a blob link; nothing leaves the browser. */
export function saveFile(name: string, data: string | Uint8Array<ArrayBuffer>, type: string): void {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
