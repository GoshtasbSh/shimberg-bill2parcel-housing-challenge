// Download CSV (D2b county table) and Download county CSV (D3) (RUNBOOK-v3 section 5.0 Actions, owner V28): a client-side CSV of
// exactly the validated rows the page shows, with the run_hash in its first line. No new number and no request: the cells are the
// Figure values the page already holds, written as stored. Session V28 made it (BN-5) for the results pages Session F3 built.
import type { CountyFigure } from "../../api/figure";
import type { Row } from "./data";

type Cell = string | number | boolean | null | undefined;

/** One RFC 4180 cell; a text cell that starts like a formula (= + - @ tab CR) gets a leading quote (spreadsheet injection). */
export function csvCell(v: Cell): string {
  if (v === null || v === undefined) return "";
  if (typeof v !== "string") return String(v);
  const t = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
  return /[",\r\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

function file(run_hash: string, header: string[], rows: Cell[][]): string {
  return [`# run_hash,${csvCell(run_hash)}`, header.join(","), ...rows.map((r) => r.map(csvCell).join(","))].join("\r\n") + "\r\n";
}

/** The D2b county table rows, in the order the page passes them. */
export function countyCsv(rows: readonly Row[], run_hash: string): string {
  return file(
    run_hash,
    ["county", "fips", "coverage_tier", "backtest_pass", "median", "p10", "p90", "no_value"],
    rows.map((r) => [r.name, r.fips, r.tier, r.backtest, r.median, r.p10, r.p90, r.noValue]),
  );
}

/** The D3 county's Figures (today level, bill level, difference). */
export function figuresCsv(name: string, figures: readonly CountyFigure[], run_hash: string): string {
  return file(
    run_hash,
    ["county", "fips", "side", "median", "p10", "p90", "coverage_tier", "source_status", "stamp"],
    figures.map((f) => [name, f.county_fips, f.side ?? "difference", f.median, f.p10, f.p90, f.coverage_tier, f.source_status, f.stamp ?? null]),
  );
}

/** Saves text as a file through a blob link; nothing leaves the browser. */
export function saveCsv(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 0); // after the click returns: Safari can cancel a download whose URL is revoked at once
}
