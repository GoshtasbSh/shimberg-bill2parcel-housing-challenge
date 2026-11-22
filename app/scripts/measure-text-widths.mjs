// Session F5r (WP-A) made this script; F3 run 10 added the corner-arc rows of a moving edge, the icons that move with their text run
// and the session id from B2P_SESSION. It measures the F1 text-width record (team lead ruling 2, 2026-11-06; "F2/F5 text width" APPROVED 2026-11-08) of gated frames from the
// last `make figma-diff` run on this machine, and writes allowances.json text_widths "frame:<slug>" entries and tile_baselines.
//
//   node app/scripts/measure-text-widths.mjs <slug,...> [--write] [--tiles] [--date YYYY-MM-DD]
//
// Inputs: app/e2e/figma/report/results/<slug>-<theme>.{json,actual.png,expected.png} (texts, geometryMisses, tileWorst of the run) and
// the design pack (strings/, nodes/). Every value is a measurement (`estimate`):
// - runs: one per build text run of the frame. A Figma TEXT that hugs its text (textAutoResize WIDTH_AND_HEIGHT) is method "box" (the REST
//   box); a fixed-width one (HEIGHT, NONE, TRUNCATE) is method "ink": x and width are the ink span of the Figma PNG inside the node box,
//   because the box is wider than the text. build_w is the Range width of the build, delta_w = build_w - Figma width, dx the left-edge
//   offset, dy the centre offset. Fill = the Figma text fill per colour segment (strings/, alpha x paint opacity, bound variable as token).
// - strips: the pixels the recorded geometry deltas move on the right or left edge of a keyed box that is not text (pixelmatch threshold
//   0.1 with anti-aliased pixels, Figma PNG against build, outside the text masks and masks.json), one rect per row run, as F1 run 11.
// - geometry: every geometry miss of the run on x or width, measured (got - want). Only misses explained by text are written: a TEXT key
//   (its own width), or a box whose x and width shifts are within the summed text deltas of its subtree and of the runs left of it on
//   its row. Anything else is printed as NOT TEXT and left to the gate.
// - tile baselines (--tiles): the run's tileWorst sum per case.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";

const APP = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const PACK = process.env.B2P_FIGMA_PACK ? resolve(process.env.B2P_FIGMA_PACK) : join(APP, "..", "docs", "design", "figma-v2");
const RESULTS = join(APP, "e2e", "figma", "report", "results");
const ALLOW = join(APP, "e2e", "figma", "allowances.json");
const MASKS = join(APP, "e2e", "figma", "masks.json");
const THEMES = ["light", "dark"];
/** A fixed-width TEXT box at most this much wider than its Figma ink hugs the text (measured: side bearings 0.5 to 1.6 px per line). */
const FIT_PX = 3;
/** A painted box hugs its text when its right edge is at most this far right of the text's (padding of chips, badges and buttons). */
const HUG_PX = 24;
/** F3 run 10: the corner rows of a moving edge (at most this many rows from the box top or bottom, the largest radius in the kit) take
 *  the arc rows the edge shift moves, up to ceil(|shift|) + STRIP_ARC_PX columns wide, at most 2 rows high per rect (checks.ts
 *  stripWidthError allows exactly that); before, only the straight-edge window of ceil(|shift|) + 2 columns was read and the shifted
 *  corner arcs stayed in the tile check. */
const ARC_ROWS = 12;
const STRIP_ARC_PX = 12;
/** The schema bound of a tile baseline (app/e2e/figma/lib/checks.ts TILE_BASELINE_MAX). */
const TILE_BASELINE_MAX = 6;

const args = process.argv.slice(2);
const slugs = (args.find((a) => !a.startsWith("--")) ?? "").split(",").filter(Boolean);
const write = args.includes("--write");
const tiles = args.includes("--tiles");
const date = args[args.indexOf("--date") + 1] && args.includes("--date") ? args[args.indexOf("--date") + 1] : new Date().toISOString().slice(0, 10);
if (!slugs.length) throw new Error("usage: measure-text-widths.mjs <slug,...> [--write] [--tiles] [--date YYYY-MM-DD]");

