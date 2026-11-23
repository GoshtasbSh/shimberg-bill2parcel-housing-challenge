// Tests for the tagged PDF downloads (06-DESIGN D-3.8 "Export = tagged PDF with stamps as text"): the comparison PDF and the Housing
// Impact Note PDF carry a structure tree (headings, lists, a table with header cells, alt text on any drawn figure), MarkInfo Marked
// true, a document language and title, and every drawn text sits in a tagged or artifact span. Session V23 (lead GO 2026-11-23) made them before the code.
import { describe, expect, it } from "vitest";
import type { StateFigure } from "../../api/figure";
import { vocabLabel } from "../../api/vocab";
import type { RankRow } from "../../charts/RankAcrossBeta";
import { comparisonPdf } from "./exports";
import { noteCsv, notePdf } from "./noteExports";
import { taggedPdf } from "./taggedPdf";

const H = "b".repeat(64);
const text = (b: Uint8Array): string => new TextDecoder("latin1").decode(b);

type Pdf = { objs: Map<number, string>; trailer: string; t: string };
/** Splits a PDF into its numbered objects and checks every xref offset points at its own object. */
function parse(b: Uint8Array): Pdf {
  const t = text(b);
  const objs = new Map<number, string>();
  for (const m of t.matchAll(/(\d+) 0 obj\n([\s\S]*?)\nendobj\n/g)) objs.set(Number(m[1]), m[2]);
  const start = Number(/startxref\n(\d+)\n/.exec(t)?.[1]);
  expect(t.slice(start, start + 4)).toBe("xref");
  const offsets = [...t.slice(start).matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
  expect(offsets.length).toBe(objs.size);
  offsets.forEach((o, i) => expect(t.slice(o, o + `${i + 1} 0 obj`.length)).toBe(`${i + 1} 0 obj`));
  return { objs, trailer: t.slice(t.lastIndexOf("trailer")), t };
}
const ref = (s: string, key: string): number => Number(new RegExp(`/${key} (\\d+) 0 R`).exec(s)?.[1]);

/** The checks every tagged download must pass; returns the struct elements by object number. */
function tagged(b: Uint8Array): { pdf: Pdf; elems: Map<number, string> } {
  const pdf = parse(b);
  const catalog = pdf.objs.get(ref(pdf.trailer, "Root")) ?? "";
  expect(catalog).toContain("/MarkInfo << /Marked true >>");
  expect(catalog).toMatch(/\/Lang \(en-US\)/);
  expect(catalog).toContain("/ViewerPreferences << /DisplayDocTitle true >>");
  expect(pdf.objs.get(ref(pdf.trailer, "Info")) ?? "").toMatch(/\/Title <FEFF[0-9A-F]+>/);
  const root = pdf.objs.get(ref(catalog, "StructTreeRoot")) ?? "";
  expect(root).toContain("/Type /StructTreeRoot");
  const nums = /\/Nums \[([\s\S]*)\]/.exec(pdf.objs.get(ref(root, "ParentTree")) ?? "")?.[1] ?? "";
  const parentTree = new Map<number, number[]>();
  for (const m of nums.matchAll(/(\d+) \[([^\]]*)\]/g)) parentTree.set(Number(m[1]), [...m[2].matchAll(/(\d+) 0 R/g)].map((x) => Number(x[1])));
  const elems = new Map([...pdf.objs].filter(([, o]) => o.includes("/Type /StructElem")));
  // Each page: every MCID in its stream is owned (ParentTree) by an element that lists that MCID on that page; no text is untagged.
  const pages = [...pdf.objs].filter(([, o]) => o.startsWith("<< /Type /Page "));
  expect(pages.length).toBeGreaterThan(0);
  for (const [n, page] of pages) {
    expect(page).toContain("/Tabs /S");
    const sp = Number(/\/StructParents (\d+)/.exec(page)?.[1]);
    const stream = pdf.objs.get(ref(page, "Contents")) ?? "";
    const owners = parentTree.get(sp) ?? [];
    const mcids = [...stream.matchAll(/<< \/MCID (\d+) >> BDC/g)].map((m) => Number(m[1]));
    expect(mcids).toEqual(mcids.map((_, i) => i));
    expect(owners.length).toBe(mcids.length);
    mcids.forEach((id) => expect(elems.get(owners[id]) ?? "").toContain(`<< /Type /MCR /Pg ${n} 0 R /MCID ${id} >>`));
    // Outside a BDC ... EMC or /Artifact BMC ... EMC span there is no shown text.
    const outside = stream.replace(/\/(\w+) (<< \/MCID \d+ >> BDC|BMC)[\s\S]*?\nEMC/g, "");
    expect(outside).not.toMatch(/\) Tj/);
  }
  return { pdf, elems };
}
const kinds = (elems: Map<number, string>): string[] => [...elems.values()].map((e) => /\/S \/(\w+)/.exec(e)?.[1] ?? "");
/** The shown text of a PDF, one string per text line (the strings between T* operators), escapes undone. */
const shown = (pdf: Pdf): string[] =>
  [...pdf.objs.values()].filter((o) => o.includes("\nstream\n")).flatMap((o) =>
    o.split("T*").map((chunk) => [...chunk.matchAll(/\(((?:\\.|[^\\)])*)\) Tj/g)].map((m) => m[1].replace(/\\(.)/g, "$1")).join("")),
  ).filter((_, i, all) => i < all.length);

