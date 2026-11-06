// Check helpers for the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0): masks.json schema and gate rules, pixelmatch frame and region diff,
// meta region parsing, geometry coverage and token colour matching. Pure functions over buffers and plain objects, so vitest covers them.
// Session F1 made it (WP3); gate.spec.ts runs them on each rendered frame. The F1 resume run added the D1 opsz rule, geometry on every
// keyed element (B5), both-axis exemptions, mask keys checked against keys/ and the D5 glyph normalising of type strings. F1 resume 3 added
// the component verdict with the icon-only anti-aliasing allowance of allowances.json (team lead, 2026-11-06) and its guard.
import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";
import { normaliseGlyphs } from "../../../src/kit/glyphIcons.ts";

export { normaliseGlyphs };

export type Rect = [number, number, number, number];
export type Rgba = [number, number, number, number];
export type MaskEntry = {
  id?: string;
  frame: string;
  theme: "light" | "dark";
  rect?: Rect;
  key?: string;
  keys?: string[];
  kind: string;
  reason: string;
  approved_by: string;
  approved_date: string | null;
  area_pct: number | null;
  large_area: boolean;
  exempt?: string[];
};
export type FigmaNode = { key: string; type: string; visible: boolean; box: number[]; hasVisibleFill: boolean; hasVisibleStroke: boolean; isIconRoot: boolean; textLines?: number | null };

/** Proposed v3-e mask cap (`estimate`): masks may cover at most this share of a frame unless every mask there is large_area. */
export const MASK_CAP_PCT = 5;
/** Pass values (proposed, `estimate`, confirmed at v3-e). */
export const PASS = { threshold: 0.1, framePct: 0.5, regionPct: 1.5, geometryPx: 1 } as const;

