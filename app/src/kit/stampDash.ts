// The dashed-stamp edge (Not backtested, Proxy, Illustrative): Figma fits a whole number of dashes on each side, so the dash period
// depends on the stamp's size; this computes the SVG dasharray for the edge rect and keeps it current with one shared ResizeObserver.
// Session F1 made it (dashed-stamp fix run). Truth measured on the six dashed page-04 PNGs: dash centres 6 px in from each corner, n
// periods = round((side - 12) / 5), dash 3/5 of the period (the 3 on 2 pattern scaled), one dash on each corner arc between the side gaps.
// F1 resume 3 (R1): the corner radius is the Figma 6 px, so the first and last dash of each side are centred on the arc ends.

const R = 6; // the dashed line runs on the outer edge with the Figma 6 px radius (components.css .stamp.dashed .edge .line)
const C = 6; // dash centre distance from the box corner, measured on the PNGs
/** Length of one corner arc of the edge path (the browser's own measure replaces it at run time). */
export const ARC = (Math.PI / 2) * R;

/** Dash layout of one side of full length `len` px: n periods between the end dash centres (C px from each corner). */
export function sideDashes(len: number): { n: number; period: number; dash: number } {
  const span = len - 2 * C;
  const n = span > 0 ? Math.max(1, Math.round(span / 5)) : 0;
  const period = n ? span / n : 5;
  return { n, period, dash: 0.6 * period };
}

const f = (v: number) => String(Math.round(v * 1000) / 1000);

/**
 * stroke-dasharray for the edge rect of a w x h stamp. The rect path starts where the top straight part begins and runs clockwise:
 * top, corner, right, corner, bottom, corner, left, corner. Dashes that cross the path start wrap round, so the list may start with a
 * part dash and end with its other part and a zero gap. `arc` is the corner length as the browser measures the rect path (Chromium's is
 * about 2.5% under the true quarter circle), so later sides keep their phase.
 */
export function stampDashArray(w: number, h: number, arc: number = ARC): string {
  const sides = [w, h, w, h].map((len) => ({ len, ...sideDashes(len) }));
  const dashes: Array<[number, number]> = [];
  const firsts: number[] = [];
  const lasts: number[] = [];
  let at = 0;
  for (const s of sides) {
    const straight = s.len - 2 * R;
    const centres = s.n ? Array.from({ length: s.n + 1 }, (_, k) => at + C - R + k * s.period) : [at + straight / 2];
    firsts.push(centres[0] - s.dash / 2);
    lasts.push(centres[centres.length - 1] + s.dash / 2);
    for (const c of centres) dashes.push([c - s.dash / 2, c + s.dash / 2]);
    at += straight + arc;
  }
  // One dash on each corner arc, filling what the gaps of the two sides leave (the last corner wraps to the first top dash).
  const out: Array<[number, number]> = [];
  let k = 0;
  for (let i = 0; i < 4; i++) {
    const next = (i + 1) % 4;
    const nextFirst = firsts[next] + (next === 0 ? at : 0);
    const a = lasts[i] + (sides[i].period - sides[i].dash);
    const b = nextFirst - (sides[next].period - sides[next].dash);
    while (k < dashes.length && dashes[k][0] < lasts[i]) out.push(dashes[k++]);
    if (b > a) out.push([a, b]);
  }
  // Wrap every interval into [0, at): a dash that starts before the path start is split into its head (at the end) and its tail.
  const segs: Array<[number, number]> = [];
  for (const [a, b] of out) {
    if (a < 0) { segs.push([0, b]); segs.push([a + at, at]); } else if (b > at) { segs.push([a, at]); segs.push([0, b - at]); } else segs.push([a, b]);
  }
  segs.sort((p, q) => p[0] - q[0]);
  const list: number[] = segs[0][0] > 0 ? [0, segs[0][0]] : [];
  for (let i = 0; i < segs.length; i++) list.push(segs[i][1] - segs[i][0], (i + 1 < segs.length ? segs[i + 1][0] : at) - segs[i][1]);
  return list.map(f).join(" ");
}

const edges = new WeakMap<Element, SVGRectElement>();
let ro: ResizeObserver | undefined;

/**
 * Ref callback for a dashed stamp: one shared ResizeObserver sets the edge rect's dasharray from the stamp's border box. The observer
 * runs after layout and before paint, and only writes a style on an absolutely placed SVG, so there is no flash and no layout thrash.
 * Without ResizeObserver (server render, tests) the CSS fallback dash stays.
 */
export function watchDashes(el: HTMLElement | null): (() => void) | undefined {
  const rect = el?.querySelector<SVGRectElement>("svg.edge rect.line");
  if (!el || !rect || typeof ResizeObserver === "undefined") return undefined;
  ro ??= new ResizeObserver((entries) => {
    // Read every size and path length first, then write, so one callback never forces a second style pass.
    const todo: Array<[SVGRectElement, number, number, number]> = [];
    for (const e of entries) {
      const r = edges.get(e.target);
      const box = e.borderBoxSize?.[0];
      const w = box ? box.inlineSize : e.contentRect.width;
      const h = box ? box.blockSize : e.contentRect.height;
      if (r && w > 0 && h > 0) todo.push([r, w, h, (r.getTotalLength() - 2 * (w - 2 * R) - 2 * (h - 2 * R)) / 4]);
    }
    for (const [r, w, h, arc] of todo) {
      r.style.strokeDasharray = stampDashArray(w, h, arc > 0 ? arc : ARC);
      r.style.strokeDashoffset = "0";
    }
  });
  edges.set(el, rect);
  ro.observe(el);
  return () => { ro?.unobserve(el); edges.delete(el); };
}
