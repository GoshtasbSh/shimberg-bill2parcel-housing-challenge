// The FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0): every built frame (section 1 step 2 filter) in both themes, checked for pixels (1),
// regions (2), geometry with coverage (3), type with the CDP platform font (4) and token colours (5), with masks.json applied.
// Session F1 made it (WP3). Each test writes report/results/<slug>-<theme>.json and PNGs; run.ts prints the table and the HTML report.
// The F1 resume run made geometry cover every data-figma-key element (B5), fixed both-axis exemptions, failed mask keys missing from
// keys/, applied the D1 opsz rule, compared strings with the D5 glyph icons normalised, and resolved figma-only states (D7 scoped-bill).
// F1 resume 4 (team lead ruling 2, 2026-11-06): a frame with a text_widths record in allowances.json gates its text by geometry (each run
// within its recorded delta, Figma size and weight; keyed boxes within their recorded x and width deltas) and masks the text boxes and
// the edge strips that follow the text width from the pixel diff (reported apart from the masks.json cap).
// F1 run 13: check 1b is the component gate's tile check per frame (tile_baselines frame:<slug>/<theme>, ring corner arcs masked too) and check 5d
// holds each keyed element's border sides, SVG strokes and corner radii to its own Figma node (the strips hide the edge they move).
// F3 run 10 (H3): a run whose key an approved mask exempts with geometry.y (BN-3) is free in y and masked at its build rows too.
// F3 run 10 (H4): allowances.json mask_caps sets an approved per-frame, per-theme mask cap (d2, d2-loading, d2b).
// Session FU1: mask_caps rows are held to per-frame ceilings, and geometry.h exempts only TEXT keys of non-PENDING masks.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { FIGMA_FONTS, type FigmaFamily } from "./fonts.ts";
import { maskCapFor, maskExemptions, validateMaskCaps, type MaskCap, frameStrokeMisses, ringCornerRects, ringPaintMisses, colourMatches, tileDiffMisses, tileDiffWorst, validateTileBaselines, paintMisses, type ComponentPaints, diffImages, geometryCheck, gradientMisses, maskArea, maskGateErrors, maskKeyErrors, normaliseGlyphs, opszMisses, PASS, parseColours, regionsFromMeta, segColours, shadowMisses, textMaskRects, textRunMisses, validateTextWidths, type MaskEntry, type Rect, type Rgba, type TextRun, type TextWidthEntry } from "./lib/checks.ts";
import { FIGMA_DIR, loadEffects, loadFrameRows, loadKeys, loadMasks, loadMeta, loadNodes, loadRoutes, loadScope, loadStrings, packPresent, pngPath, REPORT, THEMES, tokenNames, type RouteSpec, type Theme } from "./lib/pack.ts";
import { resolveRoute } from "./lib/scope.ts";
import { cdpFor, collectDom, loadFonts, openFrame, platformFonts, resolveTokens, runActions } from "./lib/render.ts";

const RESULTS = join(REPORT, "results");
const allow = JSON.parse(readFileSync(join(FIGMA_DIR, "allowances.json"), "utf8")) as { text_widths: TextWidthEntry[]; component_paints?: ComponentPaints[]; tile_baselines?: Record<string, number>; mask_caps?: MaskCap[] };
const maskCapErrors = validateMaskCaps(allow);
const textWidthErrors = [...validateTextWidths(allow), ...validateTileBaselines(allow)];
const present = packPresent();
const scope = present ? loadScope() : null;
const frames = scope ? scope.entries.filter((e) => e.state === "check") : [];
const packRoutes = present ? loadRoutes() : new Map<string, RouteSpec>();
// D7: a frame in a figma-only state (scoped-bill) with no routes.json entry yet resolves to its own slug on its base frame's route.
const routes = new Map<string, RouteSpec>(packRoutes);
if (present) for (const row of loadFrameRows()) if (!routes.has(row.slug)) { const r = resolveRoute(row, packRoutes); if (r) routes.set(row.slug, r); }

/** TN-2 option (b): the Spec frame renders all five rings through ?figma-state=focus-all instead of five Tab presses. */
const STATE_OVERRIDE: Record<string, string> = { "spec-focus-states": "focus-all" };