const json = (p) => JSON.parse(readFileSync(p, "utf8"));
const r2 = (v) => Math.round(v * 100) / 100;
const r1 = (v) => Math.round(v * 10) / 10;
// The gate's glyph normalising (app/src/kit/glyphIcons.ts) reduced to what pairing needs: letters and digits only, case folded.
const bare = (t) => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
const cased = (t) => (t.style.textCase === "UPPER" ? t.characters.toUpperCase() : t.style.textCase === "LOWER" ? t.characters.toLowerCase() : t.characters);

/** Ink extent [left, right] of a band (same rule as checks.ts inkSpan: per column the strongest difference from the band's most common
 *  colour; partial end columns). */
function inkSpan(p, [rx, ry, rw, rh]) {
  const x0 = Math.max(0, Math.floor(rx)), x1 = Math.min(p.width, Math.ceil(rx + rw)), y0 = Math.max(0, Math.floor(ry)), y1 = Math.min(p.height, Math.ceil(ry + rh));
  const px = (x, y) => { const i = (y * p.width + x) * 4; const a = p.data[i + 3] / 255; return [p.data[i] * a, p.data[i + 1] * a, p.data[i + 2] * a, p.data[i + 3]]; };
  const count = new Map();
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const k = px(x, y).map(Math.round).join(","); count.set(k, (count.get(k) ?? 0) + 1); }
  const bg = [...count.entries()].sort((a, b) => b[1] - a[1])[0]?.[0].split(",").map(Number);
  if (!bg) return null;
  const col = [];
  let peak = 0;
  for (let x = x0; x < x1; x++) {
    let m = 0;
    for (let y = y0; y < y1; y++) { const c = px(x, y); m = Math.max(m, Math.abs(c[0] - bg[0]) + Math.abs(c[1] - bg[1]) + Math.abs(c[2] - bg[2]) + Math.abs(c[3] - bg[3])); }
    col.push(m);
    peak = Math.max(peak, m);
  }
  if (peak < 24) return null;
  const cov = col.map((m) => Math.min(1, m / peak));
  const first = cov.findIndex((c) => c > 0.05), last = cov.length - 1 - [...cov].reverse().findIndex((c) => c > 0.05);
  return [x0 + first + 1 - cov[first], x0 + last + cov[last]];
}

/** Figma text fill per colour segment: base fill, range overrides (strings/ overrides), alpha = paint alpha x paint opacity x the
 *  opacity of the node and every ancestor (nodes/ opacity, e.g. a dimmed button). */
function fillOf(t, nodeOpacity = 1) {
  const paint = (fills) => {
    const f = (fills ?? []).filter((q) => q.visible !== false && q.type === "SOLID").at(-1);
    if (!f) return null;
    return { rgba: [f.rgba255[0], f.rgba255[1], f.rgba255[2], Math.round(f.rgba255[3] * (f.opacity ?? 1) * nodeOpacity * 1e4) / 1e4], token: f.boundVariable?.name ?? null };
  };
  const base = paint(t.fills);
  const chars = [...t.characters];
  const per = chars.map(() => base);
  // overrides index UTF-16 code units; map them to code points.
  const cu = [];
  let i = 0;
  for (const [ci, ch] of chars.entries()) { for (let k = 0; k < ch.length; k++) cu[i + k] = ci; i += ch.length; }
  for (const o of t.overrides ?? []) { const p = paint(o.fills); if (!p) continue; for (let u = o.start; u < o.end; u++) if (cu[u] !== undefined) per[cu[u]] = p; }
  // F5r ruling A: textDecoration per character (base style, then range overrides); a segment also splits where the decoration changes.
  const deco = chars.map(() => t.style.textDecoration ?? "NONE");
  for (const o of t.overrides ?? []) if (o.textDecoration !== undefined) for (let u = o.start; u < o.end; u++) if (cu[u] !== undefined) deco[cu[u]] = o.textDecoration ?? "NONE";
  const segs = [];
  const up = t.style.textCase === "UPPER", low = t.style.textCase === "LOWER";
  chars.forEach((ch, ci) => {
    const p = per[ci];
    const c = up ? ch.toUpperCase() : low ? ch.toLowerCase() : ch;
    const last = segs.at(-1);
    const d = deco[ci];
    if (last && JSON.stringify(last.rgba) === JSON.stringify(p?.rgba) && last.token === (p?.token ?? null) && (last.decoration ?? "NONE") === d) last.text += c;
    else segs.push({ text: c, rgba: p?.rgba ?? [0, 0, 0, 0], token: p?.token ?? null, ...(d !== "NONE" ? { decoration: d } : {}) });
  });
  return segs;
}

