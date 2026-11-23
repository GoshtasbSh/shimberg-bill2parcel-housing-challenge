// Check helpers for the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0): masks.json schema and gate rules, pixelmatch frame and region diff,
// meta region parsing, geometry coverage and token colour matching. Pure functions over buffers and plain objects, so vitest covers them.
// Session F1 made it (WP3); gate.spec.ts runs them on each rendered frame. The F1 resume run added the D1 opsz rule, geometry on every
// keyed element (B5), both-axis exemptions, mask keys checked against keys/ and the D5 glyph normalising of type strings. F1 resume 3 added
// the component verdict with the icon-only anti-aliasing allowance of allowances.json (team lead, 2026-11-06) and its guard. F1 resume
// run 9 (BUG T) added the per-run text colour against the recorded Figma fill, and the icon guard on icon boxes inside components (2b).
// Session FU1 tightened three rules: per-frame mask cap ceilings, geometry.h for TEXT keys of non-PENDING masks only, and the
// geometry-only exempt value.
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
export type FigmaNode = { key: string; type: string; visible: boolean; box: number[]; hasVisibleFill: boolean; hasVisibleStroke: boolean; isIconRoot: boolean; textLines?: number | null;
  /** V28b W4-5: a TEXT node's characters from strings/ (an empty TEXT is checked for its box only). */
  characters?: string };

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
export function maskGateErrors(entries: MaskEntry[], w: number, h: number, rectsOf: (e: MaskEntry) => Rect[] = (e) => (e.rect ? [e.rect] : []), cap: number = MASK_CAP_PCT): string[] {
  const errors: string[] = [];
  for (const e of entries) {
    const id = e.id ?? `${e.frame}/${e.theme}/${e.kind}`;
    if (!e.reason?.trim()) errors.push(`mask ${id}: reason missing`);
    if (!e.approved_by?.trim()) errors.push(`mask ${id}: approved_by missing`);
    else if (e.approved_by === "PENDING") errors.push(`mask ${id}: approved_by PENDING (needs the team lead's OK)`);
    if (!e.approved_date || !DATE.test(e.approved_date)) errors.push(`mask ${id}: approved_date missing`);
  }
  const pct = maskArea(entries.flatMap(rectsOf), w, h);
  if (pct > cap && !entries.every((e) => e.large_area)) errors.push(`masks cover ${pct.toFixed(2)}% of the frame, over the ${cap}% cap`);
  return errors;
}

/** F3 run 10, harness fix H4 (lead rulings STATUS "F3 masks" and "F3 masks round 2", 2026-11-09): a mask cap override for one frame and
 *  theme (allowances.json mask_caps), applied only to that frame and theme and only up to its own cap_pct; a PENDING or undated row is
 *  never applied (the 5% cap stays) and fails the schema. */
export type MaskCap = { frame: string; theme: "light" | "dark"; cap_pct: number; reason: string; approved_by: string; approved_date: string | null };
export const MASK_CAP_OVERRIDE_MAX = 10;
/** Session FU1 (F3 follow-up 2): the approved ceiling of each frame that may carry a mask_caps override (STATUS "F3 masks", team lead
 *  2026-11-09: d2 and d2-loading 5.2%, d2b 7.1%; both themes). An override for any other frame, or above its ceiling, is an error and is
 *  never applied; MASK_CAP_OVERRIDE_MAX stays only as the outer bound. F6 step 3 (project lead 2026-11-22): w6 12.5% (two strip masks
 *  2.86% + the county tier fills, about 9.6%: the design pack has no tier colours). */
export const MASK_CAP_CEILINGS: Readonly<Record<string, number>> = Object.freeze({ d2: 5.2, "d2-loading": 5.2, d2b: 7.1, w6: 12.5, "w6-rerunning": 12.5 });
const capCeiling = (frame: unknown): number | undefined => (typeof frame === "string" && Object.hasOwn(MASK_CAP_CEILINGS, frame) ? MASK_CAP_CEILINGS[frame] : undefined);
/** F6 step 3 (project lead 2026-11-22): a row's outer bound is max(MASK_CAP_OVERRIDE_MAX, its frame's own ceiling), so only a frame with an
 *  approved ceiling above 10 (w6) may pass 10; the global bound itself never moves. */