const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Schema check of the whole masks.json: every entry names frame, theme, rect or keys, kind, reason, approved_by, approved_date, area_pct, large_area. */
export function validateMasksFile(file: unknown): string[] {
  const errors: string[] = [];
  const masks = (file as { masks?: unknown }).masks;
  if (!Array.isArray(masks)) return ["masks.json: no masks array"];
  masks.forEach((m: Record<string, unknown>, i) => {
    const at = `masks[${i}]${typeof m.id === "string" ? ` (${m.id})` : ""}`;
    if (typeof m.frame !== "string" || !m.frame) errors.push(`${at}: frame missing`);
    if (m.theme !== "light" && m.theme !== "dark") errors.push(`${at}: theme must be light or dark`);
    const rectOk = Array.isArray(m.rect) && m.rect.length === 4 && m.rect.every((n) => typeof n === "number");
    const keysOk = typeof m.key === "string" || (Array.isArray(m.keys) && m.keys.length > 0 && m.keys.every((k) => typeof k === "string"));
    if (!rectOk && !keysOk) errors.push(`${at}: needs rect or keys`);
    if (typeof m.kind !== "string" || !m.kind) errors.push(`${at}: kind missing`);
    for (const f of ["reason", "approved_by", "approved_date", "area_pct", "large_area"]) if (!(f in m)) errors.push(`${at}: ${f} missing`);
    if ("reason" in m && (typeof m.reason !== "string" || !m.reason.trim())) errors.push(`${at}: reason empty`);
    if ("approved_by" in m && (typeof m.approved_by !== "string" || !m.approved_by.trim())) errors.push(`${at}: approved_by empty`);
    if ("large_area" in m && typeof m.large_area !== "boolean") errors.push(`${at}: large_area must be true or false`);
    if ("approved_date" in m && m.approved_by !== "PENDING" && !(typeof m.approved_date === "string" && DATE.test(m.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
  });
  return errors;
}

/** Share of a w x h frame (percent) covered by the union of the rects, counted per pixel so overlaps count once. */
export function maskArea(rects: Rect[], w: number, h: number): number {
  const bits = new Uint8Array(w * h);
  for (const [x, y, rw, rh] of rects) {
    for (let yy = Math.max(0, Math.floor(y)); yy < Math.min(h, Math.ceil(y + rh)); yy++)
      for (let xx = Math.max(0, Math.floor(x)); xx < Math.min(w, Math.ceil(x + rw)); xx++) bits[yy * w + xx] = 1;
  }
  let n = 0;
  for (const b of bits) n += b;
  return (100 * n) / (w * h);
}

/** Gate rules for the masks of one frame and theme: approved (not PENDING, dated, with a reason) and within the cap. */
export function maskGateErrors(entries: MaskEntry[], w: number, h: number, rectsOf: (e: MaskEntry) => Rect[] = (e) => (e.rect ? [e.rect] : [])): string[] {
  const errors: string[] = [];
  for (const e of entries) {
    const id = e.id ?? `${e.frame}/${e.theme}/${e.kind}`;
    if (!e.reason?.trim()) errors.push(`mask ${id}: reason missing`);
    if (!e.approved_by?.trim()) errors.push(`mask ${id}: approved_by missing`);
    else if (e.approved_by === "PENDING") errors.push(`mask ${id}: approved_by PENDING (needs the team lead's OK)`);
    if (!e.approved_date || !DATE.test(e.approved_date)) errors.push(`mask ${id}: approved_date missing`);
  }
  const pct = maskArea(entries.flatMap(rectsOf), w, h);
  if (pct > MASK_CAP_PCT && !entries.every((e) => e.large_area)) errors.push(`masks cover ${pct.toFixed(2)}% of the frame, over the ${MASK_CAP_PCT}% cap`);
  return errors;
}

export type DiffResult = { sizeError: string | null; pct: number; regions: Array<{ name: string; pct: number }>; diffPng: Buffer | null };

/** pixelmatch (threshold 0.1, anti-aliasing ignored) of the render against the Figma PNG; masked rects are copied from the truth first. */
export function diffImages(expected: Buffer, actual: Buffer, masks: Rect[], regions: Array<{ name: string; rect: Rect }>): DiffResult {
  const e = PNG.sync.read(expected);
  const a = PNG.sync.read(actual);
  if (e.width !== a.width || e.height !== a.height) {
    return { sizeError: `render is ${a.width}x${a.height}, Figma PNG is ${e.width}x${e.height}`, pct: 100, regions: [], diffPng: null };
  }
  const { width: w, height: h } = e;
  for (const [x, y, rw, rh] of masks) {
    for (let yy = Math.max(0, Math.floor(y)); yy < Math.min(h, Math.ceil(y + rh)); yy++)
      for (let xx = Math.max(0, Math.floor(x)); xx < Math.min(w, Math.ceil(x + rw)); xx++) {
        const i = (yy * w + xx) * 4;
        for (let c = 0; c < 4; c++) a.data[i + c] = e.data[i + c];
      }
  }
  const out = new PNG({ width: w, height: h });
  const n = pixelmatch(e.data, a.data, out.data, w, h, { threshold: PASS.threshold, includeAA: false });
  const diffAt = (x: number, y: number) => {
    const i = (y * w + x) * 4;
    return out.data[i] === 255 && out.data[i + 1] === 0 && out.data[i + 2] === 0;
  };
  const regionPcts = regions.map(({ name, rect: [rx, ry, rw, rh] }) => {
    let count = 0;
    let total = 0;
    for (let y = Math.max(0, Math.floor(ry)); y < Math.min(h, Math.ceil(ry + rh)); y++)
      for (let x = Math.max(0, Math.floor(rx)); x < Math.min(w, Math.ceil(rx + rw)); x++) { total++; if (diffAt(x, y)) count++; }
    return { name, pct: total ? (100 * count) / total : 0 };
  });
  return { sizeError: null, pct: (100 * n) / (w * h), regions: regionPcts, diffPng: PNG.sync.write(out) };
}

/** Top-level regions of a frame: the direct children of the root element in meta/<theme>/<slug>.xml, boxes relative to the frame. */
export function regionsFromMeta(xml: string): Array<{ name: string; rect: Rect }> {
  const out: Array<{ name: string; rect: Rect }> = [];
  let depth = 0;
  for (const m of xml.matchAll(/<(\/?)([\w-]+)([^>]*?)(\/?)>/g)) {
    const [, close, , attrs, selfClose] = m;
    if (close) { depth--; continue; }
    if (depth === 1) {
      const a = Object.fromEntries([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map((x) => [x[1], x[2]]));
      out.push({ name: `${a.name}[${a.id}]`, rect: [Number(a.x), Number(a.y), Number(a.width), Number(a.height)] });
    }
    if (!selfClose) depth++;
  }
  return out;
}

/** Nodes the geometry check requires (section 5.0 check 3): visible, non-empty, inside the area; TEXT, icon roots, filled or stroked boxes. */
export function requiredNodes<T extends FigmaNode>(nodes: T[], area: Rect): T[] {
  const iconRoots = nodes.filter((n) => n.isIconRoot).map((n) => `${n.key}/`);
  const [ax, ay, aw, ah] = area;
  return nodes.filter((n) => {
    const [x, y, w, h] = n.box;
    if (!n.visible || !(w > 0 && h > 0)) return false;
    if (x >= ax + aw || y >= ay + ah || x + w <= ax || y + h <= ay) return false;
    if (iconRoots.some((p) => n.key.startsWith(p))) return false;
    if (n.type === "TEXT" || n.isIconRoot) return true;
    return ["FRAME", "RECTANGLE", "INSTANCE"].includes(n.type) && (n.hasVisibleFill || n.hasVisibleStroke);
  });
}

export function withinBox(want: number[], got: number[], tol: number, skip: Set<number> = new Set()): boolean {
  return want.every((v, i) => skip.has(i) || Math.abs(v - got[i]) <= tol);
}

/** Every rgb()/rgba() colour in a computed value (color, background, border, box-shadow, fill, stroke). */
export function parseColours(value: string): Rgba[] {
  return [...value.matchAll(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+))?\s*\)/g)].map((m) => [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])]);
}