const parseGeo = (g) => {
  const m = g.match(/^(.*): want ([-\d.,]+) got ([-\d.,]+)$/);
  return m ? { key: m[1], want: m[2].split(",").map(Number), got: m[3].split(",").map(Number) } : null;
};

/** Pixels differing between Figma and build (pixelmatch threshold 0.1, anti-aliased pixels included), as a 0/1 map. */
function diffMap(expected, actual) {
  const out = new PNG({ width: expected.width, height: expected.height });
  pixelmatch(expected.data, actual.data, out.data, expected.width, expected.height, { threshold: 0.1, includeAA: true, diffMask: true, alpha: 0 });
  const m = new Uint8Array(expected.width * expected.height);
  for (let i = 0; i < m.length; i++) m[i] = out.data[i * 4 + 3] > 0 ? 1 : 0;
  return m;
}

const inside = (x, y, [rx, ry, rw, rh]) => x >= rx && x < rx + rw && y >= ry && y < ry + rh;

function measure(slug, theme) {
  const res = json(join(RESULTS, `${slug}-${theme}.json`));
  const strings = json(join(PACK, "strings", theme, `${slug}.json`)).texts.filter((t) => t.visible !== false);
  const nodes = new Map(json(join(PACK, "nodes", theme, `${slug}.json`)).nodes.map((n) => [n.key, n]));
  const expected = PNG.sync.read(readFileSync(join(RESULTS, `${slug}-${theme}.expected.png`)));
  const actual = PNG.sync.read(readFileSync(join(RESULTS, `${slug}-${theme}.actual.png`)));
  const notes = [];

  const opacityOf = (key) => [...nodes.values()].filter((q) => key === q.key || key.startsWith(`${q.key}/`)).reduce((o, q) => o * (q.opacity ?? 1), 1);
  // Pair the build runs (gate order = strings order, keys without a text box skipped) with their Figma TEXT nodes.
  const runs = [];
  let j = 0;
  for (const t of strings) {
    const d = res.texts[j];
    if (!d || bare(d.text) !== bare(cased(t))) continue;
    j++;
    const n = nodes.get(t.key);
    // A fixed-width Figma box that hugs its ink (within FIT_PX: the side bearings of one line) is the text width, as a WIDTH_AND_HEIGHT box.
    let fixed = t.style.textAutoResize !== "WIDTH_AND_HEIGHT";
    let figma = n.box.slice();
    let method = "box";
    if (fixed) {
      const span = inkSpan(expected, n.box);
      if (!span) notes.push(`NO INK ${t.key} (box ${n.box.join(",")} outside the frame PNG or blank): method box, fixed-width`);
      else if (n.box[2] - (span[1] - span[0]) <= FIT_PX) fixed = false;
      else { figma = [r2(span[0]), n.box[1], r2(span[1] - span[0]), n.box[3]]; method = "ink"; }
    }
    const [bx, by, bw, bh] = d.box;
    if (d.size !== t.style.fontSize || d.weight !== t.style.fontWeight) notes.push(`TYPE ${t.key}: build ${d.size}/${d.weight}, Figma ${t.style.fontSize}/${t.style.fontWeight}`);
    runs.push({
      key: t.key, fixed, autoResize: t.style.textAutoResize,
      run: {
        text: d.text, line: 0, figma, build_w: r2(bw), delta_w: r2(bw - figma[2]), size: t.style.fontSize, weight: t.style.fontWeight, method, label: "estimate",
        fill: fillOf(t, opacityOf(t.key)), fill_src: `strings/${theme}/${slug}.json node ${t.id} fills${t.overrides?.length ? " and range overrides" : ""} (pack, ${theme} mode)`,
        dx: r2(bx - figma[0]), dy: r2(by + bh / 2 - (figma[1] + figma[3] / 2)),
      },
    });
  }
  if (j !== res.texts.length) notes.push(`UNPAIRED build runs from #${j}: ${res.texts.slice(j).map((d) => d.text.slice(0, 30)).join(" | ")}`);
  for (const r of runs) if (Math.abs(r.run.dy) > 0.75) notes.push(`DY ${r.key}: ${r.run.dy} (> 0.75, a vertical layout miss, not text width)`);

  // Geometry: x/width misses explained by text.
  const runOf = new Map(runs.map((r) => [r.key, r]));
  const geometry = [];
  const notText = [];
  const sumAbs = runs.reduce((t, r) => t + Math.abs(r.run.delta_w), 0);
  for (const g of res.geometryMisses.map(parseGeo).filter(Boolean)) {
    const dx = r1(g.got[0] - g.want[0]), dw = r1(g.got[2] - g.want[2]);
    // A y or height miss only (x and width within the gate's 1 px, read from the one-decimal miss string) is no text-width record.
    if (Math.abs(dx) < 0.95 && Math.abs(dw) < 0.95) continue;
    const n = nodes.get(g.key);
    const why = n?.type === "TEXT" ? (runOf.get(g.key)?.fixed ? "fixed" : "text") : "box";
    if (why === "box") {
      // A box follows text when its width change is the summed width change of the hugging text runs inside it (within 0.6 px, the
      // one-decimal rounding of the miss strings and the sub-pixel snap of each run) and its x shift is within the entry's run deltas.
      const sub = runs.filter((r) => r.key.startsWith(`${g.key}/`) && !r.fixed);
      const subSum = sub.reduce((t, r) => t + r.run.delta_w, 0);
      const okW = Math.abs(dw) <= 1 || sub.some((r) => Math.abs(r.run.delta_w - dw) <= 0.6) || Math.abs(subSum - dw) <= 0.6 || (sub.length > 0 && Math.abs(dw) <= sub.reduce((t, r) => t + Math.abs(r.run.delta_w), 0) + 0.6);
      const okX = Math.abs(dx) <= sumAbs;
      if (!okW || !okX) { notText.push(`${g.key}: dx ${dx} dw ${dw} (subtree text ${r2(subSum)})`); continue; }
    }
    geometry.push({ key: g.key, dx, dw, why });
  }
  return { res, runs, geometry, notText, notes, expected, actual };
}