const capBound = (frame: unknown): number => Math.max(MASK_CAP_OVERRIDE_MAX, capCeiling(frame) ?? 0);
export function validateMaskCaps(file: unknown): string[] {
  const list = (file as { mask_caps?: unknown }).mask_caps;
  if (list === undefined) return [];
  if (!Array.isArray(list)) return ["allowances.json: mask_caps must be an array"];
  const errors: string[] = [];
  const seen = new Set<string>();
  list.forEach((c: Record<string, unknown>, i) => {
    const at = `mask_caps[${i}]${typeof c.frame === "string" ? ` (${c.frame} ${String(c.theme)})` : ""}`;
    if (typeof c.frame !== "string" || !/^[a-z0-9-]+$/.test(c.frame)) errors.push(`${at}: frame must be a frame slug`);
    if (c.theme !== "light" && c.theme !== "dark") errors.push(`${at}: theme must be light or dark`);
    if (typeof c.cap_pct !== "number" || !(c.cap_pct > 0 && c.cap_pct <= capBound(c.frame))) errors.push(`${at}: cap_pct must be over 0 and at most ${capBound(c.frame)}`);
    const ceiling = capCeiling(c.frame);
    if (ceiling === undefined) errors.push(`${at}: no approved cap ceiling for frame ${String(c.frame)} (only ${Object.keys(MASK_CAP_CEILINGS).join(", ")})`);
    else if (typeof c.cap_pct === "number" && c.cap_pct > ceiling) errors.push(`${at}: cap_pct ${c.cap_pct} is over the approved ceiling ${ceiling} for ${String(c.frame)}`);
    if (typeof c.reason !== "string" || !c.reason.trim()) errors.push(`${at}: reason empty`);
    if (typeof c.approved_by !== "string" || !c.approved_by.trim()) errors.push(`${at}: approved_by empty`);
    else if (c.approved_by === "PENDING") errors.push(`${at}: approved_by PENDING (needs the lead's OK)`);
    if (!(typeof c.approved_date === "string" && DATE.test(c.approved_date))) errors.push(`${at}: approved_date must be YYYY-MM-DD`);
    const k = `${String(c.frame)}/${String(c.theme)}`;
    if (seen.has(k)) errors.push(`${at}: ${k} listed twice`);
    seen.add(k);
  });
  return errors;
}
/** The mask cap of one frame and theme: its approved mask_caps row's cap_pct, else MASK_CAP_PCT. */
export function maskCapFor(caps: MaskCap[] | undefined, frame: string, theme: string): number {
  const c = (caps ?? []).find((x) => x.frame === frame && x.theme === theme);
  const ceiling = capCeiling(frame);
  if (!c || ceiling === undefined || c.approved_by === "PENDING" || !c.approved_by?.trim() || !(typeof c.approved_date === "string" && DATE.test(c.approved_date)) || !(c.cap_pct > 0 && c.cap_pct <= capBound(frame) && c.cap_pct <= ceiling)) return MASK_CAP_PCT;
  return c.cap_pct;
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

/** Box indices a mask exemption skips: geometry.x -> 0, geometry.y -> 1, geometry.h -> 3 (F3 run 10, H3: the BN-3 paragraphs), and
 *  "geometry" -> all four (session FU1, F2 LOW follow-up 2: a keyed county mask exempt from geometry only, so colour checks 5/5b still
 *  run). Session FU1 (F3 follow-up 3): geometry.h is skipped only for a TEXT node (`text`), and maskExemptions takes it only from a
 *  non-PENDING mask, so a height change of any other element still fails. */
export function skipAxes(exempt: Set<string> | undefined, text = false): Set<number> {
  const s = new Set<number>();
  if (exempt?.has("geometry")) for (const i of [0, 1, 2, 3]) s.add(i);
  if (exempt?.has("geometry.x")) s.add(0);
  if (exempt?.has("geometry.y")) s.add(1);
  if (text && exempt?.has("geometry.h")) s.add(3);
  return s;
}
/** The exemptions of each key from the frame's masks (the first word of each exempt value; no exempt field means "all"). Session FU1
 *  (F3 follow-up 3): geometry.h is taken only from a non-PENDING mask. */
export function maskExemptions(masks: MaskEntry[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const m of masks) for (const k of [...(m.keys ?? []), ...(m.key ? [m.key] : [])]) {
    const s = out.get(k) ?? new Set<string>();
    for (const e of m.exempt ?? ["all"]) {
      const v = e.split(" ")[0];
      if (v === "geometry.h" && (m.approved_by === "PENDING" || !m.approved_by?.trim())) continue;
      s.add(v);
    }
    out.set(k, s);
  }
  return out;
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
    const skip = skipAxes(exempt.get(key), n.type === "TEXT");
    if (td) {
      const band = (want: number, d: number, v: number) => v >= want + Math.min(0, d) - TEXT_TOL_PX && v <= want + Math.max(0, d) + TEXT_TOL_PX;
      if (!band(n.box[0], td.dx, got[0]) || !band(n.box[2], td.dw, got[2])) r.misses.push(`${key}: x,width ${got[0].toFixed(2)},${got[2].toFixed(2)} outside the recorded text delta ${td.dx},${td.dw} of Figma ${n.box[0]},${n.box[2]}`);
      skip.add(0); skip.add(2);
    }
    if (!withinBox(n.box, got, PASS.geometryPx, skip)) r.misses.push(`${key}: want ${n.box.map((v) => v.toFixed(1)).join(",")} got ${got.map((v) => v.toFixed(1)).join(",")}`);
    if (n.type === "TEXT" && n.textLines && n.characters !== "" && el.lines !== n.textLines) r.misses.push(`${key}: ${el.lines} lines, Figma ${n.textLines}`);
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
/** F1 run 11 position bounds (run 13 corrected). dx: only the summed width deltas of the entry (the spec-frame labels follow the earlier
 *  labels' deltas, -1.62 and -1.36). There is no layout-snap allowance: run 11 had added 0.5 px for the seal text, which sat 0.5 px
 *  left of Figma because its padding (13.5 19 13.5 15) missed the Figma insets (L14 + 1.5 inside stroke = 15.5); run 13 set the padding to
 *  Figma's and the six seal runs to dx 0. dy: the centre offset, measured -0.52 to 0.00 on all 117 runs (a 17 px content area in a
 *  20 px line box is placed on whole pixels, 0.5 px high). */
export const TEXT_DX_SNAP = 0;
export const TEXT_DY_MAX = 0.75;
/** F1 run 11: the text mask's side margin. Measured 2026-11-06: with 0 every case of the gate stays green (178 passed, both spec frames
 *  green), so no anti-aliasing margin is added; the mask is the Figma box and the recorded shift only. */
export const TEXT_MASK_AA_PX = 0;
/** Ruling 2 narrowed: an edge strip is the measured pixels the text delta moves, per row (run 11: pixelmatch threshold 0.1 with anti-aliased
 *  pixels included, Figma against build, inside the old strip, outside the text and component masks). A rect is at most ceil(|delta|) +
 *  STRIP_EXTRA_PX columns wide (one partly covered column at each end of the shift; measured: every straight-edge rect fits), except a
 *  corner-arc row: at most 2 rows high and ceil(|delta|) + STRIP_ARC_PX wide (where the arc runs nearly level, one row of it spans many
 *  columns; measured at most +10 over the 1,069 strips, radii up to 12). */
export const STRIP_EXTRA_PX = 2;
export const STRIP_ARC_PX = 12;
export function stripWidthError([, , w, h]: Rect, delta: number): string | null {
  const base = Math.ceil(Math.abs(delta));
  if (w <= base + STRIP_EXTRA_PX) return null;
  if (h <= 2 && w <= base + STRIP_ARC_PX) return null;
  return h <= 2 ? `is ${w} px wide, more than ceil(|${delta}|) + ${STRIP_ARC_PX} for a corner-arc row` : `is ${w} px wide and ${h} rows high, more than ceil(|${delta}|) + ${STRIP_EXTRA_PX} (only an arc row of at most 2 rows may be wider)`;
}

/** A Figma text fill segment: characters drawn in one colour (rgba255 with alpha = paint alpha x paint opacity x node opacities), its token. */
export type TextFill = { text: string; rgba: Rgba; token: string | null; decoration?: "UNDERLINE" | "STRIKETHROUGH" | "NONE" };
/** A computed colour segment of the build: the text of one text node and the colour it paints (-webkit-text-fill-color, alpha times every
 *  opacity from the text's element up to the specimen or frame root). */
export type ColourSeg = { text: string; rgba: Rgba; fx?: string[] };
/** A text run of the build: its text, line index, box (relative to the specimen or frame), computed font size and weight, colours. */
export type TextRun = { text: string; line: number; box: Rect; size: number; weight: number; colours?: ColourSeg[] };
/** A recorded run: the Figma box (method box: REST text box; method ink: the line's ink span on the Figma PNG), the build width
 *  measured with the wght-only Inter (decision D1) and their delta, the Figma size and weight. Always labelled estimate. */
export type TextWidthRun = { text: string; line: number; figma: Rect; build_w: number; delta_w: number; size: number; weight: number; method: "box" | "ink"; label: "estimate"; fill: TextFill[]; fill_src: string;
  /** F1 run 11 (gate tightening): the measured build offset of the run's left edge from the Figma box (the earlier runs' width deltas on
   *  its line or row, a centred label's half delta, a half-pixel layout snap) and of its centre y from the Figma box centre (the 17 px
   *  content area of a 20 px line box sits 0.5 px high). The gate holds the run within tol_px of both. */
  dx: number; dy: number;
  /** F3 run 10 (H3): the id of the mask that exempts this run's key with geometry.y (BN-3): its y is free inside the build band (dy is
   *  the measured offset, not bounded by TEXT_DY_MAX) and its build rows join the text mask; only a run of such a key may carry it. */
  y_exempt?: string };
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
      // F1 run 11: the recorded position offsets, bounded by what the width deltas and the layout snap can explain.
      const runs = e.runs as Array<Record<string, unknown>>;
      const dxMax = runs.reduce((t, q) => t + (typeof q.delta_w === "number" ? Math.abs(q.delta_w) : 0), 0) + TEXT_DX_SNAP;
      if (typeof r.dx !== "number" || typeof r.dy !== "number") errors.push(`${at}: runs[${j}] needs dx and dy (measured position offsets, run 11)`);
      else {
        if (Math.abs(r.dx) > dxMax + 1e-9) errors.push(`${at}: runs[${j}] dx ${r.dx} is more than the entry's summed width deltas + ${TEXT_DX_SNAP} (${dxMax.toFixed(2)})`);
        if (r.y_exempt !== undefined && (typeof r.y_exempt !== "string" || !r.y_exempt.trim())) errors.push(`${at}: runs[${j}] y_exempt must name the exempting mask id`);
        else if (r.y_exempt === undefined && Math.abs(r.dy) > TEXT_DY_MAX) errors.push(`${at}: runs[${j}] dy ${r.dy} is more than ${TEXT_DY_MAX}`);
      }
      const fill = r.fill as Array<Record<string, unknown>> | undefined;
      if (!Array.isArray(fill) || !fill.length || !fill.every((f) => typeof f.text === "string" && f.text && Array.isArray(f.rgba) && f.rgba.length === 4 && (f.rgba as unknown[]).every((n) => typeof n === "number") && (f.token === null || typeof f.token === "string")))
        errors.push(`${at}: runs[${j}] needs the Figma fill: [{text, rgba, token}] per colour segment (BUG T)`);
      if (typeof r.fill_src !== "string" || !r.fill_src.trim()) errors.push(`${at}: runs[${j}] fill_src empty (where the Figma fill comes from)`);
      if (Array.isArray(fill)) for (const f of fill) { const de = textDecorationError(f); if (de) errors.push(`${at}: runs[${j}] ${de}`); }
    });
    if (!Array.isArray(e.strips) || !(e.strips as Array<Record<string, unknown>>).every((s) => isRect(s.rect) && typeof s.delta === "number" && typeof s.why === "string" && s.why)) errors.push(`${at}: strips must be {rect, delta, why}`);
    // Ruling 2 narrowed (F1 gate tightening): a strip covers only the columns the text delta moves, never a radius-wide box.
    else for (const [k, st] of (e.strips as Array<{ rect: Rect; delta: number }>).entries())
      if (stripWidthError(st.rect, st.delta)) errors.push(`${at}: strip ${k} [${st.rect.join(",")}] ${stripWidthError(st.rect, st.delta)}`);
    const bx = e.box as Record<string, unknown> | undefined;
    if (bx !== undefined && !(typeof bx.w === "number" && typeof bx.h === "number" && typeof bx.auto === "boolean" && typeof bx.src === "string" && bx.src && bx.label === "estimate")) errors.push(`${at}: box must be {w, h, auto, src, label estimate}`);
    if (bx !== undefined && Array.isArray(e.runs) && e.runs.length !== 1) errors.push(`${at}: box is for a component with one text run`);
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
export function pairRuns(entry: TextWidthEntry, dom: TextRun[]): { pairs: Array<[TextWidthRun, TextRun]>; extra: TextRun[]; missing: TextWidthRun[] } {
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
/** F5r ruling A: Figma textDecoration and the CSS text-decoration-line it paints as. */
const FIGMA_DECORATION: Record<string, string[]> = { NONE: [], UNDERLINE: ["underline"], STRIKETHROUGH: ["line-through"] };
const decoChars = (segs: Array<{ text: string; lines: string[] }>) =>
  segs.flatMap((s) => { const lines = [...new Set(s.lines)].sort().join(" "); return [...normaliseGlyphs(s.text).toLowerCase()].filter((ch) => !/\s/.test(ch)).map((ch) => ({ ch, lines })); });
/** Schema check of one recorded fill segment's optional decoration (F5r ruling A). */
export function textDecorationError(f: { decoration?: unknown }): string | null {
  return f.decoration === undefined || (typeof f.decoration === "string" && f.decoration in FIGMA_DECORATION) ? null : `fill decoration ${String(f.decoration)} must be UNDERLINE, STRIKETHROUGH or NONE`;
}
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
  // Figma text has a text effect or a per-line style (REST page_11-2, page_45-2716 instances and Spec frames 62:2876 and 74:8257 read
  // 2026-11-06), so any such effect in the build fails. F5r (project lead ruling A, 2026-11-08): the W frames do draw textDecoration
  // (strings/ base style and range overrides: UNDERLINE on the w3 clause lines, STRIKETHROUGH on the w5 old values and the w3e diff lines),
  // recorded per fill segment as `decoration`; the computed text-decoration-line of each character must equal it (missing, extra or a
  // different decoration fails). Every other effect, including a pseudo-element decoration, still fails.
  const isDeco = (f: string) => f.startsWith("text-decoration-line ");
  const fx = [...new Set(build.flatMap((b) => (b.fx ?? []).filter((f) => !isDeco(f))))];
  if (fx.length) return [`${at}: text effect ${fx.join("; ")} (Figma draws this text with none)`];
  const want = colourChars(fill), got = colourChars(build);
  if (want.length !== got.length) return [`${at}: colour pairing failed, ${got.length} characters built, ${want.length} in the Figma fill`];
  const decoWant = decoChars(fill.map((s) => ({ text: s.text, lines: FIGMA_DECORATION[s.decoration ?? "NONE"] ?? [] })));
  const decoGot = decoChars(build.map((b) => ({ text: b.text, lines: (b.fx ?? []).filter(isDeco).flatMap((f) => f.slice(21).split(/\s+/)).filter((l) => l && l !== "none") })));
  const decoBad = decoWant.flatMap((w, i) => (w.lines !== decoGot[i].lines ? [{ i, w: w.lines, g: decoGot[i].lines, ch: w.ch }] : []));
  if (decoBad.length) {
    const d = decoBad[0];
    return [`${at}: decoration ${d.g || "none"} at "${d.ch}" (${decoBad.length} of ${decoWant.length} characters), Figma ${d.w || "none"}`];
  }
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
export function textRunMisses(entry: TextWidthEntry, dom: TextRun[], yFree: Set<string> = new Set()): string[] {
  const free = new Set([...yFree].map((t) => runId(t, 0)));
  const out: string[] = [];
  const { pairs, extra, missing } = pairRuns(entry, dom);
  for (const d of extra) out.push(`text "${d.text.slice(0, 40)}" line ${d.line}: not recorded in ${entry.id}`);
  for (const r of missing) out.push(`text "${r.text.slice(0, 40)}" line ${r.line}: recorded in ${entry.id} but missing from the build`);
  for (const [r, d] of pairs) {
    const at = `text "${r.text.slice(0, 40)}" line ${r.line}`;
    // V28b W4-5: Figma sizes are float32; F6: Chromium serialises a computed size to about six significant digits (10.5085 for
    // 10.508474349975586). Equal at float32 precision or within 0.001 px passes; any real difference (0.005 px and up) still fails.
    if (Math.fround(d.size) !== Math.fround(r.size) && Math.abs(d.size - r.size) > 0.001) out.push(`${at}: size ${d.size} != Figma ${r.size}`);
    if (d.weight !== r.weight) out.push(`${at}: weight ${d.weight} != Figma ${r.weight}`);
    const fw = r.figma[2];
    const w = d.box[2];
    if (!(w >= fw + Math.min(0, r.delta_w) - entry.tol_px && w <= fw + Math.max(0, r.delta_w) + entry.tol_px))
      out.push(`${at}: width ${w.toFixed(2)} outside Figma ${fw} with the recorded delta ${r.delta_w} (+-${entry.tol_px})`);
    // F1 run 11 (gate tightening): the run's position, so a moved label fails even though its box is masked from the pixel diff.
    const x = d.box[0], wantX = r.figma[0] + (r.dx ?? 0);
    if (Math.abs(x - wantX) > entry.tol_px) out.push(`${at}: x ${x.toFixed(2)} != Figma ${r.figma[0]} + recorded dx ${r.dx ?? 0} (+-${entry.tol_px})`);
    // F3 run 10 (H3): a run whose key a geometry.y mask exempts (BN-3) and that names the mask is free in y; any other run keeps the check.
    if (r.y_exempt && !free.has(runId(r.text, r.line))) out.push(`${at}: y_exempt ${r.y_exempt} but no geometry.y mask key holds this run`);
    const cy = d.box[1] + d.box[3] / 2, wantY = r.figma[1] + r.figma[3] / 2 + (r.dy ?? 0);
    if (!(r.y_exempt && free.has(runId(r.text, r.line))) && Math.abs(cy - wantY) > entry.tol_px) out.push(`${at}: centre y ${cy.toFixed(2)} != Figma ${(r.figma[1] + r.figma[3] / 2).toFixed(2)} + recorded dy ${r.dy ?? 0} (+-${entry.tol_px})`);
    out.push(...textColourMisses(at, r.fill ?? [], d.colours));
  }
  return out;
}

/** Ruling 2 masks, narrowed by the F1 gate tightening: per recorded run the Figma box joined with the box the record expects the build
 *  at (x + dx, width + delta_w), never the build's own box, so a moved or resized run shows in the pixel diff; whole pixels, a
 *  TEXT_MASK_AA_PX side margin (0, measured), Figma line-box rows. Then the recorded strips. `dom` is read only for the build rows of a
 *  y-exempt run (F3 run 10, H3: BN-3, `yFree` holds the texts of the keys a geometry.y mask exempts). */
export function textMaskRects(entry: TextWidthEntry, dom: TextRun[] = [], yFree: Set<string> = new Set()): Rect[] {
  const rects: Rect[] = entry.runs.map((r) => {
    const bx = r.figma[0] + (r.dx ?? 0);
    const x0 = Math.floor(Math.min(r.figma[0], bx)) - TEXT_MASK_AA_PX, x1 = Math.ceil(Math.max(r.figma[0] + r.figma[2], bx + r.figma[2] + r.delta_w)) + TEXT_MASK_AA_PX;
    const y0 = Math.floor(r.figma[1]), y1 = Math.ceil(r.figma[1] + r.figma[3]);
    return [x0, y0, x1 - x0, y1 - y0];
  });
  // F3 run 10 (H3): the build rows of a y-exempt run (BN-3) join the mask, its Figma rows stay masked too; x and width stay the record's.
  const free = new Set([...yFree].map((t) => runId(t, 0)));
  const band: Rect[] = free.size ? pairRuns(entry, dom).pairs.filter(([r]) => r.y_exempt && free.has(runId(r.text, r.line))).map(([r, d]) => {
    const bx = r.figma[0] + (r.dx ?? 0);
    const x0 = Math.floor(Math.min(r.figma[0], bx)), x1 = Math.ceil(Math.max(r.figma[0] + r.figma[2], bx + r.figma[2] + r.delta_w));
    const y0 = Math.floor(d.box[1]);
    return [x0, y0, x1 - x0, Math.ceil(d.box[1] + d.box[3]) - y0];
  }) : [];
  return [...rects, ...entry.strips.map((s) => s.rect), ...band];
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
export type ComponentPaints = { target: string; theme: "light" | "dark"; src: string; paints: Array<{ rgba: Rgba; token: string | null; nodes: string[] }>;
  /** F1 run 13 (bug 1): which Figma node each build element is held to. A component row names the element (`el`: tag and classes, matched
   *  as a prefix of the dot-separated build name, the longest row wins) and the nodes whose stroke it draws (`nodes`: ids that appear as
   *  "stroke <id>" in paints; empty = the element has no stroke and any border must be transparent), plus the Figma corner radius of the
   *  element (`radius`, REST cornerRadius of `radius_node`). A frame row names the Figma node (`node`) of a keyed element. */
  strokes?: Array<{ el?: string; node?: string; nodes?: string[]; radius?: number; radius_node?: string }> };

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
    // F1 run 13: the strokes rows (own-node border and stroke colours, corner radii).
    if (e.strokes !== undefined) {
      const known = new Set(Array.isArray(e.paints) ? (e.paints as Array<{ nodes?: string[] }>).flatMap((p) => (p.nodes ?? []).filter((n) => n.startsWith("stroke ")).map((n) => n.slice(7))) : []);
      if (!Array.isArray(e.strokes)) errors.push(`${at}: strokes must be an array`);
      else (e.strokes as Array<Record<string, unknown>>).forEach((s, j) => {
        if ((typeof s.el === "string" && s.el ? 1 : 0) + (typeof s.node === "string" && s.node ? 1 : 0) !== 1) errors.push(`${at}: strokes[${j}] needs exactly one of el or node`);
        if (s.nodes !== undefined) {
          if (!Array.isArray(s.nodes)) errors.push(`${at}: strokes[${j}] nodes must be an array`);
          else for (const n of s.nodes as unknown[]) if (typeof n !== "string" || !known.has(n)) errors.push(`${at}: strokes[${j}] node ${String(n)} is not a "stroke <id>" node of this entry's paints`);
        }
        if (s.radius !== undefined && !(typeof s.radius === "number" && s.radius >= 0 && typeof s.radius_node !== "number")) errors.push(`${at}: strokes[${j}] radius must be a number >= 0 (Figma cornerRadius of radius_node)`);
      });
    }
  });
  return errors;
}