type Result = {
  slug: string; theme: Theme; pass: boolean; diffPct: number | null; worstRegion: { name: string; pct: number } | null;
  coverage: { matched: number; required: number }; geometryMisses: string[]; unmatched: string[]; unknownKeys: string[];
  typeMisses: string[]; colourMisses: string[]; fontErrors: string[]; maskErrors: string[]; sizeError: string | null;
  masks: Array<{ id: string; rect: Rect; area_pct: number }>; frameSize: [number, number];
  textWidth: string | null; textMisses: string[]; textMaskPct: number; texts: TextRun[];
  tileMisses: string[]; tileWorst: { x: number; y: number; sum: number } | null;
};

function px(v: string): number | null {
  if (v === "normal") return 0;
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : null;
}
function features(v: string): Record<string, number> {
  if (!v || v === "normal") return {};
  return Object.fromEntries(v.split(",").map((p) => {
    const m = /"(\w{4})"\s*(\w+)?/.exec(p.trim());
    return m ? [m[1].toLowerCase(), m[2] === undefined || m[2] === "on" ? 1 : m[2] === "off" ? 0 : Number(m[2])] : ["", 0];
  }).filter(([k]) => k));
}

test.describe.configure({ mode: "parallel" });

test.beforeAll(() => mkdirSync(RESULTS, { recursive: true }));

test("design pack present or skipped with a notice", () => {
  test.skip(!present, "figma-diff: docs/design/figma-v2/ absent; pixel gate skipped");
  expect(scope?.errors ?? []).toEqual([]);
});

