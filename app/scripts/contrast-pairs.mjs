// Builds app/src/kit/contrast-pairs.json: each foreground token -> each surface token it is drawn on, with its role (text, graphic, control-border, focus), per theme, for the ARCH-21 token-pair test.
// Sources: text inside page-04 component instances and every text in the Spec frame (fg = the bound variable in strings/), icon instances (graphic), Secondary button strokes (control-border), all from docs/design/figma-v2; the surface (and an icon's colour) is the token whose exact 8-bit value covers the most pixels of the node box in the frame PNG, never a nearest colour.
// Session F1 made it (WP1). Usage: `pnpm contrast-pairs` writes the file; `--stdout` prints it. It records only token names, frame slugs and counts (no Figma text).
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { PNG } from "pngjs";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const PACK = join(APP, "..", "docs/design/figma-v2");
const OUT = join(APP, "src/kit/contrast-pairs.json");
const THEMES = ["light", "dark"];
const SPEC = "spec-focus-states";

const prop = (name) => `--${name.toLowerCase().replace(/[/ ]+/g, "-")}`;

// Surface tokens in tie-break order (several tokens can share one value, e.g. bg/surface and pattern/halo in light).
const SURFACE_ORDER = ["bg/canvas", "bg/surface", "bg/surface-2", "bg/inset", "bg/inverse", "accent/soft", "status/warn-bg", "status/bad-bg", "status/good-bg", "stamp/bg", "accent/default", "accent/hover", "tier/excluded", "tier/3", "tier/2", "tier/1", "map/water"];
// Icon colour candidates in tie-break order; fill-only surface tokens are never an icon colour.
const FG_PREFIX = ["text/", "accent/", "status/", "stamp/", "line/", "tier/", "data/", "brand/"];
const NOT_FG = new Set(["accent/soft", "status/warn-bg", "status/bad-bg", "status/good-bg", "stamp/bg", "line/default", "line/strong", "tier/excluded"]);

function loadTokens() {
  const t = JSON.parse(readFileSync(join(PACK, "tokens.json"), "utf8"));
  const out = {};
  for (const theme of THEMES) {
    const mode = theme === "light" ? "Light" : "Dark";
    out[theme] = t.variables.map((v) => ({ name: v.name, rgb: v.values[mode].rgba255.slice(0, 3).join(","), alpha: v.values[mode].rgba255[3] }));
  }
  return out;
}

function pixels(png, [x, y, w, h]) {
  const counts = new Map();
  const x0 = Math.max(0, Math.round(x));
  const y0 = Math.max(0, Math.round(y));
  const x1 = Math.min(png.width, Math.round(x + w));
  const y1 = Math.min(png.height, Math.round(y + h));
  for (let j = y0; j < y1; j++) {
    for (let i = x0; i < x1; i++) {
      const o = (j * png.width + i) * 4;
      const k = `${png.data[o]},${png.data[o + 1]},${png.data[o + 2]}`;
      counts.set(k, (counts.get(k) ?? 0) + 1);
    }
  }
  return counts;
}

/** Most-covered surface token in the box, ignoring the foreground's own value; it must cover at least `share` of the box
    (so text under a dialog scrim or over a picture, where the colours are blended, stays unresolved instead of guessed). */
function surfaceOf(counts, tokens, excludeRgb, share = 0.4) {
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  let best = null;
  for (const name of SURFACE_ORDER) {
    const t = tokens.find((x) => x.name === name);
    if (!t || t.alpha !== 1 || t.rgb === excludeRgb) continue;
    const n = counts.get(t.rgb) ?? 0;
    if (n > 0 && (!best || n > best.n)) best = { name, rgb: t.rgb, n };
  }
  return best && best.n >= share * total ? best : null;
}

/** Most-covered icon colour; a value equal to a bg/* token is skipped, since it cannot be told apart from a neighbouring surface. */
function fgOf(counts, tokens, surfaceRgb) {
  const surfaceValues = new Set(tokens.filter((t) => t.name.startsWith("bg/")).map((t) => t.rgb));
  let best = null;
  const ordered = tokens.filter((t) => FG_PREFIX.some((p) => t.name.startsWith(p)) && !NOT_FG.has(t.name)).sort((a, b) => FG_PREFIX.findIndex((p) => a.name.startsWith(p)) - FG_PREFIX.findIndex((p) => b.name.startsWith(p)));
  for (const t of ordered) {
    if (t.alpha !== 1 || t.rgb === surfaceRgb || surfaceValues.has(t.rgb)) continue;
    const n = counts.get(t.rgb) ?? 0;
    if (n >= 3 && (!best || n > best.n)) best = { name: t.name, rgb: t.rgb, n };
  }
  return best;
}