const SIDES = ["top", "right", "bottom", "left"] as const;
const CORNERS = ["top-left", "top-right", "bottom-right", "bottom-left"] as const;
const near = (g: Rgba, f: Rgba) => [0, 1, 2].every((k) => Math.abs(g[k] - f[k]) <= PAINT_TOL.rgb) && Math.abs(g[3] - f[3]) <= PAINT_TOL.alpha;
/** The stroke colours Figma gives the nodes `ids`: the paints of the entry that list "stroke <id>" for one of them. */
function strokeColours(entry: ComponentPaints, ids: string[]): Array<{ rgba: Rgba; token: string | null }> {
  return entry.paints.filter((p) => p.nodes.some((n) => ids.some((id) => n === `stroke ${id}`)));
}
const label = (f: Array<{ rgba: Rgba; token: string | null }>) => (f.length ? f.map((x) => x.token ?? fmt(x.rgba)).join(" or ") : "no stroke");
/** The row of an element name: the longest `el` equal to the name or a dot-separated prefix of it ("button.btn.secondary" holds for
 *  "button.btn.secondary.m"). */
function rowFor(entry: ComponentPaints, name: string): NonNullable<ComponentPaints["strokes"]>[number] | undefined {
  return (entry.strokes ?? []).filter((r) => r.el !== undefined && (name === r.el || name.startsWith(`${r.el}.`))).sort((a, b) => b.el!.length - a.el!.length)[0];
}