/** Edge strips: per recorded box (not TEXT), the columns its recorded shift moves on the left edge (dx) and right edge (dx + dw), the rows
 *  of its Figma box, only pixels that differ and lie outside the text masks and masks.json; one rect per row run of differing pixels. */
function strips(slug, theme, m, entryRuns, maskRects) {
  const { expected, actual } = m;
  const diff = diffMap(expected, actual);
  const W = expected.width;
  const nodes = new Map(json(join(PACK, "nodes", theme, `${slug}.json`)).nodes.map((n) => [n.key, n]));
  const textRects = entryRuns.map((r) => {
    const bx = r.figma[0] + r.dx;
    const x0 = Math.floor(Math.min(r.figma[0], bx)), x1 = Math.ceil(Math.max(r.figma[0] + r.figma[2], bx + r.figma[2] + r.delta_w));
    return [x0, Math.floor(r.figma[1]), x1 - x0, Math.ceil(r.figma[1] + r.figma[3]) - Math.floor(r.figma[1])];
  });
  const masked = (x, y) => textRects.some((q) => inside(x, y, q)) || maskRects.some((q) => inside(x, y, q));
  const out = [];
  const taken = new Uint8Array(diff.length);
  // Painted boxes that hug their text but move less than the gate's 1 px (no geometry record): the right edge follows the summed width
  // delta of the hugging runs on the row of the rightmost run (a step badge, a section chip). Only boxes whose right edge lies within
  // HUG_PX of that run's right edge count, so a fixed-width panel that merely contains text is never stripped.
  const recorded = new Set(m.geometry.map((q) => q.key));
  const hugs = [];
  for (const n of nodes.values()) {
    if (n.type === "TEXT" || recorded.has(n.key) || !(n.hasVisibleFill || n.hasVisibleStroke)) continue;
    const inner = m.runs.filter((r) => r.key.startsWith(`${n.key}/`) && r.run.method === "box" && !r.fixed);
    if (!inner.length) continue;
    const last = inner.reduce((a, b) => (b.run.figma[0] + b.run.figma[2] > a.run.figma[0] + a.run.figma[2] ? b : a));
    const cy = last.run.figma[1] + last.run.figma[3] / 2;
    if (n.box[0] + n.box[2] - (last.run.figma[0] + last.run.figma[2]) > HUG_PX) continue;
    const dw = r1(inner.filter((r) => Math.abs(r.run.figma[1] + r.run.figma[3] / 2 - cy) < 4).reduce((t, r) => t + r.run.delta_w, 0));
    // F3 run 10: a box that also hugs its first run on the left (a toggle pill after a narrower label) moves with that run's dx.
    const first = inner.reduce((a, b) => (b.run.figma[0] < a.run.figma[0] ? b : a));
    // Its content starts within HUG_PX of its left edge (the first run, or an icon left of it in the same row).
    const lead = Math.min(first.run.figma[0], ...[...nodes.values()].filter((q) => q.key.startsWith(`${n.key}/`) && /\/Icon\/[^/]+\[\d+\]$/.test(q.key) && Math.abs(q.box[1] + q.box[3] / 2 - cy) < 8).map((q) => q.box[0]));
    const dx = lead - n.box[0] <= HUG_PX && Math.abs(first.run.figma[1] + first.run.figma[3] / 2 - cy) < 4 ? r1(first.run.dx) : 0;
    if (Math.abs(dw) >= 0.2 || Math.abs(dx) >= 0.2) hugs.push({ key: n.key, dx, dw, why: "box" });
  }
  for (const g of [...m.geometry.filter((q) => q.why === "box"), ...hugs]) {
    const n = nodes.get(g.key);
    if (!n) continue;
    const [nx, ny, nw, nh] = n.box;
    for (const [edge, shift] of [[nx, g.dx], [nx + nw, g.dx + g.dw]]) {
      if (Math.abs(shift) < 0.05) continue;
      const lo = Math.floor(Math.min(edge, edge + shift)) - 1, hi = Math.ceil(Math.max(edge, edge + shift)) + 1; // columns [lo, hi)
      const width = Math.min(hi - lo, Math.ceil(Math.abs(shift)) + 2);
      const c0 = Math.round((lo + hi - width) / 2);
      const y0 = Math.max(0, Math.floor(ny) - 1), y1 = Math.min(expected.height, Math.ceil(ny + nh) + 1);
      const rows = [];
      const arcs = [];
      // The arc window reaches inward from the edge (right edge: to the left; left edge: to the right).
      const inward = edge === nx ? 1 : -1;
      const arcW = Math.ceil(Math.abs(shift)) + STRIP_ARC_PX;
      const a0 = inward > 0 ? c0 : c0 + width - arcW;
      for (let y = y0; y < y1; y++) {
        let run = null;
        const arcRow = y < Math.floor(ny) + ARC_ROWS || y >= Math.ceil(ny + nh) - ARC_ROWS;
        if (arcRow) {
          // One run per row inside the arc window; a run wider than the straight window goes to the 2-row arc rects.
          let ar = null;
          for (let x = Math.max(0, a0); x < Math.min(W, a0 + arcW); x++) {
            const on = diff[y * W + x] && !masked(x, y) && !taken[y * W + x];
            if (on) { taken[y * W + x] = 1; if (ar && ar[1] === x) ar[1] = x + 1; else { if (ar) arcs.push([ar[0], y, ar[1] - ar[0], 1]); ar = [x, x + 1]; } }
          }
          if (ar) arcs.push([ar[0], y, ar[1] - ar[0], 1]);
          continue;
        }
        for (let x = Math.max(0, c0); x < Math.min(W, c0 + width); x++) {
          const on = diff[y * W + x] && !masked(x, y) && !taken[y * W + x];
          if (on) { taken[y * W + x] = 1; if (run && run[1] === x) run[1] = x + 1; else { if (run) rows.push([run[0], y, run[1] - run[0], 1]); run = [x, x + 1]; } }
        }
        if (run) rows.push([run[0], y, run[1] - run[0], 1]);
      }
      // Merge identical column runs on consecutive rows.
      const merged = [];
      for (const q of rows) {
        const p = merged.find((s) => s[0] === q[0] && s[2] === q[2] && s[1] + s[3] === q[1]);
        if (p) p[3] += 1; else merged.push(q.slice());
      }
      // Arc rows: pairs of consecutive rows with the same columns merge (at most 2 rows high, the arc-row schema bound).
      for (const q of arcs) {
        const p = merged.find((t) => t.arc && t[0] === q[0] && t[2] === q[2] && t[1] + t[3] === q[1] && t[3] < 2);
        if (p) p[3] += 1; else { const t = q.slice(); t.arc = true; merged.push(t); }
      }
      for (const rect of merged.map((t) => t.slice(0, 4))) out.push({ rect, delta: shift === g.dx ? g.dx : r1(g.dx + g.dw), why: `${edge === nx ? "left" : "right"} edge of ${n.type} "${n.name}" (${g.key.slice(slug.length + 1)}, Figma x ${edge}) moves with the text delta (measured ${new Date().toISOString().slice(0, 10)} on this Mac: pixels that differ, pixelmatch 0.1 with anti-aliasing, outside the text masks)` });
    }
  }
  // F3 run 10: an icon beside a run in the same row of the same parent (a footer link, a toggle pill, an action) moves with that run (its
  // left edge dx when the icon is left of the text, dx + delta_w when right of it). A shifted icon differs only in the columns its stroke
  // edges cross, so per row each run of differing pixels at most ceil(|shift|) + 2 wide is a strip (the straight-edge schema bound); a
  // wider run (another glyph, a missing stroke) is never stripped and stays in the pixel diff and the tile check.
  for (const n of nodes.values()) {
    if (!/\/Icon\/[^/]+\[\d+\]$/.test(n.key) || recorded.has(n.key)) continue;
    const parent = n.key.replace(/\/Icon\/[^/]+\[\d+\]$/, "");
    const [nx, ny, nw, nh] = n.box;
    const cy = ny + nh / 2;
    const near = m.runs.filter((r) => r.key.startsWith(`${parent}/`) && !r.key.includes("/Icon/") && Math.abs(r.run.figma[1] + r.run.figma[3] / 2 - cy) < 8)
      .sort((a, b) => Math.abs(a.run.figma[0] - nx) - Math.abs(b.run.figma[0] - nx))[0];
    if (!near) continue;
    const shift = r2(nx < near.run.figma[0] ? near.run.dx : near.run.dx + near.run.delta_w);
    if (Math.abs(shift) < 0.3) continue;
    const base = Math.ceil(Math.abs(shift)) + 2;
    const x0 = Math.max(0, Math.floor(nx - Math.abs(shift)) - 1), x1 = Math.min(W, Math.ceil(nx + nw + Math.abs(shift)) + 1);
    for (let y = Math.max(0, Math.floor(ny) - 1); y < Math.min(expected.height, Math.ceil(ny + nh) + 1); y++) {
      let run = null;
      const flush = () => { if (run && run[1] - run[0] <= base) { for (let x = run[0]; x < run[1]; x++) taken[y * W + x] = 1; out.push({ rect: [run[0], y, run[1] - run[0], 1], delta: shift, why: `${n.type} "${n.name}" (${n.key.slice(slug.length + 1)}) moves with the text run "${near.run.text.slice(0, 30)}" (shift ${shift}; per row, pixels that differ in runs at most ceil(|shift|) + 2 wide; measured ${date} on this Mac)` }); } run = null; };
      for (let x = x0; x < x1; x++) {
        const on = diff[y * W + x] && !masked(x, y) && !taken[y * W + x];
        if (on) { if (run && run[1] === x) run[1] = x + 1; else { flush(); run = [x, x + 1]; } } else if (run) flush();
      }
      flush();
    }
  }
  return out;
}