// Pairs the WP2 components draw in CSS (components.css, tokens.css), which the frame sampling cannot see: page-04 component PNGs are
// not frames, and an edge or dot is too thin to win a box count. fg -> surface as the CSS paints it; the surface of a component that
// sits on a card is --bg-surface. Added by the F1 dashed-stamp fix run.
const CSS_PAIRS = [
  { fg: "--line-control", surface: "--bg-surface", role: "graphic", css: ".tierchip i (swatch edge on the chip)" },
  { fg: "--stamp-line", surface: "--stamp-bg", role: "graphic", css: ".stamp .edge (Not passed, Proxy: edge on fill, dashed fill under the gaps)" },
  { fg: "--stamp-line", surface: "--bg-surface", role: "graphic", css: ".stamp.k-not-backtested .edge (dashed edge on its fill)" },
  { fg: "--status-good-text", surface: "--status-good-bg", role: "graphic", css: ".stamp.k-passed .edge" },
  { fg: "--status-warn-text", surface: "--status-warn-bg", role: "graphic", css: ".stamp.k-estimate .edge" },
  { fg: "--status-warn-text", surface: "--bg-surface", role: "graphic", css: ".stamp.k-illustrative .edge (dashed edge on its fill)" },
  { fg: "--bg-inset", surface: "--bg-surface", role: "graphic", css: ".rb .rb-track (range track on the card)" },
  { fg: "--data-seq-5", surface: "--bg-inset", role: "graphic", css: ".rb .rb-bar (p10 to p90 on the track)" },
  { fg: "--bg-inverse", surface: "--data-seq-5", role: "graphic", css: ".rb .rb-med (median over the bar)" },
  { fg: "--bg-inverse", surface: "--bg-inset", role: "graphic", css: ".rb .rb-med (median over the track)" },
  { fg: "--data-gain-3", surface: "--bg-surface", role: "graphic", css: ".futures .f-dot (future above T)" },
  { fg: "--text-secondary", surface: "--bg-surface", role: "graphic", css: ".futures .f-dot.below stroke, .f-ink (T line, bracket)" },
  { fg: "--status-bad-text", surface: "--status-bad-bg", role: "text", css: ".st-bad (Stale, Rejected pills)" },
];