/** F1 run 13, bug 1 (checker run 12): the edge strips mask the edge they move, and the set check of paintMisses accepts any Figma paint of
 *  the case on any side, so `.tierchip.t-3{border-right-color:var(--bg-surface)}` passed. Here each element is held to the stroke of ITS OWN
 *  Figma node (the strokes rows): every border side (all four present, uniform as Figma's uniform stroke) and every SVG stroke must equal
 *  the stroke colour of the row's nodes, a transparent side where Figma strokes fails, a visible border on an element with no row (or a
 *  row with no stroke) fails, and a row whose element draws no stroke at all fails. Alpha is folded with the element opacity. */
export function strokeMisses(entry: ComponentPaints, build: BuildPaint[]): string[] {
  const out: string[] = [];
  const seen = new Set<NonNullable<ComponentPaints["strokes"]>[number]>();
  const byEl = new Map<string, BuildPaint[]>();
  for (const b of build) if (/^border-(top|right|bottom|left)-color$/.test(b.prop) || b.prop === "stroke") byEl.set(b.el, [...(byEl.get(b.el) ?? []), b]);
  for (const [el, paints] of byEl) {
    const row = rowFor(entry, el);
    const want = row ? strokeColours(entry, row.nodes ?? []) : [];
    if (row && want.length) seen.add(row);
    for (const b of paints) for (const c of parseColours(b.value)) {
      const g: Rgba = [c[0], c[1], c[2], Math.round(c[3] * b.opacity * 1e4) / 1e4];
      if (g[3] === 0 && !want.length) continue;
      if (want.some((f) => near(g, f.rgba))) continue;
      out.push(`${el} ${b.prop} ${fmt(g)} is not the stroke of its Figma node (${row ? `${row.el}: ${label(want)}` : "no strokes row for this element"})`);
    }
    if (want.length && paints.some((b) => b.prop.startsWith("border-"))) {
      const n = SIDES.map((s) => paints.filter((b) => b.prop === `border-${s}-color`).length);
      if (n.some((v) => v !== n[0]) || n[0] === 0) out.push(`${el}: border sides drawn ${SIDES.map((s, i) => `${s} ${n[i]}`).join(", ")}, Figma strokes all 4 sides`);
    }
  }
  for (const row of entry.strokes ?? []) if (row.el !== undefined && (row.nodes ?? []).length && !seen.has(row)) out.push(`${row.el}: no stroke drawn, Figma node ${row.nodes!.join(", ")} has one (${label(strokeColours(entry, row.nodes!))})`);
  return [...new Set(out)];
}