/** A colour matches a token when every channel is within 1 and alpha within 0.01. */
export function colourMatches(c: Rgba, tokens: Rgba[]): boolean {
  return tokens.some((t) => Math.abs(t[0] - c[0]) <= 1 && Math.abs(t[1] - c[1]) <= 1 && Math.abs(t[2] - c[2]) <= 1 && Math.abs(t[3] - c[3]) <= 0.01);
}

/** An effect style of effects.json (WP2: the colour check compares box-shadows to these). */
export type EffectStyle = { name: string; effects: Array<{ type: string; visible: boolean; radius: number; spread?: number; offset: { x: number; y: number }; color: { rgba255: number[] } }> };
export type Shadow = { rgba: Rgba; x: number; y: number; blur: number; spread: number; inset: boolean };

/** Computed box-shadow ("rgba(...) x y blur spread[ inset], ...") as a list; Chromium always writes the colour first. */
export function parseShadows(value: string): Shadow[] {
  if (!value || value === "none") return [];
  const parts = value.split(/,(?![^(]*\))/).map((s) => s.trim());
  return parts.map((p) => {
    const rgba = parseColours(p)[0] ?? [0, 0, 0, 1];
    const nums = p.replace(/rgba?\([^)]*\)/, "").match(/-?[\d.]+px/g)?.map((n) => parseFloat(n)) ?? [];
    return { rgba, x: nums[0] ?? 0, y: nums[1] ?? 0, blur: nums[2] ?? 0, spread: nums[3] ?? 0, inset: /\binset\b/.test(p) };
  });
}

/**
 * Section 5.0 check 5 for effects: a blurred or offset shadow must equal a visible DROP_SHADOW of an effects.json style (offset, blur =
 * radius, spread, colour within 1 per channel and 0.01 alpha); a solid ring (no blur, no offset, e.g. the FA4 focus ring) must be a token.
 */
export function shadowMisses(value: string, styles: EffectStyle[], tokens: Rgba[]): string[] {
  const out: string[] = [];
  const drops = styles.flatMap((s) => s.effects.filter((e) => e.type === "DROP_SHADOW" && e.visible).map((e) => ({ name: s.name, e })));
  for (const sh of parseShadows(value)) {
    if (sh.rgba[3] === 0) continue;
    const label = `shadow rgba(${sh.rgba.join(",")}) ${sh.x}px ${sh.y}px ${sh.blur}px ${sh.spread}px`;
    if (sh.blur === 0 && sh.x === 0 && sh.y === 0) {
      if (!colourMatches(sh.rgba, tokens)) out.push(`${label}: ring colour is no token`);
      continue;
    }
    const hit = drops.some(({ e }) => !sh.inset && e.offset.x === sh.x && e.offset.y === sh.y && e.radius === sh.blur && (e.spread ?? 0) === sh.spread && colourMatches(sh.rgba, [e.color.rgba255 as Rgba]));
    if (!hit) out.push(`${label}: matches no effects.json style`);
  }
  return out;
}