export function build() {
  const tokens = loadTokens();
  const pairs = new Map();
  const skipped = { text_unbound: 0, text_not_drawn: 0, text_no_surface: 0, icon_unresolved: 0, border_unresolved: 0 };
  const add = (theme, role, fg, surface, frame, css) => {
    const k = `${theme}|${role}|${fg}|${surface}`;
    const p = pairs.get(k) ?? { fg, surface, role, theme, frames: new Set(), count: 0, css: new Set() };
    p.frames.add(frame);
    if (css) p.css.add(css);
    p.count++;
    pairs.set(k, p);
  };
  for (const theme of THEMES) {
    const tk = tokens[theme];
    const byName = new Map(tk.map((t) => [t.name, t]));
    for (const file of readdirSync(join(PACK, "nodes", theme)).filter((f) => f.endsWith(".json")).sort()) {
      const slug = file.replace(/\.json$/, "");
      const pngPath = join(PACK, "frames", theme, `${slug}.png`);
      const strPath = join(PACK, "strings", theme, `${slug}.json`);
      if (!existsSync(pngPath) || !existsSync(strPath)) continue;
      const png = PNG.sync.read(readFileSync(pngPath));
      const nodes = JSON.parse(readFileSync(join(PACK, "nodes", theme, file), "utf8")).nodes.filter((n) => n.visible);
      const byKey = new Map(nodes.map((n) => [n.key, n]));
      const instances = nodes.filter((n) => n.type === "INSTANCE" && n.componentName);
      const inComponent = (key) => instances.some((n) => !n.componentName.startsWith("Icon/") && key.startsWith(`${n.key}/`));
      // text
      for (const t of JSON.parse(readFileSync(strPath, "utf8")).texts) {
        if (!t.visible) continue;
        if (slug !== SPEC && !inComponent(t.key)) continue;
        const node = byKey.get(t.key);
        if (!node) continue;
        const fills = [...(t.fills ?? []), ...(t.overrides ?? []).flatMap((o) => o.fills ?? [])].filter((f) => f.visible !== false && f.type === "SOLID");
        const counts = pixels(png, node.box);
        for (const f of fills) {
          if (!f.boundVariable) {
            skipped.text_unbound++;
            continue;
          }
          const fg = byName.get(f.boundVariable.name);
          // The text must be drawn in the PNG: at least one pixel of the exact fill value inside its box (clipped or covered text is skipped).
          if (!fg || !counts.get(fg.rgb)) {
            skipped.text_not_drawn++;
            continue;
          }
          const s = surfaceOf(counts, tk, fg.rgb);
          if (!s) {
            skipped.text_no_surface++;
            continue;
          }
          add(theme, "text", prop(f.boundVariable.name), prop(s.name), slug);
        }
      }
      for (const n of instances) {
        // graphic: icons as drawn in each frame
        if (n.componentName.startsWith("Icon/")) {
          const counts = pixels(png, n.box);
          const [x, y, w, h] = n.box;
          const s = surfaceOf(counts, tk, null, 0.25);
          const fg = s && fgOf(pixels(png, [x + 2, y + 2, w - 4, h - 4]), tk, s.rgb);
          if (!s || !fg) skipped.icon_unresolved++;
          else add(theme, "graphic", prop(fg.name), prop(s.name), slug);
        }
        // control-border: Secondary button stroke (top edge row) on the surface just outside the button
        if (n.name === "Button" && /Kind=Secondary/.test(n.componentName)) {
          const [x, y, w] = n.box;
          const edge = pixels(png, [x + 12, y, w - 24, 1]);
          const outside = pixels(png, [x + 12, y - 2, w - 24, 1]);
          const s = surfaceOf(outside, tk, null);
          const fg = s && fgOf(edge, tk, s.rgb);
          if (!s || !fg) skipped.border_unresolved++;
          else add(theme, "control-border", prop(fg.name), prop(s.name), slug);
        }
      }
    }
    for (const c of CSS_PAIRS) add(theme, c.role, c.fg, c.surface, "page-04", c.css);
    // focus: the FA4 two-tone ring on every surface token seen in this theme plus every bg/* token
    const surfaces = new Set([...pairs.values()].filter((p) => p.theme === theme).map((p) => p.surface));
    for (const t of tk) if (t.name.startsWith("bg/")) surfaces.add(prop(t.name));
    for (const s of [...surfaces].sort()) add(theme, "focus", "fa4-ring", s, SPEC);
  }
  const roleOrder = ["text", "graphic", "control-border", "focus"];
  const list = [...pairs.values()]
    .map((p) => ({ fg: p.fg, surface: p.surface, role: p.role, theme: p.theme, frames: [...p.frames].sort(), count: p.count, ...(p.css.size ? { css: [...p.css].sort() } : {}) }))
    .sort((a, b) => a.theme.localeCompare(b.theme) || roleOrder.indexOf(a.role) - roleOrder.indexOf(b.role) || a.fg.localeCompare(b.fg) || a.surface.localeCompare(b.surface));
  const doc = {
    _about: "ARCH-21 token pairs for the contrast test (src/kit/contrast.test.ts). Generated by app/scripts/contrast-pairs.mjs from the Figma pack (page-04 component instances in the frames, and the Spec frame 62:2876 / 74:8257); do not edit by hand, run `pnpm contrast-pairs`. Session F1 made it; F2-F7 append the pairs they introduce.",
    rule: "text >= 4.5:1; graphic and control-border >= 3:1; focus = ARCH-21 FA4 two-tone ring (2px --mark-core core + 2px white halo), the better layer >= 3:1 on the surface",
    method: "fg of text = bound variable in strings/, kept only when at least one pixel of that exact value is drawn in its box; surface and icon colour (counted 2px inside the icon box) = token whose exact 8-bit value covers the most pixels of the node box in frames/<theme>/<frame>.png (never nearest), covering at least 40% of the box (25% for an icon), else the node is skipped and counted; control-border = Secondary button top-edge row vs the row 2px above; frame \"page-04\" with a css list = a pair the WP2 component CSS draws (CSS_PAIRS in the script)",
    skipped,
    recorded_not_gated: THEMES.flatMap((theme) => [["tier/1", "tier/2"], ["tier/2", "tier/3"], ["tier/3", "tier/excluded"]].map(([a, b]) => ({ a: prop(a), b: prop(b), theme, owner: "F7 WP2 / V29 / V31", note: "adjacent tier fills (design README: about 2.5-2.7:1); recorded, not gated here" }))),
    pairs: list,
  };
  return `${JSON.stringify(doc, null, 2)}\n`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!existsSync(join(PACK, "strings"))) {
    console.log("contrast-pairs: docs/design/figma-v2 is absent; restore the design pack from private-docs (RUNBOOK-v3 section 2). Nothing generated.");
    process.exit(0);
  }
  const json = build();
  if (process.argv.includes("--stdout")) process.stdout.write(json);
  else {
    writeFileSync(OUT, json);
    console.log(`contrast-pairs: wrote ${OUT}`);
  }
}