/** A corner-radius reading of the build (capture.ts): css = the four computed border radii of an element (px; percentages resolved),
 *  svg = rx + half the stroke width of a solid-stroked <rect> (the radius of its outer edge), clip = the round radius of a clip-path. */
export type BuildRadius = { el: string; kind: "css" | "svg" | "clip"; r: number[]; w: number; h: number };
const RADIUS_TOL = 0.05;
/** F1 run 13, bug 1: the corner radius of every element with a strokes row is the Figma cornerRadius of its node on all four corners
 *  (both clamped to half the shorter side, as Figma and CSS clamp), wherever the corner lies; a clip-path radius must be a row radius. */
export function radiusMisses(entry: ComponentPaints, radii: BuildRadius[]): string[] {
  const out: string[] = [];
  const all = new Set((entry.strokes ?? []).flatMap((r) => (r.radius === undefined ? [] : [r.radius])));
  for (const b of radii) {
    const half = Math.min(b.w, b.h) / 2;
    if (b.kind === "clip") {
      const bad = b.r.findIndex((v) => ![...all].some((a) => Math.abs(Math.min(v, half) - Math.min(a, half)) <= RADIUS_TOL));
      if (bad >= 0) out.push(`${b.el} clip-path radius ${b.r[bad]} is no corner radius of this component (${[...all].join(", ")})`);
      continue;
    }
    const row = rowFor(entry, b.el);
    if (!row || row.radius === undefined) continue;
    const want = Math.min(row.radius, half);
    b.r.forEach((v, i) => { if (Math.abs(Math.min(v, half) - want) > RADIUS_TOL) out.push(`${b.el} ${CORNERS[i]} radius ${v} != Figma ${row.radius} (${row.el})`); });
  }
  return [...new Set(out)];
}