for (const entry of frames) {
  for (const theme of THEMES) {
    test(`${entry.slug} ${theme}`, async ({ browser }) => {
      const r = routes.get(entry.slug);
      expect(r, `routes.json has no ${entry.slug}`).toBeTruthy();
      const route = r as RouteSpec;
      const texts = loadStrings(entry.slug, theme).filter((t) => t.visible !== false);
      const keys = loadKeys(entry.slug);
      const nodes = loadNodes(entry.slug, theme);
      const frameMasks = loadMasks().filter((m) => m.frame === entry.slug && m.theme === theme);
      const exempt = maskExemptions(frameMasks);
      const boxOf = (k: string): number[] | undefined => (theme === "light" ? keys[k]?.light_box : keys[k]?.dark_box);
      const override = STATE_OVERRIDE[entry.slug];
      const { ctx, page } = await openFrame(browser, override ? { ...route, actions: [] } : route, { theme, state: override ?? undefined });
      const res: Result = {
        slug: entry.slug, theme, pass: false, diffPct: null, worstRegion: null, coverage: { matched: 0, required: 0 }, geometryMisses: [], unmatched: [],
        unknownKeys: [], typeMisses: [], colourMisses: [], fontErrors: [], maskErrors: [], sizeError: null, masks: [], frameSize: [route.screenshot.width, route.screenshot.height],
        textWidth: null, textMisses: [], textMaskPct: 0, texts: [], tileMisses: [], tileWorst: null,
      };
      const fpEntry = allow.component_paints?.find((e) => e.target === `frame:${entry.slug}` && e.theme === theme);
      const tw = allow.text_widths.find((e) => e.target === `frame:${entry.slug}` && e.theme === theme);
      try {
        if (!override) await runActions(page, route);
        await page.locator(`[data-figma-key="${route.ready_key}"]`).first().waitFor({ timeout: 15_000 }).catch(() => undefined);
        res.fontErrors = await loadFonts(page, texts);

        // Screenshot per routes.json mode; the render must have the PNG's pixel size.
        const shot = route.screenshot;
        let actual: Buffer;
        if (shot.mode === "clip") {
          const box = await page.locator(`[data-figma-key="${shot.key ?? entry.slug}"]`).first().boundingBox();
          actual = await page.screenshot({ clip: { x: box?.x ?? 0, y: box?.y ?? 0, width: shot.width, height: shot.height }, animations: "disabled", caret: "hide" });
        } else actual = await page.screenshot({ fullPage: shot.mode === "full-page", animations: "disabled", caret: "hide" });
        const expected = readFileSync(pngPath(entry.slug, theme));

        // Masks: rect, or the keyed boxes. A ring-colour mask (exempt "colour (ring stroke)") covers only the ring band: the 2 px
        // stroke inside the ring box plus the 2 px FA4 halo outside it, never the control inside.
        const band = ([x, y, w, h]: number[], o: number, i: number): Rect[] => [
          [x - o, y - o, w + 2 * o, o + i], [x - o, y + h - i, w + 2 * o, o + i], [x - o, y + i, o + i, h - 2 * i], [x + w - i, y + i, o + i, h - 2 * i],
        ];
        const rectsOf = (m: MaskEntry): Rect[] => {
          if (m.rect) return [m.rect];
          const ring = (m.exempt ?? []).some((e) => e.startsWith("colour (ring"));
          return [...(m.keys ?? []), ...(m.key ? [m.key] : [])].flatMap((k): Rect[] => {
            const b = boxOf(k);
            if (!b) return [];
            return ring ? band(b, 2, 2) : [b as Rect];
          });
        };
        const [fw, fh] = res.frameSize;
        res.masks = frameMasks.flatMap((m) => rectsOf(m).map((rect) => ({ id: m.id ?? m.kind, rect, area_pct: maskArea(rectsOf(m), fw, fh) })));
        // F3 run 10 (H4): an approved allowances.json mask_caps row sets this frame and theme's cap (only up to its cap_pct).
        res.maskErrors = [...maskCapErrors, ...maskGateErrors(frameMasks, fw, fh, rectsOf, maskCapFor(allow.mask_caps, entry.slug, theme))];
        const pixelMasks = frameMasks.flatMap(rectsOf);

        // Ruling 2: the text runs of the keyed TEXT nodes; with a record, the text boxes and edge strips are masked from checks 1 and 2.
        const dom = await collectDom(page, entry.slug);
        const domByKey = new Map(dom.items.map((it) => [it.key, it]));
        res.texts = texts.flatMap((t): TextRun[] => {
          const el = domByKey.get(t.key);
          return el?.textBox ? [{ text: el.text.replace(/\s+/g, " ").trim(), line: 0, box: el.textBox, size: px(el.style["font-size"]) ?? 0, weight: Number(el.style["font-weight"]), colours: segColours(el.segs) }] : [];
        });
        // F3 run 10 (H3): the runs of keys an approved mask exempts with geometry.y (BN-3 paragraphs, the BN-2 footer) may sit off their
        // Figma y when their record names that mask (y_exempt); their build rows join the text mask. Every other run keeps the y check.
        const yFreeKeys = new Set(frameMasks.filter((m) => m.approved_by !== "PENDING" && (m.exempt ?? []).some((e) => e.split(" ")[0] === "geometry.y")).flatMap((m) => [...(m.keys ?? []), ...(m.key ? [m.key] : [])]));
        const yFree = new Set(texts.filter((t) => yFreeKeys.has(t.key)).flatMap((t) => { const el = domByKey.get(t.key); return el ? [el.text.replace(/\s+/g, " ").trim()] : []; }));
        const textMasks = tw ? textMaskRects(tw, res.texts, yFree) : [];
        res.textWidth = tw?.id ?? null;
        res.textMisses = [...textWidthErrors, ...(tw ? textRunMisses(tw, res.texts, yFree) : [])];
        res.textMaskPct = maskArea(textMasks, fw, fh);

        // Checks 1 and 2.
        const diff = diffImages(expected, actual, [...pixelMasks, ...textMasks], regionsFromMeta(loadMeta(entry.slug, theme)));
        res.sizeError = diff.sizeError;
        if (!diff.sizeError) {
          res.diffPct = diff.pct;
          res.worstRegion = diff.regions.reduce<{ name: string; pct: number } | null>((w, x) => (!w || x.pct > w.pct ? x : w), null);
        }
        // F1 run 13 (bug 2): the tile check of the component gate, per frame with the same masks as the pixel diff (pixelmatch with includeAA
        // false cannot see a corner radius or an edge change), against the frame's measured baseline (allowances.json tile_baselines).
        if (!diff.sizeError) {
          const baseline = allow.tile_baselines?.[`frame:${entry.slug}/${theme}`];
          // The ring masks leave the rounded ring corners in the diff: the tile check masks those arcs too (ringCornerRects).
          const ringNodes = new Set((fpEntry?.strokes ?? []).filter((r) => (r as { ring?: boolean }).ring).map((r) => r.node));
          const arcs = Object.keys(keys).filter((k) => ringNodes.has(theme === "light" ? keys[k].light_id : keys[k].dark_id))
            .flatMap((k) => ringCornerRects(boxOf(k) as number[], (fpEntry?.strokes ?? []).find((r) => r.node === (theme === "light" ? keys[k].light_id : keys[k].dark_id))?.radius ?? 0));
          const tileMasks = [...pixelMasks, ...textMasks, ...arcs];
          res.tileWorst = tileDiffWorst(expected, actual, tileMasks);
          res.tileMisses = baseline === undefined ? [`no tile_baselines entry for frame:${entry.slug}/${theme}`] : tileDiffMisses(expected, actual, tileMasks, baseline);
        }
        writeFileSync(join(RESULTS, `${entry.slug}-${theme}.actual.png`), actual);
        writeFileSync(join(RESULTS, `${entry.slug}-${theme}.expected.png`), expected);
        if (diff.diffPng) writeFileSync(join(RESULTS, `${entry.slug}-${theme}.diff.png`), diff.diffPng);

        // Check 3: coverage of the required nodes, and geometry +-1 px on EVERY data-figma-key element (B5); TEXT uses the Range box.
        const byKey = new Map<string, typeof dom.items>();
        for (const it of dom.items) byKey.set(it.key, [...(byKey.get(it.key) ?? []), it]);
        res.unknownKeys = [...byKey.keys()].filter((k) => !keys[k]);
        res.maskErrors.push(...maskKeyErrors(frameMasks, keys));
        const chars = new Map(texts.map((t) => [t.key, t.characters])); // V28b W4-5: an empty TEXT is checked for its box only
        const geo = geometryCheck(nodes.map((n) => (chars.has(n.key) ? { ...n, characters: chars.get(n.key) } : n)), dom.items, [0, 0, fw, fh], exempt, new Map((tw?.geometry ?? []).map((g) => [g.key, { dx: g.dx, dw: g.dw }])));
        res.coverage = { matched: geo.matched, required: geo.required };
        res.unmatched = geo.unmatched;
        res.geometryMisses = geo.misses;

        // Check 4: type, including the platform font CDP reports.
        const cdp = await cdpFor(page);
        for (const t of texts) {
          const el = byKey.get(t.key)?.[0];
          if (!el) continue;
          const miss = (what: string) => res.typeMisses.push(`${t.key}: ${what}`);
          // Figma textCase UPPER/LOWER is a style on the original characters; the DOM text is the rendered (transformed) string.
          const wantText = t.style.textCase === "UPPER" ? t.characters.toUpperCase() : t.style.textCase === "LOWER" ? t.characters.toLowerCase() : t.characters;
          if (!exempt.get(t.key)?.has("type.string") && normaliseGlyphs(el.text) !== normaliseGlyphs(wantText)) miss(`string "${el.text.slice(0, 40)}" != "${wantText.slice(0, 40)}"`);
          const font = FIGMA_FONTS[t.style.fontFamily as FigmaFamily];
          const family = el.style["font-family"].split(",")[0].trim().replace(/^["']|["']$/g, "");
          if (!font) miss(`Figma family ${t.style.fontFamily} not in fonts.ts`);
          else if (family !== font.cssFamily) miss(`family ${family} != ${font.cssFamily}`);
          // Figma stores sizes as float32 (8.640000343); compare to 0.01 px like line-height.
          if (Math.abs((px(el.style["font-size"]) ?? -99) - t.style.fontSize) > 0.01) miss(`size ${el.style["font-size"]} != ${t.style.fontSize}px`);
          if (Number(el.style["font-weight"]) !== t.style.fontWeight) miss(`weight ${el.style["font-weight"]} != ${t.style.fontWeight}`);
          if (Math.abs((px(el.style["line-height"]) ?? -99) - t.style.lineHeightPx) > 0.01 || el.style["line-height"] === "normal") miss(`line-height ${el.style["line-height"]} != ${t.style.lineHeightPx}px`);
          if (Math.abs((px(el.style["letter-spacing"]) ?? -99) - (t.style.letterSpacing ?? 0)) > 0.01) miss(`letter-spacing ${el.style["letter-spacing"]} != ${t.style.letterSpacing}px`);
          const want = Object.fromEntries(Object.entries(t.openTypeFeatures ?? {}).map(([k, v]) => [k.toLowerCase(), v]));
          if (JSON.stringify(features(el.style["font-feature-settings"])) !== JSON.stringify(Object.fromEntries(Object.entries(want).sort()))) miss(`features ${el.style["font-feature-settings"]} != ${JSON.stringify(want)}`);
          if (font) for (const m of opszMisses(font, { variation: el.style["font-variation-settings"], opticalSizing: el.style["font-optical-sizing"] }, t.style.variationSettings?.opsz ?? null)) miss(m);
          if (font) {
            const faces = await platformFonts(cdp, t.key);
            const wantName = (font.platformName as Record<number, string>)[t.style.fontWeight];
            if (faces.length !== 1) miss(`${faces.length} platform fonts (${faces.map((f) => f.familyName).join(", ")}), want exactly one`);
            else if (faces[0].familyName !== wantName || !faces[0].isCustomFont) miss(`platform font ${faces[0].familyName} custom=${faces[0].isCustomFont}, want ${wantName} custom=true`);
          }
        }

        // Check 5: every computed colour on a keyed element is a token of the active theme (or the FA4 white halo).
        const tokens: Rgba[] = [...(await resolveTokens(page, tokenNames())).flatMap(parseColours), [255, 255, 255, 1]];
        const effects = loadEffects();
        // F5r (project lead ruling B, 2026-11-08): named check-5 exceptions for Figma paints that no token binds (unbound-paints.json says
        // "no token -> TEAM NOTE"). Only the listed Figma node, only that exact colour; every other colour of the element is still checked.
        const UNBOUND_PAINTS: Array<{ node: string; rgba: Rgba; reason: string }> = [
          { node: "57:2409", rgba: [0, 0, 0, 1], reason: "w3c light Scrim: Figma paint unbound, TEAM NOTE" },
          { node: "74:7177", rgba: [0, 0, 0, 1], reason: "w3c dark Scrim: Figma paint unbound, TEAM NOTE" },
        ];
        for (const it of dom.items) {
          if (exempt.get(it.key)?.has("colour") || exempt.get(it.key)?.has("all")) continue;
          const nodeId = theme === "light" ? keys[it.key]?.light_id : keys[it.key]?.dark_id;
          const unbound = UNBOUND_PAINTS.filter((u) => u.node === nodeId).map((u) => u.rgba);
          for (const c of it.colours) {
            // WP2: shadows against effects.json (a solid ring against the tokens), gradient stops against the tokens.
            if (c.prop === "box-shadow") { res.colourMisses.push(...shadowMisses(c.value, effects, tokens).map((m) => `${it.key}: ${m}`)); continue; }
            if (c.prop === "background-image") { res.colourMisses.push(...gradientMisses(c.value, tokens).map((m) => `${it.key}: ${m}`)); continue; }
            for (const rgba of parseColours(c.value)) {
            if (rgba[3] === 0) continue;
            if (unbound.some((u) => u.every((v, i) => v === rgba[i]))) continue;
            if (!colourMatches(rgba, tokens)) res.colourMisses.push(`${it.key}: ${c.prop} rgba(${rgba.join(",")}) is no token`);
            }
          }
        }
        // Check 5b (F1 resume 3, BUG 7d): every non-text colour of a keyed element is one of the paints Figma uses in this frame
        // (allowances.json component_paints "frame:<slug>"), so a token swapped for another token fails. Text colour: BUG T, per run. The
        // ring colours of keys under an approved "colour (ring ...)" exemption are left to that mask (the Spec draws the ring in accent).
        const fp = allow.component_paints?.find((e) => e.target === `frame:${entry.slug}` && e.theme === theme);
        if (fp) for (const it of dom.items) {
          if (exempt.get(it.key)?.has("colour") || exempt.get(it.key)?.has("all")) continue;
          const ring = [...(exempt.get(it.key) ?? [])].some((e) => e.startsWith("colour (ring"));
          const own = it.colours.filter((c) => c.prop !== "color" && !(ring && (c.prop === "box-shadow" || c.prop === "outline-color")));
          res.colourMisses.push(...paintMisses(fp, own.map((c) => ({ el: it.key, prop: c.prop, value: c.value, opacity: 1 }))).map((m) => `check 5b: ${m}`));
        }
        // Check 5d (F1 run 13, bug 1): the edge strips hide the edge they move, so each keyed element is held to the stroke of its own Figma
        // node (keys/ id in this theme; allowances.json component_paints strokes) and each corner radius to that node's cornerRadius.
        if (fp?.strokes) {
          const ringKeys = new Set(frameMasks.filter((m) => (m.exempt ?? []).some((e) => e.startsWith("colour (ring"))).flatMap((m) => [...(m.keys ?? []), ...(m.key ? [m.key] : [])]));
          const idOf = (k: string) => (theme === "light" ? keys[k]?.light_id : keys[k]?.dark_id) as string | undefined;
          const below = (k: string) => Object.keys(keys).filter((j) => j.startsWith(`${k}/`)).flatMap((j) => idOf(j) ?? []);
          res.colourMisses.push(...frameStrokeMisses(fp, dom.items.map((it) => ({ key: it.key, colours: it.colours, radii: it.radii, box: it.box })), idOf, below, ringKeys).map((m) => `check 5d: ${m}`));
        } else if (fp) res.colourMisses.push(`check 5d: no strokes record for frame:${entry.slug} ${theme}`);
        // Check 5c (F1 run 11, gate tightening): the ring band is masked from the pixel diff (the Spec draws an accent ring), so the
        // painted FA4 ring is checked on the render itself: the 2 px --mark-core core inside each ring box (Figma box moved by the recorded
        // text delta of its key) and the 2 px white halo outside it. The focus-all rules come from the production :focus-visible rules
        // (src/figma/install.ts), so a ring hidden by visibility, opacity, display or content, or recoloured in tokens.css, fails here.
        if (override === "focus-all") {
          const [core] = parseColours((await resolveTokens(page, ["--mark-core"]))[0] ?? "");
          const geo = new Map((tw?.geometry ?? []).map((g) => [g.key, g]));
          for (const m of frameMasks.filter((q) => (q.exempt ?? []).some((e) => e.startsWith("colour (ring")))) for (const k of m.keys ?? []) {
            const b = boxOf(k);
            if (!b || !core) { res.colourMisses.push(`check 5c: ${k}: no ring box or no --mark-core`); continue; }
            const g = geo.get(k);
            const box = [b[0] + (g?.dx ?? 0), b[1], b[2] + (g?.dw ?? 0), b[3]];
            res.colourMisses.push(...ringPaintMisses(actual, box, 13, core, [255, 255, 255, 1]).map((x) => `check 5c: ${k}: ${x}`));
          }
        }
      } finally {
        res.pass = !res.sizeError && res.diffPct !== null && res.diffPct <= PASS.framePct && (res.worstRegion?.pct ?? 0) <= PASS.regionPct
          && res.tileMisses.length === 0 && res.unmatched.length + res.geometryMisses.length + res.unknownKeys.length + res.typeMisses.length + res.colourMisses.length + res.fontErrors.length + res.maskErrors.length + res.textMisses.length === 0;
        writeFileSync(join(RESULTS, `${entry.slug}-${theme}.json`), JSON.stringify(res, null, 1));
        await ctx.close();
      }
      expect(res.sizeError, "screenshot size").toBeNull();
      expect.soft(res.fontErrors, "fonts").toEqual([]);
      expect.soft(res.maskErrors, "masks").toEqual([]);
      expect.soft(res.diffPct ?? 100, "check 1: differing pixels % of frame").toBeLessThanOrEqual(PASS.framePct);
      expect.soft(res.worstRegion?.pct ?? 0, `check 2: worst region ${res.worstRegion?.name}`).toBeLessThanOrEqual(PASS.regionPct);
      expect.soft(res.tileMisses, "check 1b: per-tile raw diff (corner and edge changes, run 13)").toEqual([]);
      expect.soft(res.unknownKeys, "check 3: data-figma-key not in keys/").toEqual([]);
      expect.soft(res.unmatched, "check 3: coverage").toEqual([]);
      expect.soft(res.geometryMisses, "check 3: geometry +-1 px").toEqual([]);
      expect.soft(res.textMisses, "check 3: text runs within the recorded delta (ruling 2)").toEqual([]);
      expect.soft(res.typeMisses, "check 4: type").toEqual([]);
      expect.soft(res.colourMisses, "check 5: colour").toEqual([]);
    });
  }
}

// One case per run: a dark frame with no data-theme and colorScheme dark must equal the data-theme="dark" render.
test("dark via prefers-color-scheme equals data-theme=dark", async ({ browser }) => {
  const entry = frames[0];
  test.skip(!entry, "no built frame in scope");
  const route = routes.get(entry.slug) as RouteSpec;
  const override = STATE_OVERRIDE[entry.slug];
  const shoot = async (theme: Theme | null) => {
    const { ctx, page } = await openFrame(browser, override ? { ...route, actions: [] } : route, { theme, colorScheme: "dark", state: override ?? undefined });
    if (!override) await runActions(page, route);
    await loadFonts(page, loadStrings(entry.slug, "dark"));
    const png = await page.screenshot({ fullPage: route.screenshot.mode === "full-page", animations: "disabled", caret: "hide" });
    await ctx.close();
    return png;
  };
  const a = await shoot("dark");
  const b = await shoot(null);
  const d = diffImages(a, b, [], []);
  expect(d.sizeError).toBeNull();
  expect(d.pct).toBe(0);
});