/** Index of the bracket that closes the one at `open` (JSON text; brackets inside strings skipped). */
function closeOf(text, open) {
  let depth = 0, str = false;
  for (let i = open; i < text.length; i++) {
    const c = text[i];
    if (str) { if (c === "\\") i++; else if (c === '"') str = false; continue; }
    if (c === '"') str = true;
    else if (c === "[" || c === "{") depth++;
    else if (c === "]" || c === "}") { depth--; if (depth === 0) return i; }
  }
  throw new Error("unbalanced JSON");
}
/** Add-only edit of allowances.json as text (the file keeps its own number format, e.g. 1.0): replace the entry with the same id, or
 *  append it to text_widths; set or append each tile baseline key. */
function splice(text, entries, baselines) {
  for (const e of entries) {
    const body = JSON.stringify(e, null, 1).split("\n").map((l) => `  ${l}`).join("\n");
    const at = text.indexOf(`"id": ${JSON.stringify(e.id)}`);
    if (at >= 0) { const o = text.lastIndexOf("{", at); text = text.slice(0, o) + body.trimStart() + text.slice(closeOf(text, o) + 1); continue; }
    const arr = text.indexOf("[", text.indexOf('"text_widths": ['));
    const end = closeOf(text, arr);
    const head = text.slice(0, end).replace(/\s*$/, "");
    text = `${head},\n${body}\n ${text.slice(end)}`;
  }
  for (const [k, v] of Object.entries(baselines)) {
    if (v === null) { text = text.replace(new RegExp(`,\\n\\s*"${k.replace(/[/]/g, "\\/")}": [-\\d.]+`), ""); continue; }
    const re = new RegExp(`("${k.replace(/[/]/g, "\\/")}": )[-\\d.]+`);
    if (re.test(text)) { text = text.replace(re, `$1${v}`); continue; }
    const obj = text.indexOf("{", text.indexOf('"tile_baselines": {'));
    const end = closeOf(text, obj);
    const head = text.slice(0, end).replace(/\s*$/, "");
    text = `${head},\n  ${JSON.stringify(k)}: ${v}\n ${text.slice(end)}`;
  }
  return text;
}