/** A keyed element of a frame render (collectDom): its colours (border sides, svg strokes), computed corner radii and box. */
export type FrameStrokeItem = { key: string; colours: Array<{ prop: string; value: string }>; radii?: number[]; box: Rect };
/** F1 run 13, bug 1 and 2 on the frame gate: a keyed element is held to the stroke of its own Figma node (`idOf`: keys/ id in the theme;
 *  the strokes rows of the frame entry name the nodes that carry a stroke and a radius). With a Figma stroke the four border sides
 *  equal it, or (a stamp draws its edge as an SVG rect) an SVG stroke does and no visible border exists; without one any border is
 *  transparent. SVG strokes must be the node's own or a descendant's (`below`: ids of the keys under it). Ring keys are left to their
 *  ring mask (check 5c). A row with a radius holds all four corners. */
export function frameStrokeMisses(entry: ComponentPaints, items: FrameStrokeItem[], idOf: (key: string) => string | undefined, below: (key: string) => string[], ring: Set<string>): string[] {
  const out: string[] = [];
  const rows = new Map((entry.strokes ?? []).filter((r) => r.node !== undefined).map((r) => [r.node!, r]));
  for (const it of items) {
    const id = idOf(it.key);
    if (!id || ring.has(it.key)) continue;
    const own = strokeColours(entry, [id]);
    const sides = it.colours.filter((c) => /^border-(top|right|bottom|left)-color$/.test(c.prop));
    const svg = it.colours.filter((c) => c.prop === "stroke").flatMap((c) => parseColours(c.value));
    const visible = sides.flatMap((c) => parseColours(c.value).map((v) => [c.prop, v] as const)).filter(([, v]) => v[3] > 0);
    const hasBorder = visible.length > 0;
    if (own.length) {
      const sideCount = SIDES.map((s) => sides.filter((c) => c.prop === `border-${s}-color`).length);
      if (hasBorder || sides.length) {
        for (const [prop, v] of sides.flatMap((c) => parseColours(c.value).map((x) => [c.prop, x] as const))) if (!own.some((f) => near(v, f.rgba))) out.push(`${it.key} ${prop} ${fmt(v)} is not the stroke of its Figma node ${id} (${label(own)})`);
        if (sideCount.some((n) => n !== sideCount[0])) out.push(`${it.key}: border sides drawn ${SIDES.map((s, i) => `${s} ${sideCount[i]}`).join(", ")}, Figma node ${id} strokes all 4 sides`);
      }
      if (!hasBorder && !svg.some((v) => own.some((f) => near(v, f.rgba)))) out.push(`${it.key}: no stroke drawn, Figma node ${id} has one (${label(own)})`);
    } else for (const [prop, v] of visible) out.push(`${it.key} ${prop} ${fmt(v)} is drawn but Figma node ${id} has no stroke`);
    const allowed = [...own, ...strokeColours(entry, below(it.key))];
    for (const v of svg) if (!allowed.some((f) => near(v, f.rgba))) out.push(`${it.key} stroke ${fmt(v)} is no stroke of its Figma node ${id} or the nodes below it (${label(allowed)})`);
    const row = rows.get(id);
    if (row?.radius !== undefined && it.radii) {
      const half = Math.min(it.box[2], it.box[3]) / 2, want = Math.min(row.radius, half);
      it.radii.forEach((v, i) => { if (Math.abs(Math.min(v, half) - want) > RADIUS_TOL) out.push(`${it.key} ${CORNERS[i]} radius ${v} != Figma ${row.radius} (node ${id})`); });
    }
  }
  return [...new Set(out)];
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

/** F1 run 11 (gate tightening): the per-tile coverage diff. pixelmatch skips anti-aliased pixels (includeAA false), so a corner-radius or
 *  edge change, which moves only edge coverage, stays under the whole-specimen 0.5% cap (clause radius 12 -> 14: 0.00%). Here every pixel
 *  counts, signed: per TILE_PX square tile (TILE_STRIDE step, overlapping, so a corner is never split) the summed alpha change and the
 *  summed premultiplied change of each colour channel, in whole-pixel units (1 = one pixel of full coverage); the tile value is the
 *  largest absolute sum. Anti-aliasing noise at an unchanged edge cancels in the sum, a moved edge or a new radius does not (a +2 px
 *  radius adds (1 - pi/4)(r2^2 - r1^2) px per corner: 6.0 at 6 -> 8, 11.2 at 12 -> 14). Masked rects are left out. Figma's and Chromium's
 *  corner coverage differ by a fixed amount per shape, so every case has a measured baseline (allowances.json tile_baselines, the worst
 *  tile of the approved build, `estimate`) and fails above baseline + TILE_MARGIN. */
export const TILE_PX = 8;
export const TILE_STRIDE = 4;
export const TILE_MARGIN = 1;
export const TILE_BASELINE_MAX = 6;
export function tileDiffMisses(expected: Buffer, actual: Buffer, masks: Rect[], baseline = 0): string[] {
  const r = tileDiffWorst(expected, actual, masks);
  if (!r) return ["tile check: render and Figma PNG sizes differ"];
  return r.sum > baseline + TILE_MARGIN ? [`tile ${r.x},${r.y} (${TILE_PX}x${TILE_PX} px): coverage diff ${r.sum.toFixed(2)} px over the baseline ${baseline} + ${TILE_MARGIN} (edge or corner change)`] : [];
}
/** The worst tile of the signed coverage diff (null when the sizes differ). */
export function tileDiffWorst(expected: Buffer, actual: Buffer, masks: Rect[]): { x: number; y: number; sum: number } | null {
  const e = PNG.sync.read(expected), a = PNG.sync.read(actual);
  if (e.width !== a.width || e.height !== a.height) return null;
  copyRects(e, a, masks);
  const { width: w, height: h } = e;
  // Four summed-area tables (alpha, r, g, b): each tile sum in O(1).
  const W = w + 1;
  const sat = [0, 1, 2, 3].map(() => new Float64Array(W * (h + 1)));
  const row = new Float64Array(4);
  for (let y = 0; y < h; y++) {
    row.fill(0);
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      row[0] += (a.data[i + 3] - e.data[i + 3]) / 255;
      for (let k = 0; k < 3; k++) row[k + 1] += (a.data[i + k] * a.data[i + 3] - e.data[i + k] * e.data[i + 3]) / 65025;
      for (let k = 0; k < 4; k++) sat[k][(y + 1) * W + x + 1] = sat[k][y * W + x + 1] + row[k];
    }
  }
  const starts = (n: number) => { const out: number[] = []; for (let v = 0; v <= Math.max(0, n - TILE_PX); v += TILE_STRIDE) out.push(v); if (n > TILE_PX && (n - TILE_PX) % TILE_STRIDE) out.push(n - TILE_PX); return out; };
  let worst = { x: 0, y: 0, sum: 0 };
  for (const y0 of starts(h)) for (const x0 of starts(w)) {
    const x1 = Math.min(w, x0 + TILE_PX), y1 = Math.min(h, y0 + TILE_PX);
    for (const t of sat) {
      const sum = Math.abs(t[y1 * W + x1] - t[y0 * W + x1] - t[y1 * W + x0] + t[y0 * W + x0]);
      if (sum > worst.sum) worst = { x: x0, y: y0, sum: Math.round(sum * 100) / 100 };
    }
  }
  return worst;
}
/** Schema check of allowances.json tile_baselines: {"component:<name>/<theme>": measured worst tile, 0 to TILE_BASELINE_MAX}. */
export function validateTileBaselines(file: unknown): string[] {
  const t = (file as { tile_baselines?: unknown }).tile_baselines;
  if (!t || typeof t !== "object" || Array.isArray(t)) return ["allowances.json: no tile_baselines object"];
  return Object.entries(t as Record<string, unknown>).flatMap(([k, v]) => {
    const max = TILE_BASELINE_MAX;
    return /^(component|frame):[a-z0-9-]+\/(light|dark)$/.test(k) && typeof v === "number" && v >= 0 && v <= max ? [] : [`tile_baselines ${k}: must be component:<name>/<theme> or frame:<slug>/<theme> with a value 0 to ${max}`];
  });
}

