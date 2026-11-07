// Check helpers for the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0): masks.json schema and gate rules, pixelmatch frame and region diff,
// meta region parsing, geometry coverage and token colour matching. Pure functions over buffers and plain objects, so vitest covers them.
// Session F1 made it (WP3); gate.spec.ts runs them on each rendered frame. The F1 resume run added the D1 opsz rule, geometry on every
// keyed element (B5), both-axis exemptions, mask keys checked against keys/ and the D5 glyph normalising of type strings. F1 resume 3 added
// the component verdict with the icon-only anti-aliasing allowance of allowances.json (team lead, 2026-11-06) and its guard. F1 resume
// run 9 (BUG T) added the per-run text colour against the recorded Figma fill, and the icon guard on icon boxes inside components (2b).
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
  /** Component masks (frame "component:<name>", ruling 3 of 2026-11-06): the measured value the mask hides, and exact pixel rects. */
  measured?: string;
  rects?: Rect[];
};

/** The pixel rects of a rect-based mask entry (rect, or the exact rects of a component mask). */
export function maskRects(m: MaskEntry): Rect[] {
  return [...(m.rect ? [m.rect] : []), ...(m.rects ?? [])];
}
export type FigmaNode = { key: string; type: string; visible: boolean; box: number[]; hasVisibleFill: boolean; hasVisibleStroke: boolean; isIconRoot: boolean; textLines?: number | null };

/** Proposed v3-e mask cap (`estimate`): masks may cover at most this share of a frame unless every mask there is large_area. */
export const MASK_CAP_PCT = 5;
/** Pass values (proposed, `estimate`, confirmed at v3-e). */
export const PASS = { threshold: 0.1, framePct: 0.5, regionPct: 1.5, geometryPx: 1 } as const;