describe("taggedPdf writer (D-3.8)", () => {
  it("tags headings, paragraphs, lists, a table with column header cells and a figure with its alt text", () => {
    const b = taggedPdf("Planted title", [
      { tag: "H1", text: "Planted title" },
      { tag: "P", text: "A paragraph." },
      { tag: "L", items: ["one", "two"] },
      { tag: "Table", head: ["name", "value"], rows: [["a", "1"], ["b", "2"]], sep: ": " },
      { tag: "Figure", alt: "Planted chart: a rises to 2.", text: "[chart]" },
    ]);
    const { elems } = tagged(b);
    const k = kinds(elems);
    for (const s of ["Document", "H1", "P", "L", "LI", "LBody", "Table", "TR", "TH", "TD", "Figure"]) expect(k).toContain(s);
    expect(k.filter((s) => s === "TH")).toHaveLength(2);
    expect(k.filter((s) => s === "TD")).toHaveLength(4);
    const th = [...elems.values()].filter((e) => e.includes("/S /TH"));
    th.forEach((e) => expect(e).toContain("/A << /O /Table /Scope /Column >>"));
    expect([...elems.values()].find((e) => e.includes("/S /Figure"))).toContain("/Alt (Planted chart: a rises to 2.)");
  });

  it("wraps a long line inside the page width and keeps every piece in the one element; a long list goes onto further pages", () => {
    const long = Array.from({ length: 60 }, (_, i) => `word${i}`).join(" ");
    const b = taggedPdf("t", [{ tag: "L", items: [long, ...Array.from({ length: 80 }, (_, i) => `item ${i}`)] }], { wrap: true });
    const { pdf, elems } = tagged(b);
    expect(Number(/\/Count (\d+)/.exec(pdf.t)?.[1])).toBeGreaterThan(1);
    const lines = shown(pdf);
    expect(lines.filter((l) => l.startsWith("word") || l.includes(" word")).length).toBeGreaterThan(1);
    expect(lines.join(" ")).toContain(long);
    const first = [...elems.values()].find((e) => e.includes("/S /LBody")) ?? "";
    expect([...first.matchAll(/\/MCID/g)].length).toBeGreaterThan(1);
  });
});

const ROWS: RankRow[] = [
  { scenario: "bill1", median: 1234.5, p10: 100, p90: 2000, no_value_reason: null },
  { scenario: "=cmd", median: null, p10: null, p90: null, no_value_reason: "refused county" },
];