const newEntries = [];
const newTiles = {};
const masks = json(MASKS).masks;
const summary = [];
for (const slug of slugs) for (const theme of THEMES) {
  const m = measure(slug, theme);
  const mrects = masks.filter((q) => q.frame === slug && q.theme === theme).flatMap((q) => (q.rect ? [q.rect] : []))
    .concat(m.res.masks.map((q) => q.rect));
  const runs = m.runs.map((r) => r.run);
  const st = strips(slug, theme, m, runs, mrects);
  const fixedKeys = m.geometry.filter((g) => g.why === "fixed");
  const textKeys = m.geometry.filter((g) => g.why !== "fixed");
  const id = `TW-${slug}-${theme}`;
  const measured = [
    ...m.runs.map((r) => `"${r.run.text.slice(0, 24)}" ${r.run.method} ${r.run.build_w} vs Figma ${r.run.figma[2]} (${r.run.delta_w >= 0 ? "+" : ""}${r.run.delta_w})`),
    `keyed boxes: ${textKeys.map((g) => `${g.key.slice(slug.length + 1)} dx ${g.dx} dw ${g.dw}`).join("; ") || "none"}`,
    `fixed-width TEXT (Range ink vs fixed Figma box): ${fixedKeys.map((g) => `${g.key.slice(slug.length + 1)} dx ${g.dx} dw ${g.dw}`).join("; ") || "none"}`,
    `strips: ${st.length} rects, ${st.reduce((t, s) => t + s.rect[2] * s.rect[3], 0)} px`,
  ].join("; ");
  const entry = {
    id, kind: "text-width", target: `frame:${slug}`, theme, tol_px: 0.25, label: "estimate", runs, strips: st,
    geometry: m.geometry.map(({ key, dx, dw }) => ({ key, dx, dw })),
    measured: `estimate, measured ${date} on this Mac (macOS, Chromium of the gate, FIGMA_REQUIRED=1 B2P_SESSION=${process.env.B2P_SESSION ?? "F5"} make figma-diff): ${measured}`,
    reason: "Decision D1 wght-only Inter advance widths against Figma's Inter (team lead ruling 2, 2026-11-06; STATUS \"F2/F5 text width\" APPROVED 2026-11-08): the text runs and the boxes that hug them follow the text width; text boxes and the edge strips that follow the text width are masked from the pixel diff. Figma fixed-width TEXT box, Range ink narrower (lead ruling 2026-11-08): the fixed-width TEXT keys are recorded as geometry with the measured dx/dw.",
    approved_by: "team lead", approved_date: "2026-11-08",
  };
  summary.push({ slug, theme, runs: runs.length, strips: st.length, geometry: m.geometry.length, fixed: fixedKeys.length, notText: m.notText, notes: m.notes, tile: m.res.tileWorst });
  if (write) newEntries.push(entry);
  // A baseline above the schema bound (checks.ts TILE_BASELINE_MAX 6) is not written: that tile is a defect to fix or report, never a record.
  if (tiles && m.res.tileWorst) {
    if (m.res.tileWorst.sum <= TILE_BASELINE_MAX) newTiles[`frame:${slug}/${theme}`] = m.res.tileWorst.sum;
    else { newTiles[`frame:${slug}/${theme}`] = null; m.notes.push(`TILE ${m.res.tileWorst.sum} at ${m.res.tileWorst.x},${m.res.tileWorst.y} over ${TILE_BASELINE_MAX}: no baseline written`); }
  }
}
if (write || tiles) writeFileSync(ALLOW, splice(readFileSync(ALLOW, "utf8"), newEntries, newTiles));
for (const s of summary) {
  console.log(`${s.slug} ${s.theme}: runs ${s.runs}, strips ${s.strips}, geometry ${s.geometry} (fixed-width ${s.fixed}), tileWorst ${JSON.stringify(s.tile)}`);
  for (const n of s.notes) console.log(`  NOTE ${n}`);
  for (const n of s.notText) console.log(`  NOT TEXT ${n}`);
}