const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Schema check of the whole masks.json: every entry names frame, theme, rect or keys, kind, reason, approved_by, approved_date, area_pct,
 *  large_area; a component mask (frame "component:<name>") also needs a rect and a measured value (ruling 3, 2026-11-06). */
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
    if (!rectOk && !keysOk && !(Array.isArray(m.rects) && m.rects.length)) errors.push(`${at}: needs rect or keys`);
    if (typeof m.kind !== "string" || !m.kind) errors.push(`${at}: kind missing`);
    for (const f of ["reason", "approved_by", "approved_date", "area_pct", "large_area"]) if (!(f in m)) errors.push(`${at}: ${f} missing`);
    if ("reason" in m && (typeof m.reason !== "string" || !m.reason.trim())) errors.push(`${at}: reason empty`);
    if ("approved_by" in m && (typeof m.approved_by !== "string" || !m.approved_by.trim())) errors.push(`${at}: approved_by empty`);
    if ("large_area" in m && typeof m.large_area !== "boolean") errors.push(`${at}: large_area must be true or false`);
    if ("approved_date" in m && m.approved_by !== "PENDING" && !(typeof m.approved_date === "string" && DATE.test(m.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
    if (typeof m.frame === "string" && m.frame.startsWith("component:")) {
      const rectsOk = Array.isArray(m.rects) && m.rects.length > 0 && m.rects.every((r) => Array.isArray(r) && r.length === 4 && r.every((n: unknown) => typeof n === "number"));
      if (!rectOk && !rectsOk) errors.push(`${at}: component masks need a rect or rects (the exact region)`);
      if (typeof m.measured !== "string" || !m.measured.trim()) errors.push(`${at}: measured value missing`);
    }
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

/** The render with every masked rect copied from the truth (the same masking diffImages applies), as a PNG buffer. */
export function applyMasks(expected: Buffer, actual: Buffer, masks: Rect[]): Buffer {
  const e = PNG.sync.read(expected);
  const a = PNG.sync.read(actual);
  if (e.width !== a.width || e.height !== a.height) return actual;
  copyRects(e, a, masks);
  return PNG.sync.write(a);
}

function copyRects(e: PNG, a: PNG, masks: Rect[]): void {
  const { width: w, height: h } = e;
  for (const [x, y, rw, rh] of masks) {
    for (let yy = Math.max(0, Math.floor(y)); yy < Math.min(h, Math.ceil(y + rh)); yy++)
      for (let xx = Math.max(0, Math.floor(x)); xx < Math.min(w, Math.ceil(x + rw)); xx++) {
        const i = (yy * w + xx) * 4;
        for (let c = 0; c < 4; c++) a.data[i + c] = e.data[i + c];
      }
  }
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
  copyRects(e, a, masks);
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
export function geometryCheck(nodes: FigmaNode[], dom: DomBox[], area: Rect, exempt: Map<string, Set<string>>, textDeltas: Map<string, { dx: number; dw: number }> = new Map()): GeometryResult {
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
    // Ruling 2: a key with a recorded text delta (x, width) must lie between Figma and Figma + delta, within TEXT_TOL_PX, on those axes.
    const td = textDeltas.get(key);
    const skip = skipAxes(exempt.get(key));
    if (td) {
      const band = (want: number, d: number, v: number) => v >= want + Math.min(0, d) - TEXT_TOL_PX && v <= want + Math.max(0, d) + TEXT_TOL_PX;
      if (!band(n.box[0], td.dx, got[0]) || !band(n.box[2], td.dw, got[2])) r.misses.push(`${key}: x,width ${got[0].toFixed(2)},${got[2].toFixed(2)} outside the recorded text delta ${td.dx},${td.dw} of Figma ${n.box[0]},${n.box[2]}`);
      skip.add(0); skip.add(2);
    }
    if (!withinBox(n.box, got, PASS.geometryPx, skip)) r.misses.push(`${key}: want ${n.box.map((v) => v.toFixed(1)).join(",")} got ${got.map((v) => v.toFixed(1)).join(",")}`);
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
  /** Measured real-icon ink ratio (build / Figma, `estimate`) per "icon-<name>/<theme>" where it lies outside ink_ratio: the band is
   *  applied to ratio / baseline (Figma rasterises coverage in 1/16 steps, so small strokes carry more ink than Chromium's analytic AA). */
  ink_baseline?: Record<string, number>;
  reason: string; approved_by: string; approved_date: string | null;
};
/** Highest cap an allowance may set: the team lead's approved 2% (2026-11-06). */
export const ALLOWANCE_CAP_PCT = 2;

/** Schema check of the anti-aliasing entries of allowances.json: match exactly "icon-*", the guard numbers within the approved limits
 * (ink_ratio 0.97..1.03, ruling 1 of 2026-11-06), reason and approval. Text-width entries are checked by validateTextWidths. */
export function validateAllowancesFile(file: unknown): string[] {
  const list = (file as { allowances?: unknown }).allowances;
  if (!Array.isArray(list)) return ["allowances.json: no allowances array"];
  const errors: string[] = [];
  list.forEach((a: Record<string, unknown>, i) => {
    const at = `allowances[${i}]${typeof a.id === "string" ? ` (${a.id})` : ""}`;
    if (typeof a.id !== "string" || !a.id) errors.push(`${at}: id missing`);
    if (a.match !== "icon-*") errors.push(`${at}: match must be exactly icon-* (ruling 1, 2026-11-06)`);
    if (a.kind !== "anti-aliasing") errors.push(`${at}: kind must be anti-aliasing`);
    if (typeof a.cap_pct !== "number" || !(a.cap_pct > PASS.framePct && a.cap_pct <= ALLOWANCE_CAP_PCT)) errors.push(`${at}: cap_pct must be over ${PASS.framePct} and at most ${ALLOWANCE_CAP_PCT}`);
    if (typeof a.max_ink_diff !== "number" || !(a.max_ink_diff >= 0 && a.max_ink_diff <= 8)) errors.push(`${at}: max_ink_diff must be 0 to 8`);
    const r = a.ink_ratio as number[];
    if (!Array.isArray(r) || r.length !== 2 || !(r[0] >= 0.97 && r[1] <= 1.03 && r[0] <= 1 && r[1] >= 1)) errors.push(`${at}: ink_ratio must lie within 0.97..1.03`);
    if (typeof a.max_centroid_px !== "number" || !(a.max_centroid_px >= 0 && a.max_centroid_px < 0.5)) errors.push(`${at}: max_centroid_px must be under 0.5`);
    if (a.ink_baseline !== undefined && !(typeof a.ink_baseline === "object" && a.ink_baseline && Object.entries(a.ink_baseline).every(([k, v]) => /^icon-[a-z0-9-]+\/(light|dark)$/.test(k) && typeof v === "number" && v >= 0.85 && v <= 1.15)))
      errors.push(`${at}: ink_baseline must map icon-<name>/<theme> to a measured ratio within 0.85..1.15`);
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

/** Lost or added ink (ruling 1): a pixel with alpha 160+ in one image and 32 or less in the other is never anti-aliasing. */
export const INK_ON = 160;
export const INK_OFF = 32;
/** Shape-level lost or added ink: an 8-connected shape of pixels over INK_OFF whose peak reaches SHAPE_PEAK in one image, with no pixel
 *  over INK_OFF under it in the other (a removed dot the size of the Figma info dot, 2 x 2 px at alpha 144, stays under INK_ON). */
export const SHAPE_PEAK = 96;

/** Shapes of one image (alpha over INK_OFF, peak SHAPE_PEAK+) with no ink over INK_OFF in the other: count and first pixel. */
function orphanShapes(a: Buffer, b: Buffer, w: number, h: number): { n: number; first: string } {
  const seen = new Uint8Array(w * h);
  let n = 0, first = "";
  for (let s = 0; s < w * h; s++) {
    if (seen[s] || a[s * 4 + 3] <= INK_OFF) continue;
    const stack = [s];
    seen[s] = 1;
    let peak = 0, covered = false;
    while (stack.length) {
      const p = stack.pop()!;
      peak = Math.max(peak, a[p * 4 + 3]);
      if (b[p * 4 + 3] > INK_OFF) covered = true;
      const x = p % w, y = (p - x) / w;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const xx = x + dx, yy = y + dy, q = yy * w + xx;
        if (xx < 0 || yy < 0 || xx >= w || yy >= h || seen[q] || a[q * 4 + 3] <= INK_OFF) continue;
        seen[q] = 1;
        stack.push(q);
      }
    }
    if (peak >= SHAPE_PEAK && !covered && !n++) first = `${s % w},${Math.floor(s / w)}`;
  }
  return { n, first };
}

/**
 * The anti-aliasing guard: what must hold for a diff to be stroke-edge rasterising only. On straight-alpha renders over a transparent
 * background: (1) every pixelmatch-differing pixel is an edge pixel (partly covered in either image, or with ink and background in its
 * 3 x 3 block); (2) every pixel inked (alpha 96+) in both images has the same ink within max_ink_diff per channel, and there is such a
 * pixel; (3) the ink total (sum of alpha) is within ink_ratio of Figma's; (4) the alpha-weighted centroid moves at most max_centroid_px;
 * (5) no pixel is inked (alpha INK_ON+) in one image and empty (alpha INK_OFF or less) in the other (lost or added ink, ruling 1), and no
 * ink shape (peak SHAPE_PEAK+) of one image lies on empty pixels of the other.
 * A wrong fill token fails 2, a missing path 3 and 5, a shifted icon 4 and 5, a removed dot 5. Returns the misses; empty means anti-aliasing only.
 */
export function aaOnlyMisses(expected: Buffer, actual: Buffer, a: AaAllowance, key = "", baseline?: number): string[] {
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
  let inkE = 0, inkG = 0, xE = 0, yE = 0, xG = 0, yG = 0, both = 0, worst = 0, interior = 0, lost = 0, added = 0;
  let firstLost = "", firstAdded = "";
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    const ae = e.data[i + 3], ag = g.data[i + 3];
    inkE += ae; inkG += ag; xE += ae * x; yE += ae * y; xG += ag * x; yG += ag * y;
    if (ae >= INK_ON && ag <= INK_OFF && !lost++) firstLost = `${x},${y}`;
    if (ag >= INK_ON && ae <= INK_OFF && !added++) firstAdded = `${x},${y}`;
    if (ae >= 96 && ag >= 96) { both++; for (let c = 0; c < 3; c++) worst = Math.max(worst, Math.abs(e.data[i + c] - g.data[i + c])); }
    if (out.data[i] === 255 && out.data[i + 1] === 0 && out.data[i + 2] === 0) {
      const edge = (ae > 0 && ae < 255) || (ag > 0 && ag < 255) || boundary(e.data, x, y) || boundary(g.data, x, y);
      if (!edge) interior++;
    }
  }
  const lostShapes = orphanShapes(e.data, g.data, w, h), addedShapes = orphanShapes(g.data, e.data, w, h);
  if (lostShapes.n) misses.push(`lost ink shape: ${lostShapes.n} Figma shape(s) (first at ${lostShapes.first}) with no build ink over ${INK_OFF}`);
  if (addedShapes.n) misses.push(`added ink shape: ${addedShapes.n} build shape(s) (first at ${addedShapes.first}) with no Figma ink over ${INK_OFF}`);
  if (lost) misses.push(`lost ink at ${lost} pixels (first ${firstLost}): Figma alpha ${INK_ON}+ where the build has ${INK_OFF} or less`);
  if (added) misses.push(`added ink at ${added} pixels (first ${firstAdded}): build alpha ${INK_ON}+ where Figma has ${INK_OFF} or less`);
  if (interior) misses.push(`${interior} differing pixels off the ink edges`);
  if (!both) misses.push("ink colour: no pixel inked in both images");
  else if (worst > a.max_ink_diff) misses.push(`ink colour differs by ${worst}/255 (allowed ${a.max_ink_diff})`);
  const base = baseline ?? a.ink_baseline?.[key] ?? 1;
  const ratio = inkE ? inkG / inkE / base : 0;
  if (!(ratio >= a.ink_ratio[0] && ratio <= a.ink_ratio[1])) misses.push(`ink total ${ratio.toFixed(3)} of Figma${base !== 1 ? ` over the recorded baseline ${base}` : ""} (allowed ${a.ink_ratio.join("..")})`);
  if (inkE && inkG) {
    const dx = xG / inkG - xE / inkE, dy = yG / inkG - yE / inkE;
    if (Math.max(Math.abs(dx), Math.abs(dy)) > a.max_centroid_px) misses.push(`ink centroid moved ${dx.toFixed(2)},${dy.toFixed(2)} px (allowed ${a.max_centroid_px})`);
  }
  return misses;
}

export type Verdict = DiffResult & { pass: boolean; allowance: string | null; guard: string[] };

/** An icon inside a component (ruling 2b, team lead 2026-11-06): the whole-pixel box of the icon in the specimen, the icon's Figma ink
 *  colour (token resolved in the theme), its source and approval. The box is masked from the component diff and gated by the icon guard. */
export type ComponentIcon = {
  id: string; target: string; theme: "light" | "dark"; icon: string; box: Rect; ink: Rgba; ink_token: string; src: string;
  /** Measured ink total of this box over Figma's (`estimate`, F1 resume 3): replaces the standalone icon baseline, because the unmix of an
   *  icon over an opaque fill reads a different ink total than a straight-alpha render of the icon alone. */
  ink_baseline?: number;
  measured: string; reason: string; approved_by: string; approved_date: string | null;
};

/** Schema check of the component_icons list of allowances.json. */
export function validateComponentIcons(file: unknown): string[] {
  const list = (file as { component_icons?: unknown }).component_icons;
  if (!Array.isArray(list)) return ["allowances.json: no component_icons array"];
  const errors: string[] = [];
  list.forEach((c: Record<string, unknown>, i) => {
    const at = `component_icons[${i}]${typeof c.id === "string" ? ` (${c.id})` : ""}`;
    if (typeof c.id !== "string" || !c.id) errors.push(`${at}: id missing`);
    if (typeof c.target !== "string" || !/^component:[a-z0-9-]+$/.test(c.target) || c.target.startsWith("component:icon-")) errors.push(`${at}: target must be component:<name> of a non-icon component`);
    if (c.theme !== "light" && c.theme !== "dark") errors.push(`${at}: theme must be light or dark`);
    if (typeof c.icon !== "string" || !/^icon-[a-z0-9-]+$/.test(c.icon)) errors.push(`${at}: icon must be icon-<name>`);
    if (!isRect(c.box) || !(c.box as number[]).every(Number.isInteger) || !((c.box as number[])[2] > 0 && (c.box as number[])[3] > 0)) errors.push(`${at}: box must be whole pixels [x, y, w, h]`);
    const ink = c.ink as number[];
    if (!Array.isArray(ink) || ink.length !== 4 || !ink.every((n) => typeof n === "number")) errors.push(`${at}: ink must be rgba`);
    if (c.ink_baseline !== undefined && !(typeof c.ink_baseline === "number" && c.ink_baseline >= 0.85 && c.ink_baseline <= 1.15)) errors.push(`${at}: ink_baseline must be a measured ratio within 0.85..1.15`);
    for (const f of ["ink_token", "src", "measured", "reason"]) if (typeof c[f] !== "string" || !(c[f] as string).trim()) errors.push(`${at}: ${f} empty`);
    if (typeof c.approved_by !== "string" || !c.approved_by.trim()) errors.push(`${at}: approved_by empty`);
    else if (c.approved_by === "PENDING") errors.push(`${at}: approved_by PENDING (needs the team lead's OK)`);
    if (!(typeof c.approved_date === "string" && DATE.test(c.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
  });
  return errors;
}

/** The most common alpha of a crop (0: the icon sits on a transparent part of the component). */
function commonAlpha(p: PNG): number {
  const count = new Array<number>(256).fill(0);
  for (let i = 3; i < p.data.length; i += 4) count[p.data[i]]++;
  return count.indexOf(Math.max(...count));
}

/** The most common rgb of an opaque crop (the component fill under the icon). */
function commonRgb(p: PNG): [number, number, number] {
  const count = new Map<number, number>();
  let best = 0, bestN = 0;
  for (let i = 0; i < p.data.length; i += 4) {
    const k = (p.data[i] << 16) | (p.data[i + 1] << 8) | p.data[i + 2];
    const n = (count.get(k) ?? 0) + 1;
    count.set(k, n);
    if (n > bestN) { bestN = n; best = k; }
  }
  return [best >> 16, (best >> 8) & 255, best & 255];
}

/** The icon box of an opaque render as a straight-alpha icon render: per pixel the coverage of the ink over the component fill
 *  (projection of pixel - fill on ink - fill), and the colour that coverage implies (fill + (pixel - fill) / coverage). */
function unmix(p: PNG, [bx, by, bw, bh]: Rect, bg: [number, number, number], ink: Rgba): { png: Buffer; opaque: boolean } {
  const out = new PNG({ width: bw, height: bh });
  const v = [ink[0] - bg[0], ink[1] - bg[1], ink[2] - bg[2]];
  const vv = v[0] * v[0] + v[1] * v[1] + v[2] * v[2] || 1;
  let opaque = true;
  for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++) {
    const i = ((by + y) * p.width + bx + x) * 4, o = (y * bw + x) * 4;
    if (p.data[i + 3] !== 255) opaque = false;
    const d = [p.data[i] - bg[0], p.data[i + 1] - bg[1], p.data[i + 2] - bg[2]];
    const a = Math.max(0, Math.min(1, (d[0] * v[0] + d[1] * v[1] + d[2] * v[2]) / vv));
    for (let c = 0; c < 3; c++) out.data[o + c] = a > 0 ? Math.max(0, Math.min(255, Math.round(bg[c] + d[c] / a))) : ink[c];
    out.data[o + 3] = Math.round(a * 255);
  }
  return { png: PNG.sync.write(out), opaque };
}

/** Ruling 2b: the icon guard (aaOnlyMisses with the icon allowance and the icon's recorded baseline) on an icon box inside a component.
 *  Both renders must be opaque there with the same component fill (within 1 per channel); the box is turned into straight-alpha icon
 *  renders over that fill with the Figma ink, so a wrong icon, a moved icon or a wrong ink colour fails as it does on a standalone icon. */
export function iconBoxMisses(expected: Buffer, actual: Buffer, ci: ComponentIcon, allowances: AaAllowance[]): string[] {
  const e = PNG.sync.read(expected), g = PNG.sync.read(actual);
  const [bx, by, bw, bh] = ci.box;
  const at = `${ci.icon} box ${ci.box.join(",")}`;
  if (e.width !== g.width || e.height !== g.height) return [`${at}: size ${g.width}x${g.height} vs ${e.width}x${e.height}`];
  if (bx < 0 || by < 0 || bx + bw > e.width || by + bh > e.height) return [`${at}: outside the ${e.width}x${e.height} specimen`];
  const a = allowanceFor(ci.icon, allowances);
  if (!a) return [`${at}: no approved icon allowance matches ${ci.icon}`];
  const crop = (p: PNG) => { const c = new PNG({ width: bw, height: bh }); PNG.bitblt(p, c, bx, by, bw, bh, 0, 0); return c; };
  const ce = crop(e), cg = crop(g);
  const key = `${ci.icon}/${ci.theme}`;
  // F1 resume 3 (BUG 5): an icon on a transparent part of the component (the trace-chain chevrons between steps) is already a
  // straight-alpha icon render; both crops must be transparent there, then the guard runs on them directly.
  const clearE = commonAlpha(ce) === 0, clearG = commonAlpha(cg) === 0;
  if (clearE || clearG) {
    if (clearE !== clearG) return [`${at}: the icon box background is ${clearG ? "transparent" : "opaque"} in the build, ${clearE ? "transparent" : "opaque"} in Figma`];
    return aaOnlyMisses(PNG.sync.write(ce), PNG.sync.write(cg), a, key, ci.ink_baseline).map((m) => `${at}: ${m}`);
  }
  const bgE = commonRgb(ce), bgG = commonRgb(cg);
  const out: string[] = [];
  if (bgE.some((v, i) => Math.abs(v - bgG[i]) > 1)) out.push(`${at}: component background rgb(${bgG.join(",")}) under the icon, Figma rgb(${bgE.join(",")})`);
  const ue = unmix(e, ci.box, bgE, ci.ink), ug = unmix(g, ci.box, bgE, ci.ink);
  if (!ue.opaque || !ug.opaque) out.push(`${at}: the icon box is not opaque in ${!ue.opaque ? "Figma" : "the build"} (the guard needs the component fill under the icon)`);
  out.push(...aaOnlyMisses(ue.png, ug.png, a, key, ci.ink_baseline).map((m) => `${at}: ${m}`));
  return out;
}

/**
 * Component gate verdict. Masked rects (masks.json component entries, text boxes of ruling 2) are copied from the truth first. A name the
 * icon allowance matches runs the guard on EVERY case (ruling 1: a removed dot can stay under 0.5%) and passes only with a clean guard,
 * at or under the 0.5% cap or up to the allowance cap; any other name passes at the 0.5% cap, with every recorded icon box inside it
 * (ruling 2b) taken out of the diff and passing the icon guard instead.
 */
export function componentVerdict(name: string, expected: Buffer, actual: Buffer, allowances: AaAllowance[], masks: Rect[] = [], theme = "", icons: ComponentIcon[] = []): Verdict {
  const a = allowanceFor(name, allowances);
  const d = diffImages(expected, actual, a ? masks : [...masks, ...icons.map((c) => c.box)], []);
  if (d.sizeError) return { ...d, pass: false, allowance: null, guard: [] };
  if (!a) {
    // F1 resume 3 (BUG 5): the icon guard reads the build render without the masks. The ruling-2 edge strips cover the trace-chain chevrons
    // (their x follows the label widths), and a masked box would compare Figma with Figma there.
    const guard = icons.flatMap((c) => iconBoxMisses(expected, actual, c, allowances));
    return { ...d, pass: d.pct <= PASS.framePct && guard.length === 0, allowance: icons.length ? (allowanceFor(icons[0].icon, allowances)?.id ?? null) : null, guard };
  }
  const guard = [...(d.pct > a.cap_pct ? [`diff ${d.pct.toFixed(2)}% is over the ${a.cap_pct}% allowance cap`] : []), ...aaOnlyMisses(expected, masks.length ? applyMasks(expected, actual, masks) : actual, a, `${name}/${theme}`)];
  return { ...d, pass: guard.length === 0, allowance: a.id, guard };
}

/** Ruling 2 (team lead 2026-11-06): measured run tolerance around the recorded delta (`estimate`), and the most a record may set. */
export const TEXT_TOL_PX = 0.25;
export const TEXT_TOL_MAX = 0.5;

/** A Figma text fill segment: characters drawn in one colour (rgba255 with alpha = paint alpha x paint opacity x node opacities), its token. */
export type TextFill = { text: string; rgba: Rgba; token: string | null };
/** A computed colour segment of the build: the text of one text node and the colour it paints (-webkit-text-fill-color, alpha times every
 *  opacity from the text's element up to the specimen or frame root). */
export type ColourSeg = { text: string; rgba: Rgba; fx?: string[] };
/** A text run of the build: its text, line index, box (relative to the specimen or frame), computed font size and weight, colours. */
export type TextRun = { text: string; line: number; box: Rect; size: number; weight: number; colours?: ColourSeg[] };
/** A recorded run: the Figma box (method box: REST text box; method ink: the line's ink span on the Figma PNG), the build width
 *  measured with the wght-only Inter (decision D1) and their delta, the Figma size and weight. Always labelled estimate. */
export type TextWidthRun = { text: string; line: number; figma: Rect; build_w: number; delta_w: number; size: number; weight: number; method: "box" | "ink"; label: "estimate"; fill: TextFill[]; fill_src: string };
/** A text-width record for one component ("component:<name>") or frame ("frame:<slug>") and theme: runs, edge strips (the columns whose
 *  position follows the text width, masked with the text boxes), frame geometry deltas per key, and the approval. */
export type TextWidthEntry = {
  id: string; kind: "text-width"; target: string; theme: "light" | "dark"; tol_px: number; label: "estimate";
  runs: TextWidthRun[]; strips: Array<{ rect: Rect; delta: number; why: string }>; geometry?: Array<{ key: string; dx: number; dw: number }>;
  measured: string; reason: string; approved_by: string; approved_date: string | null;
};

const isRect = (r: unknown): r is Rect => Array.isArray(r) && r.length === 4 && r.every((n) => typeof n === "number" && Number.isFinite(n));

/** Schema check of the text_widths list of allowances.json. */
export function validateTextWidths(file: unknown): string[] {
  const list = (file as { text_widths?: unknown }).text_widths;
  if (!Array.isArray(list)) return ["allowances.json: no text_widths array"];
  const errors: string[] = [];
  list.forEach((e: Record<string, unknown>, i) => {
    const at = `text_widths[${i}]${typeof e.id === "string" ? ` (${e.id})` : ""}`;
    if (typeof e.id !== "string" || !e.id) errors.push(`${at}: id missing`);
    if (e.kind !== "text-width") errors.push(`${at}: kind must be text-width`);
    if (typeof e.target !== "string" || !/^(component|frame):[a-z0-9-]+$/.test(e.target)) errors.push(`${at}: target must be component:<name> or frame:<slug>`);
    if (e.theme !== "light" && e.theme !== "dark") errors.push(`${at}: theme must be light or dark`);
    if (typeof e.tol_px !== "number" || !(e.tol_px >= 0 && e.tol_px <= TEXT_TOL_MAX)) errors.push(`${at}: tol_px must be 0 to ${TEXT_TOL_MAX}`);
    if (e.label !== "estimate") errors.push(`${at}: label must be estimate`);
    if (!Array.isArray(e.runs)) errors.push(`${at}: runs missing`);
    else (e.runs as Array<Record<string, unknown>>).forEach((r, j) => {
      if (typeof r.text !== "string" || !r.text || typeof r.line !== "number" || !isRect(r.figma) || typeof r.build_w !== "number" || typeof r.delta_w !== "number" || typeof r.size !== "number" || typeof r.weight !== "number" || (r.method !== "box" && r.method !== "ink")) errors.push(`${at}: runs[${j}] needs text, line, figma box, build_w, delta_w, size, weight, method`);
      if (r.label !== "estimate") errors.push(`${at}: runs[${j}] label must be estimate`);
      const fill = r.fill as Array<Record<string, unknown>> | undefined;
      if (!Array.isArray(fill) || !fill.length || !fill.every((f) => typeof f.text === "string" && f.text && Array.isArray(f.rgba) && f.rgba.length === 4 && (f.rgba as unknown[]).every((n) => typeof n === "number") && (f.token === null || typeof f.token === "string")))
        errors.push(`${at}: runs[${j}] needs the Figma fill: [{text, rgba, token}] per colour segment (BUG T)`);
      if (typeof r.fill_src !== "string" || !r.fill_src.trim()) errors.push(`${at}: runs[${j}] fill_src empty (where the Figma fill comes from)`);
    });
    if (!Array.isArray(e.strips) || !(e.strips as Array<Record<string, unknown>>).every((s) => isRect(s.rect) && typeof s.delta === "number" && typeof s.why === "string" && s.why)) errors.push(`${at}: strips must be {rect, delta, why}`);
    if (e.geometry !== undefined && !(Array.isArray(e.geometry) && (e.geometry as Array<Record<string, unknown>>).every((g) => typeof g.key === "string" && typeof g.dx === "number" && typeof g.dw === "number"))) errors.push(`${at}: geometry must be {key, dx, dw}`);
    for (const f of ["measured", "reason"]) if (typeof e[f] !== "string" || !(e[f] as string).trim()) errors.push(`${at}: ${f} empty`);
    if (typeof e.approved_by !== "string" || !e.approved_by.trim()) errors.push(`${at}: approved_by empty`);
    else if (e.approved_by === "PENDING") errors.push(`${at}: approved_by PENDING (needs the team lead's OK)`);
    if (!(typeof e.approved_date === "string" && DATE.test(e.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
  });
  return errors;
}

const runId = (t: string, line: number) => `${normaliseGlyphs(t).replace(/\s+/g, " ").trim()}#${line}`;
const byPosition = <T extends { box?: Rect; figma?: Rect }>(a: T, b: T) => { const ra = (a.box ?? a.figma)!, rb = (b.box ?? b.figma)!; return ra[1] - rb[1] || ra[0] - rb[0]; };

/** Pairs the build runs with the recorded runs by text and line, in reading order (identical labels of a sheet pair top-left first). */
function pairRuns(entry: TextWidthEntry, dom: TextRun[]): { pairs: Array<[TextWidthRun, TextRun]>; extra: TextRun[]; missing: TextWidthRun[] } {
  const want = new Map<string, TextWidthRun[]>();
  for (const r of [...entry.runs].sort(byPosition)) want.set(runId(r.text, r.line), [...(want.get(runId(r.text, r.line)) ?? []), r]);
  const pairs: Array<[TextWidthRun, TextRun]> = [];
  const extra: TextRun[] = [];
  for (const d of [...dom].sort(byPosition)) {
    const q = want.get(runId(d.text, d.line));
    const r = q?.shift();
    if (r) pairs.push([r, d]); else extra.push(d);
  }
  return { pairs, extra, missing: [...want.values()].flat() };
}

/** Text colour tolerance (BUG T): per channel one 8-bit step, alpha 0.01. Measured 2026-11-06 on every recorded run of the gate (89
 *  component and 14 spec-frame runs, 3688 characters): the painted colours equal the Figma fills exactly (0 per channel, alpha 0). The
 *  step covers the float to 8-bit rounding of a Figma paint and still tells apart every pair of distinct colour tokens (closest pair:
 *  bg/inset and stamp/bg dark, 2 apart in one channel). */
export const TEXT_COLOUR_TOL = { rgb: 1, alpha: 0.01 } as const;

const colourChars = (segs: Array<{ text: string; rgba: Rgba }>) =>
  segs.flatMap((s) => [...normaliseGlyphs(s.text).toLowerCase()].filter((ch) => !/\s/.test(ch)).map((ch) => ({ ch, rgba: s.rgba })));
const fmt = (c: Rgba) => `rgba(${c.map((v, i) => (i === 3 ? Number(v.toFixed(3)) : v)).join(",")})`;

/** Painted colour segments of a run: the fill colour with its alpha multiplied by the opacity product (BUG T). */
export function segColours(segs: Array<{ text: string; fill: string; opacity: number; fx?: string[] }>): ColourSeg[] {
  return segs.map((s) => {
    const c = parseColours(s.fill)[0] ?? [0, 0, 0, 0];
    return { text: s.text, rgba: [c[0], c[1], c[2], Math.round(c[3] * s.opacity * 1e4) / 1e4] as Rgba, ...(s.fx ? { fx: s.fx } : {}) };
  });
}

/** BUG T: every character of a run paints the colour Figma fills it with (pairing by character, white space and case ignored). */
export function textColourMisses(at: string, fill: TextFill[], build: ColourSeg[] | undefined): string[] {
  if (!build?.length) return [`${at}: no computed colour captured for the run`];
  // Checker run 10 (BUG 2a, 7b): the text masks also hid a ::first-letter or ::first-line colour and text paint other than colour. No gated
  // Figma text has a decoration, a text effect or a per-line style (REST page_11-2, page_45-2716 instances and Spec frames 62:2876 and
  // 74:8257 read 2026-11-06), so any such effect in the build fails.
  const fx = [...new Set(build.flatMap((b) => b.fx ?? []))];
  if (fx.length) return [`${at}: text effect ${fx.join("; ")} (Figma draws this text with none)`];
  const want = colourChars(fill), got = colourChars(build);
  if (want.length !== got.length) return [`${at}: colour pairing failed, ${got.length} characters built, ${want.length} in the Figma fill`];
  const bad = want.flatMap((w, i) => {
    const g = got[i].rgba;
    const off = [0, 1, 2].some((c) => Math.abs(g[c] - w.rgba[c]) > TEXT_COLOUR_TOL.rgb) || Math.abs(g[3] - w.rgba[3]) > TEXT_COLOUR_TOL.alpha;
    return off ? [{ i, w, g }] : [];
  });
  if (!bad.length) return [];
  const f = bad[0];
  const token = fill.find((s) => s.rgba === f.w.rgba)?.token;
  return [`${at}: colour ${fmt(f.g)} at "${f.w.ch}" (${bad.length} of ${want.length} characters), Figma ${fmt(f.w.rgba)}${token ? ` (${token})` : ""}`];
}

/** Ruling 2 check: every build run is recorded and every recorded run is built; size and weight equal Figma's; the width lies between
 *  the Figma width and Figma + recorded delta, widened by tol_px; every character paints its Figma fill colour (BUG T). */
export function textRunMisses(entry: TextWidthEntry, dom: TextRun[]): string[] {
  const out: string[] = [];
  const { pairs, extra, missing } = pairRuns(entry, dom);
  for (const d of extra) out.push(`text "${d.text.slice(0, 40)}" line ${d.line}: not recorded in ${entry.id}`);
  for (const r of missing) out.push(`text "${r.text.slice(0, 40)}" line ${r.line}: recorded in ${entry.id} but missing from the build`);
  for (const [r, d] of pairs) {
    const at = `text "${r.text.slice(0, 40)}" line ${r.line}`;
    if (d.size !== r.size) out.push(`${at}: size ${d.size} != Figma ${r.size}`);
    if (d.weight !== r.weight) out.push(`${at}: weight ${d.weight} != Figma ${r.weight}`);
    const fw = r.figma[2];
    const w = d.box[2];
    if (!(w >= fw + Math.min(0, r.delta_w) - entry.tol_px && w <= fw + Math.max(0, r.delta_w) + entry.tol_px))
      out.push(`${at}: width ${w.toFixed(2)} outside Figma ${fw} with the recorded delta ${r.delta_w} (+-${entry.tol_px})`);
    out.push(...textColourMisses(at, r.fill ?? [], d.colours));
  }
  return out;
}

/** Ruling 2 masks: per run the union of the Figma and build boxes on whole pixels with a 1 px side margin, then the recorded strips. */
export function textMaskRects(entry: TextWidthEntry, dom: TextRun[]): Rect[] {
  const { pairs } = pairRuns(entry, dom);
  const rects: Rect[] = pairs.map(([r, d]) => {
    const x0 = Math.floor(Math.min(r.figma[0], d.box[0])) - 1, x1 = Math.ceil(Math.max(r.figma[0] + r.figma[2], d.box[0] + d.box[2])) + 1;
    const y0 = Math.floor(Math.min(r.figma[1], d.box[1])), y1 = Math.ceil(Math.max(r.figma[1] + r.figma[3], d.box[1] + d.box[3]));
    return [x0, y0, x1 - x0, y1 - y0];
  });
  return [...rects, ...entry.strips.map((s) => s.rect)];
}

/** Ink extent [left, right] of a band of an opaque or transparent image: per column the strongest difference from the band's most common
 *  colour, the end columns read as partial coverage (left = x + 1 - c, right = x + c). Null when the band holds no ink. */
export function inkSpan(png: Buffer, rect: Rect): [number, number] | null {
  const p = PNG.sync.read(png);
  const [rx, ry, rw, rh] = rect;
  const x0 = Math.max(0, Math.floor(rx)), x1 = Math.min(p.width, Math.ceil(rx + rw)), y0 = Math.max(0, Math.floor(ry)), y1 = Math.min(p.height, Math.ceil(ry + rh));
  const px = (x: number, y: number) => { const i = (y * p.width + x) * 4; const a = p.data[i + 3] / 255; return [p.data[i] * a, p.data[i + 1] * a, p.data[i + 2] * a, p.data[i + 3]]; };
  const count = new Map<string, number>();
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const k = px(x, y).map(Math.round).join(","); count.set(k, (count.get(k) ?? 0) + 1); }
  const bg = [...count.entries()].sort((a, b) => b[1] - a[1])[0]?.[0].split(",").map(Number);
  if (!bg) return null;
  const col: number[] = [];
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

/** A computed non-text paint of a component specimen (BUG 7d): the element, the property, its computed value and the opacity product
 *  from the element up to the specimen. */
export type BuildPaint = { el: string; prop: string; value: string; opacity: number };
/** The paint colours Figma uses inside one component case (visible SOLID fills and strokes of every node, drop and inner shadow colours,
 *  text fills excluded: BUG T gates those per run), each resolved through tokens.json in the theme, alpha times every opacity. */
export type ComponentPaints = { target: string; theme: "light" | "dark"; src: string; paints: Array<{ rgba: Rgba; token: string | null; nodes: string[] }> };

/** Paint tolerance (BUG 7d): one 8-bit step per channel as for text (TEXT_COLOUR_TOL); alpha 0.02, because an element opacity and the
 *  paint alpha round separately. Measured 2026-11-06 on all 130 component cases: 364 build paints, every one within 0/0 of a Figma paint. */
export const PAINT_TOL = { rgb: 1, alpha: 0.02 } as const;

/** Schema check of the component_paints list of allowances.json. */
export function validateComponentPaints(file: unknown): string[] {
  const list = (file as { component_paints?: unknown }).component_paints;
  if (!Array.isArray(list)) return ["allowances.json: no component_paints array"];
  const errors: string[] = [];
  list.forEach((e: Record<string, unknown>, i) => {
    const at = `component_paints[${i}]${typeof e.target === "string" ? ` (${e.target} ${String(e.theme)})` : ""}`;
    if (typeof e.target !== "string" || !/^(component|frame):[a-z0-9-]+$/.test(e.target)) errors.push(`${at}: target must be component:<name> or frame:<slug>`);
    if (e.theme !== "light" && e.theme !== "dark") errors.push(`${at}: theme must be light or dark`);
    if (typeof e.src !== "string" || !e.src.trim()) errors.push(`${at}: src empty (where the Figma paints come from)`);
    if (!Array.isArray(e.paints) || !(e.paints as Array<Record<string, unknown>>).every((p) => Array.isArray(p.rgba) && p.rgba.length === 4 && (p.rgba as unknown[]).every((n) => typeof n === "number") && (p.token === null || typeof p.token === "string") && Array.isArray(p.nodes)))
      errors.push(`${at}: paints must be [{rgba, token, nodes}]`);
  });
  return errors;
}

/** BUG 7d: every non-transparent paint the build draws in a component is one of the colours Figma paints in it (rgb within one step, alpha
 *  times the element opacity within 0.02). A token swapped for one the component does not use fails even when the pixel diff is small. */
export function paintMisses(entry: ComponentPaints, build: BuildPaint[]): string[] {
  const out: string[] = [];
  for (const b of build) for (const c of parseColours(b.value)) {
    const g: Rgba = [c[0], c[1], c[2], Math.round(c[3] * b.opacity * 1e4) / 1e4];
    if (g[3] === 0) continue;
    if (entry.paints.some((f) => [0, 1, 2].every((k) => Math.abs(g[k] - f.rgba[k]) <= PAINT_TOL.rgb) && Math.abs(g[3] - f.rgba[3]) <= PAINT_TOL.alpha)) continue;
    out.push(`${b.el} ${b.prop} ${fmt(g)} is not a Figma paint of ${entry.target} ${entry.theme} (${entry.paints.map((f) => f.token ?? fmt(f.rgba)).join(", ")})`);
  }
  return [...new Set(out)];
}
