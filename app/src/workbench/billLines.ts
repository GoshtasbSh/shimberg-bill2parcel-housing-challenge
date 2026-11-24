// The review page's bill reader (lead walk 2026-11-23): where a rule's quote sits in the bill's numbered lines. Pure functions; the
// page draws the whole bill, marks every rule's cited lines softly and the focused rule's lines and exact quote strongly.

export type Line = { number: number; text: string };
/** One piece of a line's text; mark is true for the part that is the focused rule's quote. */
export type Piece = { text: string; mark: boolean };

const norm = (s: string): string => s.toLowerCase().replace(/[“”]/g, '"').replace(/[‘’]/g, "'");

/** The lines from..to joined as the bill reads them (a line ending in "-" joins the next without a space), with where each starts. */
function joined(lines: Line[]): { text: string; starts: number[] } {
  let text = "";
  const starts: number[] = [];
  lines.forEach((l, i) => {
    if (i > 0 && !text.endsWith("-")) text += " ";
    starts.push(text.length);
    text += l.text;
  });
  return { text, starts };
}

/** Each line's pieces with the quote marked where it is found inside lines from..to (whitespace and case loose); none marked if not found. */
export function quotePieces(lines: Line[], from: number, to: number, quote: string): Map<number, Piece[]> {
  const out = new Map<number, Piece[]>();
  const range = lines.filter((l) => l.number >= from && l.number <= to);
  const { text, starts } = joined(range);
  const words = norm(quote).split(/\s+/).filter(Boolean);
  let hit: [number, number] | null = null;
  if (words.length) {
    const re = new RegExp(words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s*"), "i");
    const m = re.exec(norm(text));
    if (m) hit = [m.index, m.index + m[0].length];
  }
  range.forEach((l, i) => {
    const a = starts[i];
    const b = a + l.text.length;
    if (!hit || hit[1] <= a || hit[0] >= b) return out.set(l.number, [{ text: l.text, mark: false }]);
    const s = Math.max(hit[0], a) - a;
    const e = Math.min(hit[1], b) - a;
    const pieces: Piece[] = [];
    if (s > 0) pieces.push({ text: l.text.slice(0, s), mark: false });
    pieces.push({ text: l.text.slice(s, e), mark: true });
    if (e < l.text.length) pieces.push({ text: l.text.slice(e), mark: false });
    out.set(l.number, pieces);
  });
  return out;
}

/** For each line number, the ids of the rules whose citation covers it (for the soft marks and the rule tags at a range's first line). */
export function citedBy(rules: Array<{ id: string; citation?: { line_start?: number | null; line_end?: number | null } | null }>): Map<number, string[]> {
  const by = new Map<number, string[]>();
  for (const r of rules) {
    const a = r.citation?.line_start;
    const b = r.citation?.line_end ?? a;
    if (a == null || b == null) continue;
    for (let n = a; n <= b; n++) by.set(n, [...(by.get(n) ?? []), r.id]);
  }
  return by;
}
