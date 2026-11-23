// A tagged PDF 1.4 writer for the site's downloads (06-DESIGN D-3.8 "Export = tagged PDF with stamps as text"): headings, paragraphs,
// lists, tables with column header cells and figures with alt text become a structure tree, every shown string sits in a marked span
// owned by its element (or an artifact span), and the file says its language and title. Session V23 (lead GO 2026-11-23) made it.
export type Block =
  | { tag: "H1" | "H2" | "P"; text: string }
  | { tag: "Blank" }
  | { tag: "L"; items: readonly string[] }
  | { tag: "Table"; head: readonly string[]; rows: readonly (readonly string[])[]; sep: string }
  | { tag: "Figure"; alt: string; text: string };

/** Helvetica advance widths (per 1,000 em) for codes 32 to 126 in the font's standard encoding (Adobe Helvetica AFM). */
const W = [
  278, 278, 355, 556, 556, 889, 667, 222, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278,
  584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944,
  667, 667, 611, 278, 278, 278, 469, 556, 222, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
  278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
];
const SIZE = 10;
const LEFT = 54;
const WIDTH = 612 - 2 * LEFT; // US letter, 0.75 in margins
const LINES_PER_PAGE = 60;

const PLAIN: Record<string, string> = { "\u00b7": "-", "\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
  "\u2026": "...", "\u00d7": "x", "\u2265": ">=", "\u2264": "<=", "\u00a0": " ", "\u2212": "-" };
/** ASCII only (common typographic marks spelled in ASCII, anything else "?"), with the string delimiters ( ) \ escaped. */
export const pdfText = (s: string): string =>
  s.replace(/[^\x20-\x7e]/g, (c) => PLAIN[c] ?? "?").replace(/[\\()]/g, (c) => `\\${c}`);
const ascii = (s: string): string => s.replace(/[^\x20-\x7e]/g, (c) => PLAIN[c] ?? "?");
const width = (s: string): number => [...ascii(s)].reduce((w, c) => w + W[c.charCodeAt(0) - 32], 0) * SIZE / 1000;
const BULLET = "- ";
const INDENT = width(BULLET);

/** Words onto lines no wider than max points (the text column by default); a word wider than that is cut. */
function wrapText(s: string, max = WIDTH): string[] {
  const out: string[] = [];
  let line = "";
  for (const word of s.split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word;
    if (width(next) <= max) { line = next; continue; }
    if (line) out.push(line);
    let w = word;
    while (width(w) > max) {
      let n = w.length;
      while (n > 1 && width(w.slice(0, n)) > max) n--;
      out.push(w.slice(0, n));
      w = w.slice(n);
    }
    line = w;
  }
  out.push(line);
  return out;
}

type Elem = { s: string; parent: number; attrs?: string; alt?: string; kids: number[]; mcrs: { page: number; mcid: number }[] };
type Seg = { text: string; owner: number; x?: number; bold?: boolean }; // owner -1: an artifact (no structure); x: indent in points

/** A UTF-16BE hex string, so the document title keeps every character. */
const hexText = (s: string): string =>
  `<FEFF${[...s].flatMap((c) => { const u = c.codePointAt(0) ?? 63; return u > 0xffff ? [0xd800 + ((u - 0x10000) >> 10), 0xdc00 + ((u - 0x10000) & 0x3ff)] : [u]; })
    .map((u) => u.toString(16).toUpperCase().padStart(4, "0")).join("")}>`;

/** The tagged PDF of blocks (Helvetica 10 pt, 12 pt leading, 60 lines a page). wrap folds long lines to the page width and draws list
 * items with a "- " label (tagged Lbl) and an indent; bold sets headings in Helvetica-Bold. Without either, every block is one line in
 * Helvetica (the comparison PDF's look before tagging). */