describe("comparison PDF is tagged (D-3.8)", () => {
  it("has the structure tree, and shows exactly the lines it showed before tagging", () => {
    const { pdf, elems } = tagged(comparisonPdf(ROWS, null, H, "Alachua County"));
    const k = kinds(elems);
    for (const s of ["H1", "H2", "Table", "TR", "TH", "TD", "P"]) expect(k).toContain(s);
    expect(shown(pdf).slice(0, 11)).toEqual([
      `Compare scenarios: ${vocabLabel("terms", "change_in_homes")} over five years, Alachua County`,
      `Run ${H}`,
      "",
      "Scenario: median (8 in 10 range)",
      "bill1: 1,234.5 (100 to 2,000)",
      "=cmd: refused county",
      "",
      "Ranking across builder response",
      `${vocabLabel("source_status", "not_computed")} (it needs the beta sweep of the run)`,
      "",
      "Every number is the published run's validated Figure; nothing is computed in this file.",
    ]);
  });
});

const FIG = {
  scenario: "planted-bill",
  median: 198.4,
  p10: 0,
  p90: 745.4,
  coverage_tier: "tier_1",
  source_status: null,
  stamp: "builder_response_not_backtested",
  pooled_gate_passed: "not_passed",
  excluded_counties: ["12003"],
  cannot_say: ["Planted limit one.", `Planted limit two is long: ${"x ".repeat(80)}end.`, "Planted (limit) three, with a comma."],
} as unknown as StateFigure;

describe("Housing Impact Note downloads (D-3.8)", () => {
  it("the PDF is tagged, titled, carries the disclaimer, the answer, excluded counties and every cannot-say line (section 4)", () => {
    const { pdf, elems } = tagged(notePdf(FIG, H, new Map([["12003", "Baker County"]]), "Alachua County"));
    const k = kinds(elems);
    for (const s of ["H1", "H2", "P", "L", "LI", "LBody"]) expect(k).toContain(s);
    const hex = [..."Housing Impact Note \u00b7 independent analysis"].map((c) => c.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0")).join("");
    expect(pdf.objs.get(ref(pdf.trailer, "Info"))).toContain(`/Title <FEFF${hex}>`);
    const all = shown(pdf).join("\n");
    for (const s of ["This is not an official legislative staff analysis.", "1. The answer", "about 200", "0 to 750", "Baker County",
      "4. What this analysis cannot tell you", "Planted limit one.", "Planted (limit) three, with a comma.", `Alachua County results, run ${H}`]) expect(all).toContain(s);
    // The long line wraps; its pieces put back together are the stored line.
    expect(shown(pdf).join(" ").replace(/\s+/g, " ")).toContain(FIG.cannot_say[1].replace(/\s+/g, " ").trim());
    const h2 = [...elems.values()].filter((e) => e.includes("/S /H2")).length;
    expect(h2).toBe(3);
    const lbody = [...elems.values()].filter((e) => e.includes("/S /LBody")).length;
    expect(lbody).toBe(1 + FIG.cannot_say.length);
  });

  it("the CSV has the run_hash, the Figure row with tier and status columns as stored, then one row per cannot-say line", () => {
    const lines = noteCsv(FIG, H).split("\r\n");
    expect(lines[0]).toBe(`# run_hash,${H}`);
    expect(lines[1]).toBe("scenario,median,p10,p90,coverage_tier,pooled_gate_passed,source_status,stamp,excluded_counties");
    expect(lines[2]).toBe("planted-bill,198.4,0,745.4,tier_1,not_passed,,builder_response_not_backtested,12003");
    expect(lines[3]).toBe("");
    expect(lines[4]).toBe("what_this_cannot_tell_you");
    expect(lines.slice(5, 8)).toEqual(["Planted limit one.", `Planted limit two is long: ${"x ".repeat(80)}end.`, '"Planted (limit) three, with a comma."']);
  });
});

describe("the look of the two PDFs (V23)", () => {
  it("the Note sets headings in Helvetica-Bold and labels list items; the comparison keeps one regular font and no labels", () => {
    const note = text(notePdf(FIG, H, new Map(), null));
    expect(note).toContain("/BaseFont /Helvetica-Bold");
    expect(note).toContain("/Lbl << /MCID");
    expect(note).toContain("Statewide results, run");
    const cmp = text(comparisonPdf(ROWS, null, H));
    expect(cmp).not.toContain("Helvetica-Bold");
    expect(cmp).not.toContain("/S /Lbl");
  });
});
