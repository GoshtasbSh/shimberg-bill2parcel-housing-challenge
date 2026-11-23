// The comparison downloads of the compare page (D-3.16, RUNBOOK-v3 section 5.0 Actions "Download the comparison (PDF)" and "CSV"): the
// validated state rows the page shows and their ranks across builder response, with the run_hash. Session V27 made it so the judged
// static site has them, not the figma frame only. No new number: cells are the Figure values as stored; the PDF prints them as the page does.
import { NO_VALUE } from "../../api/emptyValue";
import { vocabLabel } from "../../api/vocab";
import { fmt } from "../../charts/chartUtil";
import { ranksAcrossBeta, type BetaSweep, type RankRow } from "../../charts/RankAcrossBeta";
import { csvCell } from "../results/csv";
import { taggedPdf, type Block } from "./taggedPdf";

type Ranks = ReturnType<typeof ranksAcrossBeta>;
const ranks = (sweep: BetaSweep | null): Ranks => (sweep ? ranksAcrossBeta(sweep) : []);

/** The CSV: "# run_hash,<hash>", then one row per scenario (median, p10, p90 as stored, the no-value reason) and its rank at each point. */
export function comparisonCsv(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string): string {
  const r = ranks(sweep);
  const header = ["scenario", "median", "p10", "p90", "no_value", ...r.map((p) => `rank at ${p.label}`)];
  const body = rows.map((x) => [x.scenario, x.median, x.p10, x.p90, x.no_value_reason, ...r.map((p) => p.rank[x.scenario] ?? null)]);
  return [`# run_hash,${csvCell(run_hash)}`, header.map(csvCell).join(","), ...body.map((c) => c.map(csvCell).join(","))].join("\r\n") + "\r\n";
}

/** The comparison as tagged PDF blocks, in page order: the lines it printed before tagging (V23), the scenario rows as a table. */
function blocks(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string, scope: string | null): Block[] {
  const out: Block[] = [
    { tag: "H1", text: `Compare scenarios: ${vocabLabel("terms", "change_in_homes")} over five years, ${scope ?? "statewide"}` },
    { tag: "P", text: `Run ${run_hash}` },
    { tag: "Blank" },
    {
      tag: "Table", sep: ": ", head: ["Scenario", "median (8 in 10 range)"],
      rows: rows.map((x) => [x.scenario, `${x.median === null ? (x.no_value_reason ?? NO_VALUE) : fmt(x.median)}${x.p10 !== null && x.p90 !== null ? ` (${fmt(x.p10)} to ${fmt(x.p90)})` : ""}`]),
    },
    { tag: "Blank" },
    { tag: "H2", text: "Ranking across builder response" },
  ];
  const r = ranks(sweep);
  if (!sweep || !r.length) out.push({ tag: "P", text: `${vocabLabel("source_status", "not_computed")} (it needs the beta sweep of the run)` });
  else {
    out.push({ tag: "P", text: `Rule: ${sweep.rule}` });
    for (const p of r) out.push({ tag: "P", text: `${p.label}${p.changed ? " (order changes)" : ""}: ${p.order.map((n) => `${p.rank[n] ?? "-"}. ${n}`).join(", ")}` });
    if (sweep.planted) out.push({ tag: "P", text: "Planted sweep: these ranks are test data." });
  }
  out.push({ tag: "Blank" }, { tag: "P", text: "Every number is the published run's validated Figure; nothing is computed in this file." });
  return out;
}

/** A tagged PDF 1.4 file (US letter, Helvetica 10 pt, 60 lines a page) of the comparison (taggedPdf.ts, D-3.8). */
/** scope: the run's place words (content/scope.ts scopeName), null for a statewide run (V23). */
export function comparisonPdf(rows: readonly RankRow[], sweep: BetaSweep | null, run_hash: string, scope: string | null = null): Uint8Array<ArrayBuffer> {
  return taggedPdf(`Compare scenarios, run ${run_hash.slice(0, 8)}`, blocks(rows, sweep, run_hash, scope));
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