/** F1 run 13 (bug 2): the Spec draws each focus ring in accent and the build in --mark-core, so the ring band is a masks.json mask; its four
 *  straight bands leave the rounded corners in the diff, where the ring mismatch (up to 4.6 of a tile's coverage sum) would dominate the
 *  single tile baseline of the frame and hide a stamp edge or button corner change elsewhere. The tile check also masks the corner arcs:
 *  the pixels of each corner quadrant whose distance from the corner circle centre lies from `inner` inside to `outer` outside the ring
 *  radius, as one rect per row run. The control inside lies further in (the 2 px gap and the 3 px padding), so its corner is not masked. */
export function ringCornerRects([x, y, w, h]: number[], R: number, inner = 3, outer = 3.5): Rect[] {
  const out: Rect[] = [];
  const lo = (R - inner) ** 2, hi = (R + outer) ** 2, ext = Math.ceil(R + outer);
  for (const [cx, cy, sx, sy] of [[x + R, y + R, -1, -1], [x + w - R, y + R, 1, -1], [x + R, y + h - R, -1, 1], [x + w - R, y + h - R, 1, 1]] as const) {
    for (let k = 0; k < ext; k++) {
      const py = sy < 0 ? Math.floor(cy) - 1 - k : Math.floor(cy) + k;
      let run: number | null = null;
      for (let j = 0; j <= ext; j++) {
        const px = sx < 0 ? Math.floor(cx) - 1 - j : Math.floor(cx) + j;
        const d = (px + 0.5 - cx) ** 2 + (py + 0.5 - cy) ** 2;
        const on = j < ext && d >= lo && d <= hi;
        if (on && run === null) run = px;
        else if (!on && run !== null) { const a = Math.min(run, px - sx), b = Math.max(run, px - sx); out.push([a, py, b - a + 1, 1]); run = null; }
      }
    }
  }
  return out;
}

/** F1 run 11 (items 1 and 2): the painted ARCH-21 FA4 ring. Along the straight part of each edge of the ring box (the corners, radius + 2,
 *  left out) the pixel row or column centred in the 2 px core must be the core colour and the one centred in the 2 px halo outside it the
 *  halo colour (each channel within RING_TOL; at most RING_MISS_SHARE of the samples off). A ring hidden by visibility, opacity, display
 *  or content fails here, whatever its computed border says. */
export const RING_TOL = 16;
export const RING_MISS_SHARE = 0.05;
export function ringPaintMisses(png: Buffer, box: number[], radius: number, core: Rgba, halo: Rgba): string[] {
  const p = PNG.sync.read(png);
  const [x, y, w, h] = box;
  const at = (px: number, py: number): Rgba | null => {
    if (px < 0 || py < 0 || px >= p.width || py >= p.height) return null;
    const i = (py * p.width + px) * 4;
    return [p.data[i], p.data[i + 1], p.data[i + 2], p.data[i + 3]];
  };
  const near = (c: Rgba | null, want: Rgba) => !!c && c[3] >= 250 && [0, 1, 2].every((k) => Math.abs(c[k] - want[k]) <= RING_TOL);
  const out: string[] = [];
  for (const [band, want, off] of [["core", core, 1], ["halo", halo, -1]] as const) {
    const pts: Array<[number, number]> = [];
    const m = radius + 2;
    for (let px = Math.ceil(x + m); px < x + w - m; px++) { pts.push([px, Math.floor(y + off)]); pts.push([px, Math.floor(y + h - off)]); }
    for (let py = Math.ceil(y + m); py < y + h - m; py++) { pts.push([Math.floor(x + off), py]); pts.push([Math.floor(x + w - off), py]); }
    const bad = pts.filter(([px, py]) => !near(at(px, py), want)).length;
    if (!pts.length || bad > RING_MISS_SHARE * pts.length) out.push(`ring ${band}: ${bad} of ${pts.length} edge pixels are not rgb(${want.slice(0, 3).join(",")})`);
  }
  return out;
}

/** F1 run 11 (item 6): the specimen box is pinned to the Figma PNG size, so a component that grows is clipped rather than resized. The
 *  capture measures how far any descendant reaches past the box on each side and the box's scroll overflow. Allowed per side: what the
 *  record explains (the positive text deltas on the right, a Figma text box that itself lies past the frame edge, such as the futures
 *  strip bracket label at Figma y -2.88), plus TEXT_TOL_PX. More fails. */