export function taggedPdf(title: string, blocks: readonly Block[], opts: { wrap?: boolean; bold?: boolean; lang?: string } = {}): Uint8Array<ArrayBuffer> {
  const elems: Elem[] = [{ s: "Document", parent: -1, kids: [], mcrs: [] }];
  const add = (s: string, parent: number, extra: Partial<Elem> = {}): number => {
    elems.push({ s, parent, kids: [], mcrs: [], ...extra });
    elems[parent].kids.push(elems.length - 1);
    return elems.length - 1;
  };
  const split = (s: string): string[] => (opts.wrap ? wrapText(s) : [s]);
  const lines: Seg[][] = [];
  for (const b of blocks) {
    if (b.tag === "Blank") lines.push([{ text: "", owner: -1 }]);
    else if (b.tag === "L") {
      const l = add("L", 0);
      for (const item of b.items) {
        const li = add("LI", l);
        if (!opts.wrap) {
          const body = add("LBody", li);
          lines.push([{ text: item, owner: body }]);
          continue;
        }
        const lbl = add("Lbl", li);
        const body = add("LBody", li);
        wrapText(item, WIDTH - INDENT).forEach((t, i) => lines.push(i === 0 ? [{ text: BULLET, owner: lbl }, { text: t, owner: body }] : [{ text: t, owner: body, x: INDENT }]));
      }
    } else if (b.tag === "Table") {
      const table = add("Table", 0);
      const row = (cells: readonly string[], cell: "TH" | "TD") => {
        const tr = add("TR", table);
        const segs: Seg[] = [];
        cells.forEach((c, i) => {
          if (i > 0) segs.push({ text: b.sep, owner: -1 });
          segs.push({ text: c, owner: add(cell, tr, cell === "TH" ? { attrs: "<< /O /Table /Scope /Column >>" } : {}) });
        });
        lines.push(segs);
      };
      row(b.head, "TH");
      for (const r of b.rows) row(r, "TD");
    } else {
      const e = add(b.tag, 0, b.tag === "Figure" ? { alt: b.alt } : {});
      const bold = opts.bold === true && (b.tag === "H1" || b.tag === "H2");
      for (const t of bold ? wrapText(b.text, WIDTH / 1.1) : split(b.text)) lines.push([{ text: t, owner: e, bold }]);
    }
  }
  const pages: Seg[][][] = [];
  for (let i = 0; i < lines.length; i += LINES_PER_PAGE) pages.push(lines.slice(i, i + LINES_PER_PAGE));
  if (!pages.length) pages.push([]);
  // Objects: 1 catalog, 2 pages, 3 font, 4 info, 5 structure root, 6 parent tree, then the elements, then a page and its stream each.
  const elemObj = (i: number) => 7 + i;
  const pageObj = (p: number) => 7 + elems.length + 2 * p;
  // The bold font, when asked for, is the last object, so a file without it keeps the numbering it had.
  const boldObj = 7 + elems.length + 2 * pages.length;
  const parentTree: number[][] = [];
  const streams = pages.map((page, p) => {
    const owners: number[] = [];
    const ops = ["BT", `/F1 ${SIZE} Tf`, "12 TL", `${LEFT} 750 Td`];
    for (const segs of page) {
      // An indent moves the line start and moves it back after the line, so the next line starts at the margin again.
      const x = segs[0]?.x ?? 0;
      if (x) ops.push(`${x.toFixed(2)} 0 Td`);
      for (const s of segs) {
        if (s.bold) ops.push(`/F2 ${SIZE} Tf`);
        if (s.owner < 0) ops.push("/Artifact BMC", `(${pdfText(s.text)}) Tj`, "EMC");
        else {
          const mcid = owners.length;
          owners.push(s.owner);
          elems[s.owner].mcrs.push({ page: p, mcid });
          ops.push(`/${elems[s.owner].s} << /MCID ${mcid} >> BDC`, `(${pdfText(s.text)}) Tj`, "EMC");
        }
        if (s.bold) ops.push(`/F1 ${SIZE} Tf`);
      }
      ops.push("T*");
      if (x) ops.push(`${(-x).toFixed(2)} 0 Td`);
    }
    ops.push("ET");
    parentTree.push(owners);
    return ops.join("\n");
  });
  const firstPage = (i: number): number | null => {
    const e = elems[i];
    if (e.mcrs.length) return e.mcrs[0].page;
    for (const k of e.kids) { const p = firstPage(k); if (p !== null) return p; }
    return null;
  };
  const objs: string[] = [
    `<< /Type /Catalog /Pages 2 0 R /StructTreeRoot 5 0 R /MarkInfo << /Marked true >> /Lang (${opts.lang ?? "en-US"}) /ViewerPreferences << /DisplayDocTitle true >> >>`,
    `<< /Type /Pages /Kids [${pages.map((_, p) => `${pageObj(p)} 0 R`).join(" ")}] /Count ${pages.length} >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Title ${hexText(title)} /Producer (Bill2Parcel) >>`,
    `<< /Type /StructTreeRoot /K ${elemObj(0)} 0 R /ParentTree 6 0 R /ParentTreeNextKey ${pages.length} >>`,
    `<< /Nums [${parentTree.map((o, p) => `${p} [${o.map((i) => `${elemObj(i)} 0 R`).join(" ")}]`).join(" ")}] >>`,
  ];
  elems.forEach((e, i) => {
    const pg = firstPage(i);
    const k = [...e.kids.map((c) => `${elemObj(c)} 0 R`), ...e.mcrs.map((m) => `<< /Type /MCR /Pg ${pageObj(m.page)} 0 R /MCID ${m.mcid} >>`)];
    objs.push(`<< /Type /StructElem /S /${e.s} /P ${e.parent < 0 ? 5 : elemObj(e.parent)} 0 R${pg === null ? "" : ` /Pg ${pageObj(pg)} 0 R`}${
      e.attrs ? ` /A ${e.attrs}` : ""}${e.alt ? ` /Alt (${pdfText(e.alt)})` : ""} /K [${k.join(" ")}] >>`);
  });
  streams.forEach((stream, p) => {
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R${opts.bold ? ` /F2 ${boldObj} 0 R` : ""} >> >> /Contents ${pageObj(p) + 1} 0 R /StructParents ${p} /Tabs /S >>`);
    objs.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  });
  if (opts.bold) objs.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>");
  let body = "%PDF-1.4\n";
  const offsets: number[] = [];
  objs.forEach((o, i) => {
    offsets.push(body.length); // ASCII only, so a char is a byte
    body += `${i + 1} 0 obj\n${o}\nendobj\n`;
  });
  const xref = body.length;
  body += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  body += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R /Info 4 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(body);
}