/** Every colour stop of a computed background-image gradient must be a token (a transparent stop is allowed). */
export function gradientMisses(value: string, tokens: Rgba[]): string[] {
  if (!/gradient\(/.test(value)) return [];
  return parseColours(value).filter((c) => c[3] !== 0 && !colourMatches(c, tokens)).map((c) => `gradient stop rgba(${c.join(",")}) is no token`);
}

/**
 * Check 4 opsz rule. A packaged opsz axis (opsz not null): font-optical-sizing auto and no opsz in font-variation-settings. The
 * wght-only Inter of decision D1 (opsz null, figmaOpsz 14): no opsz in font-variation-settings, and the Figma opsz, when recorded, is 14.
 */
export function opszMisses(font: { opsz: { min: number; max: number } | null; figmaOpsz?: number }, computed: { variation: string; opticalSizing?: string }, figmaOpsz: number | null): string[] {
  const out: string[] = [];
  const hasOpsz = /opsz/.test(computed.variation);
  if (font.opsz) {
    if (computed.opticalSizing !== "auto" || hasOpsz) out.push(`opsz: font-optical-sizing ${computed.opticalSizing}, variation ${computed.variation}`);
    return out;
  }
  if (font.figmaOpsz === undefined) return out;
  if (hasOpsz) out.push(`opsz: variation ${computed.variation} sets opsz on the wght-only file`);
  if (figmaOpsz !== null && figmaOpsz !== font.figmaOpsz) out.push(`opsz: Figma opsz ${figmaOpsz}, fixed ${font.figmaOpsz} (decision D1)`);
  return out;
}

/** Box indices a mask exemption skips: geometry.x -> 0, geometry.y -> 1, both when both are named. */
export function skipAxes(exempt: Set<string> | undefined): Set<number> {
  const s = new Set<number>();
  if (exempt?.has("geometry.x")) s.add(0);
  if (exempt?.has("geometry.y")) s.add(1);
  return s;
}

export type DomBox = { key: string; box: Rect; textBox?: Rect | null; lines?: number };
export type GeometryResult = { required: number; matched: number; unmatched: string[]; misses: string[] };

/**
 * Check 3: coverage of the required nodes (exactly one element each), and +-1 px geometry for EVERY element that carries a
 * data-figma-key with a node box (B5), required or not. TEXT uses the Range box for x and width and the element box for y and height.
 */
export function geometryCheck(nodes: FigmaNode[], dom: DomBox[], area: Rect, exempt: Map<string, Set<string>>): GeometryResult {
  const byKey = new Map<string, DomBox[]>();
  for (const it of dom) byKey.set(it.key, [...(byKey.get(it.key) ?? []), it]);
  const nodeOf = new Map(nodes.map((n) => [n.key, n]));
  const required = requiredNodes(nodes, area).filter((n) => !exempt.get(n.key)?.has("all"));
  const r: GeometryResult = { required: required.length, matched: 0, unmatched: [], misses: [] };
  const requiredKeys = new Set(required.map((n) => n.key));
  for (const n of required) {
    const els = byKey.get(n.key) ?? [];
    if (els.length !== 1) r.unmatched.push(`${n.key} (${els.length} elements)`);
    else r.matched++;
  }
  for (const [key, els] of byKey) {
    const n = nodeOf.get(key);
    if (!n || exempt.get(key)?.has("all")) continue;
    if (els.length !== 1 && !requiredKeys.has(key)) { r.unmatched.push(`${key} (${els.length} elements)`); continue; }
    if (els.length !== 1) continue;
    const el = els[0];
    // TEXT: x and width from the Range (the ink run), y and height from the keyed element, because a Range box is the font's
    // content area (about 1.2 em) while Figma's text box is lines x line-height (WP2; the element must be a line box, not inline).
    const got: Rect = n.type === "TEXT" && el.textBox ? [el.textBox[0], el.box[1], el.textBox[2], el.box[3]] : el.box;
    if (!withinBox(n.box, got, PASS.geometryPx, skipAxes(exempt.get(key)))) r.misses.push(`${key}: want ${n.box.map((v) => v.toFixed(1)).join(",")} got ${got.map((v) => v.toFixed(1)).join(",")}`);
    if (n.type === "TEXT" && n.textLines && el.lines !== n.textLines) r.misses.push(`${key}: ${el.lines} lines, Figma ${n.textLines}`);
  }
  return r;
}

/** Every key a mask names must be a key of the frame (keys/<slug>.json); a missing one is an error, never silently ignored. */
export function maskKeyErrors(masks: MaskEntry[], keys: Record<string, unknown>): string[] {
  const out: string[] = [];
  for (const m of masks) for (const k of [...(m.keys ?? []), ...(m.key ? [m.key] : [])]) if (!(k in keys)) out.push(`mask ${m.id ?? `${m.frame}/${m.theme}/${m.kind}`}: key ${k} not in keys/`);
  return out;
}

/** An allowances.json entry: a higher diff cap for the matching component names, under the anti-aliasing guard (aaOnlyMisses). */
export type AaAllowance = {
  id: string; match: string; kind: "anti-aliasing"; cap_pct: number; max_ink_diff: number; ink_ratio: [number, number]; max_centroid_px: number;
  reason: string; approved_by: string; approved_date: string | null;
};
/** Highest cap an allowance may set: the team lead's approved 2% (2026-11-06). */
export const ALLOWANCE_CAP_PCT = 2;

/** Schema check of allowances.json: a name prefix pattern ("icon-*"), the guard numbers within the approved limits, reason and approval. */
export function validateAllowancesFile(file: unknown): string[] {
  const list = (file as { allowances?: unknown }).allowances;
  if (!Array.isArray(list)) return ["allowances.json: no allowances array"];
  const errors: string[] = [];
  list.forEach((a: Record<string, unknown>, i) => {
    const at = `allowances[${i}]${typeof a.id === "string" ? ` (${a.id})` : ""}`;
    if (typeof a.id !== "string" || !a.id) errors.push(`${at}: id missing`);
    if (typeof a.match !== "string" || !/^[a-z0-9-]+-\*$/.test(a.match)) errors.push(`${at}: match must be a name prefix like icon-*`);
    if (a.kind !== "anti-aliasing") errors.push(`${at}: kind must be anti-aliasing`);
    if (typeof a.cap_pct !== "number" || !(a.cap_pct > PASS.framePct && a.cap_pct <= ALLOWANCE_CAP_PCT)) errors.push(`${at}: cap_pct must be over ${PASS.framePct} and at most ${ALLOWANCE_CAP_PCT}`);
    if (typeof a.max_ink_diff !== "number" || !(a.max_ink_diff >= 0 && a.max_ink_diff <= 8)) errors.push(`${at}: max_ink_diff must be 0 to 8`);
    const r = a.ink_ratio as number[];
    if (!Array.isArray(r) || r.length !== 2 || !(r[0] >= 0.95 && r[1] <= 1.05 && r[0] <= 1 && r[1] >= 1)) errors.push(`${at}: ink_ratio must lie within 0.95..1.05`);
    if (typeof a.max_centroid_px !== "number" || !(a.max_centroid_px >= 0 && a.max_centroid_px < 0.5)) errors.push(`${at}: max_centroid_px must be under 0.5`);
    if (typeof a.reason !== "string" || !a.reason.trim()) errors.push(`${at}: reason empty`);
    if (typeof a.approved_by !== "string" || !a.approved_by.trim()) errors.push(`${at}: approved_by empty`);
    else if (a.approved_by === "PENDING") errors.push(`${at}: approved_by PENDING (needs the team lead's OK)`);
    if (!(typeof a.approved_date === "string" && DATE.test(a.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
  });
  return errors;
}

/** The approved allowance whose prefix pattern matches a component name, if any (an entry failing the schema never applies). */
export function allowanceFor(name: string, list: AaAllowance[]): AaAllowance | undefined {
  return list.find((a) => validateAllowancesFile({ allowances: [a] }).length === 0 && name.startsWith(a.match.slice(0, -1)));
}

/**
 * The anti-aliasing guard: what must hold for a diff to be stroke-edge rasterising only. On straight-alpha renders over a transparent
 * background: (1) every pixelmatch-differing pixel is an edge pixel (partly covered in either image, or with ink and background in its
 * 3 x 3 block); (2) every pixel inked (alpha 96+) in both images has the same ink within max_ink_diff per channel, and there is such a
 * pixel; (3) the ink total (sum of alpha) is within ink_ratio of Figma's; (4) the alpha-weighted centroid moves at most max_centroid_px.
 * A wrong fill token fails 2, a missing path 3, a shifted icon 4. Returns the misses; empty means anti-aliasing only.
 */
export function aaOnlyMisses(expected: Buffer, actual: Buffer, a: AaAllowance): string[] {
  const e = PNG.sync.read(expected);
  const g = PNG.sync.read(actual);
  if (e.width !== g.width || e.height !== g.height) return [`size ${g.width}x${g.height} vs ${e.width}x${e.height}`];
  const { width: w, height: h } = e;
  const out = new PNG({ width: w, height: h });
  pixelmatch(e.data, g.data, out.data, w, h, { threshold: PASS.threshold, includeAA: false });
  const al = (d: Buffer, x: number, y: number) => (x < 0 || y < 0 || x >= w || y >= h ? 0 : d[(y * w + x) * 4 + 3]);
  const boundary = (d: Buffer, x: number, y: number) => {
    let lo = false, hi = false;
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { if (al(d, x + dx, y + dy) < 128) lo = true; else hi = true; }
    return lo && hi;
  };
  const misses: string[] = [];
  let inkE = 0, inkG = 0, xE = 0, yE = 0, xG = 0, yG = 0, both = 0, worst = 0, interior = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    const ae = e.data[i + 3], ag = g.data[i + 3];
    inkE += ae; inkG += ag; xE += ae * x; yE += ae * y; xG += ag * x; yG += ag * y;
    if (ae >= 96 && ag >= 96) { both++; for (let c = 0; c < 3; c++) worst = Math.max(worst, Math.abs(e.data[i + c] - g.data[i + c])); }
    if (out.data[i] === 255 && out.data[i + 1] === 0 && out.data[i + 2] === 0) {
      const edge = (ae > 0 && ae < 255) || (ag > 0 && ag < 255) || boundary(e.data, x, y) || boundary(g.data, x, y);
      if (!edge) interior++;
    }
  }
  if (interior) misses.push(`${interior} differing pixels off the ink edges`);
  if (!both) misses.push("ink colour: no pixel inked in both images");
  else if (worst > a.max_ink_diff) misses.push(`ink colour differs by ${worst}/255 (allowed ${a.max_ink_diff})`);
  const ratio = inkE ? inkG / inkE : 0;
  if (!(ratio >= a.ink_ratio[0] && ratio <= a.ink_ratio[1])) misses.push(`ink total ${ratio.toFixed(3)} of Figma (allowed ${a.ink_ratio.join("..")})`);
  if (inkE && inkG) {
    const dx = xG / inkG - xE / inkE, dy = yG / inkG - yE / inkE;
    if (Math.max(Math.abs(dx), Math.abs(dy)) > a.max_centroid_px) misses.push(`ink centroid moved ${dx.toFixed(2)},${dy.toFixed(2)} px (allowed ${a.max_centroid_px})`);
  }
  return misses;
}

export type Verdict = DiffResult & { pass: boolean; allowance: string | null; guard: string[] };

/** Component gate verdict: pass at the 0.5% cap; over it, only a matching approved allowance up to its cap with a clean guard passes. */
export function componentVerdict(name: string, expected: Buffer, actual: Buffer, allowances: AaAllowance[]): Verdict {
  const d = diffImages(expected, actual, [], []);
  if (d.sizeError) return { ...d, pass: false, allowance: null, guard: [] };
  if (d.pct <= PASS.framePct) return { ...d, pass: true, allowance: null, guard: [] };
  const a = allowanceFor(name, allowances);
  if (!a) return { ...d, pass: false, allowance: null, guard: [] };
  const guard = d.pct > a.cap_pct ? [`diff ${d.pct.toFixed(2)}% is over the ${a.cap_pct}% allowance cap`] : aaOnlyMisses(expected, actual, a);
  return { ...d, pass: guard.length === 0, allowance: a.id, guard };
}