export type Overflow = { left: number; top: number; right: number; bottom: number; scrollW: number; scrollH: number };
export type Sides = { left: number; top: number; right: number; bottom: number };
export function allowedOverflow(entry: TextWidthEntry | undefined, w: number, h: number): Sides {
  const out = { left: 0, top: 0, right: 0, bottom: 0 };
  for (const r of entry?.runs ?? []) {
    const [x, y, rw, rh] = r.figma;
    out.left = Math.max(out.left, -x);
    out.top = Math.max(out.top, -y);
    out.right = Math.max(out.right, x + rw + Math.max(0, r.delta_w) - w, r.delta_w);
    out.bottom = Math.max(out.bottom, y + rh - h);
  }
  return out;
}
export function overflowMisses(o: Overflow, allowed: number | Sides): string[] {
  const lim: Sides = typeof allowed === "number" ? { left: 0, top: 0, right: Math.max(0, allowed), bottom: 0 } : allowed;
  const sides = (["left", "top", "right", "bottom"] as const).filter((k) => o[k] > lim[k] + TEXT_TOL_PX).map((k) => `${k} ${o[k].toFixed(2)} (allowed ${(lim[k] + TEXT_TOL_PX).toFixed(2)})`);
  const scroll = o.scrollW > Math.ceil(lim.right + TEXT_TOL_PX) || o.scrollH > Math.ceil(lim.bottom + TEXT_TOL_PX) ? [`scroll ${o.scrollW}x${o.scrollH} px`] : [];
  return sides.length || scroll.length ? [`content overflows the Figma-size specimen box: ${[...sides, ...scroll].join(", ")}`] : [];
}

/** F1 run 11 (item 6, size change): a component with one text run records its Figma box (text_widths box: w, h, and auto when the width
 *  follows the text); the root is that box plus the run's recorded width delta (auto) and no taller or shorter, within tol_px. Measured on
 *  the approved build: buttons, chips and brand 0.00 (excluded chip -0.13), stamps 0.00 against the Figma box 0.5 px under the PNG. A
 *  padding or border change that stays inside the pinned specimen, or that cancels the text delta, fails here. */
export type RootBox = { w: number; h: number; auto: boolean; src: string; label: "estimate" };
export function rootSizeMisses(root: { w: number; h: number } | null, entry: (TextWidthEntry & { box?: RootBox }) | undefined): string[] {
  const box = entry?.box;
  if (!box || !entry) return [];
  if (!root) return ["component root not found for the size check"];
  const want = { w: box.w + (box.auto ? entry.runs[0].delta_w : 0), h: box.h };
  const off = Math.abs(root.w - want.w) > entry.tol_px || Math.abs(root.h - want.h) > entry.tol_px;
  return off ? [`component box ${root.w.toFixed(2)}x${root.h.toFixed(2)} != Figma ${box.w}x${box.h}${box.auto ? ` with the recorded text delta ${entry.runs[0].delta_w}` : ""} (+-${entry.tol_px})`] : [];
}

/** F3 run 10, harness fix H1 (lead ruling "F3 lead rulings", 2026-11-09): a control of the 1.4.10 loss-of-function walk, its role and
 *  accessible name (the first line of its aria snapshot) and, for a disclosure, whether it was expanded when the walk met it. */
export type Control = { role: string; name: string; expanded?: boolean };
/** The role and name of an aria snapshot line such as `link "Why this number"` (the name JSON-quoted, empty when there is none). */
export function parseControl(line: string): Control {
  const m = /^([a-z]+)(?: "((?:[^"\\]|\\.)*)")?/.exec(line.trim());
  if (!m) return { role: line.trim(), name: "" };
  return { role: m[1], name: (m[2] ?? "").replace(/\\(.)/g, "$1") };
}
const ACTIVATION = new Set(["link", "button"]);
/** The controls the wide walk reached that the 320 px walks do not, as `role "name" (xN)`. Each 320 px control stands in for one wide
 *  control, in three passes so a looser pass never takes a control an exact one needs: (1) equal role and name; (2) equal name ignoring
 *  case, where a link and a button are one activation control (the D2 desk "Why this number" link to D9 and the M3 phone button that
 *  opens M4 do the same job); (3) an expanded disclosure whose visible label carries its state ("Showing: why this number", WCAG 2.5.3
 *  keeps the label in the name) matches a control of the same role whose name it ends with as whole words. Any other role or name fails. */
export function unreachableControls(wanted: Control[], got: Control[]): string[] {
  const free = got.map(() => true);
  const left = wanted.map(() => true);
  const lc = (s: string) => s.toLowerCase().trim();
  const passes: Array<(w: Control, g: Control) => boolean> = [
    (w, g) => w.role === g.role && w.name === g.name,
    (w, g) => (w.role === g.role || (ACTIVATION.has(w.role) && ACTIVATION.has(g.role))) && lc(w.name) === lc(g.name),
    (w, g) => {
      if (w.role !== g.role || w.expanded !== true || !g.name.trim()) return false;
      const a = lc(w.name), b = lc(g.name);
      return a.length > b.length && a.endsWith(b) && /[\s:]/.test(a[a.length - b.length - 1]);
    },
  ];
  for (const same of passes) wanted.forEach((w, i) => {
    if (!left[i]) return;
    const j = got.findIndex((g, k) => free[k] && same(w, g));
    if (j >= 0) { free[j] = false; left[i] = false; }
  });
  const miss = new Map<string, number>();
  wanted.forEach((w, i) => { if (left[i]) { const k = `${w.role}${w.name ? ` "${w.name}"` : ""}`; miss.set(k, (miss.get(k) ?? 0) + 1); } });
  return [...miss].map(([k, n]) => `${k} (x${n})`);
}

/** F3 run 10, harness fix H2 (lead ruling "F3 lead rulings", 2026-11-09): the component gate's viewport, the 1280 x 720 default grown to
 *  the Figma PNG, so a specimen larger than the default (map-florida-counties light, 1000 x 979) is captured whole, never cut. */
export const SPECIMEN_VIEWPORT = { width: 1280, height: 720 } as const;
export function specimenViewport(png: { width: number; height: number }): { width: number; height: number } {
  return { width: Math.max(SPECIMEN_VIEWPORT.width, Math.ceil(png.width)), height: Math.max(SPECIMEN_VIEWPORT.height, Math.ceil(png.height)) };
}
/** The pixel size of a PNG from its IHDR chunk (bytes 16 to 23), without decoding the image. */
export function pngSize(buf: Buffer): { width: number; height: number } {
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}
