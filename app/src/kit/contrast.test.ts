// ARCH-21 token-pair contrast test over app/src/kit/contrast-pairs.json, run on the generated tokens in light and dark: text >= 4.5:1, graphic and control-border >= 3:1, focus = FA4 two-tone (better layer >= 3:1 on every surface).
// The rule wins over Figma: a failing pair is never changed or hidden; it must be listed in contrast-allowlist.json as "TEAM NOTE v3-e pending", and any new unlisted failing pair fails the test.
// Session F1 made it (WP1). It prints a table of every ratio.
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const APP = process.cwd();
const HAS_PACK = existsSync(join(APP, "..", "docs/design/figma-v2/strings"));
const gen = readFileSync(join(APP, "src/kit/tokens.gen.css"), "utf8");
const css = readFileSync(join(APP, "src/kit/tokens.css"), "utf8");
const pairsPath = join(APP, "src/kit/contrast-pairs.json");

type Theme = "light" | "dark";
type Role = "text" | "graphic" | "control-border" | "focus";
type Pair = { fg: string; surface: string; role: Role; theme: Theme; frames: string[]; count: number };
type Doc = { pairs: Pair[]; recorded_not_gated: Array<{ a: string; b: string; theme: Theme; owner: string; note: string }> };
type Allow = { fg: string; surface: string; role: Role; theme: Theme; ratio: number; status: string };

const doc = JSON.parse(readFileSync(pairsPath, "utf8")) as Doc;
const allow = (JSON.parse(readFileSync(join(APP, "src/kit/contrast-allowlist.json"), "utf8")) as { pairs: Allow[] }).pairs;

/** Custom property values per theme from tokens.gen.css (light group, explicit dark group). */
function themeTokens(): Record<Theme, Map<string, string>> {
  const group = (sel: string): Map<string, string> => {
    const start = gen.indexOf(`${sel}{`);
    const body = gen.slice(start + sel.length + 1, gen.indexOf("}", start));
    return new Map([...body.matchAll(/(--[a-z0-9-]+):([^;]+);/g)].map((m) => [m[1], m[2].trim()]));
  };
  return { light: group(':root,[data-theme-scope="light"]'), dark: group(':root[data-theme="dark"],[data-theme-scope="dark"]') };
}

/** Non-Figma colours the ring uses: --mark-core from tokens.css block 2 and the fixed FA4 halo. */
function extraColours(): Map<string, string> {
  const core = /--mark-core\s*:\s*(#[0-9A-Fa-f]{6})/.exec(css)?.[1];
  const halo = /0 0 0 7px (#[0-9A-Fa-f]{6})/.exec(css)?.[1];
  return new Map([["--mark-core", core ?? ""], ["fa4-halo", halo ?? ""]]);
}

function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

/** Raw WCAG contrast ratio, unrounded: every threshold check uses this (WCAG does not round, so 2.999:1 fails 3:1). */
export function ratio(a: string, b: string): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** Display value for tables, messages and the allowlist: floored to 2 decimals, so a failing ratio never shows at or above its threshold. */
export const shown = (r: number): number => Math.floor(r * 100 + 1e-9) / 100;

const tokens = themeTokens();
const extra = extraColours();
const value = (name: string, theme: Theme): string => extra.get(name) || tokens[theme].get(name) || "";
const MIN: Record<Role, number> = { text: 4.5, graphic: 3, "control-border": 3, focus: 3 };

type Row = { fg: string; surface: string; role: Role; theme: Theme; ratio: number; pass: boolean };

function evaluate(): Row[] {
  const rows: Row[] = [];
  for (const p of doc.pairs) {
    const s = value(p.surface, p.theme);
    if (p.role === "focus") {
      // FA4: the better of the two ring layers must clear 3:1 on the surface.
      const r = Math.max(ratio(value("--mark-core", p.theme), s), ratio(value("fa4-halo", p.theme), s));
      rows.push({ fg: p.fg, surface: p.surface, role: p.role, theme: p.theme, ratio: r, pass: r >= MIN.focus });
      continue;
    }
    const r = ratio(value(p.fg, p.theme), s);
    rows.push({ fg: p.fg, surface: p.surface, role: p.role, theme: p.theme, ratio: r, pass: r >= MIN[p.role] });
  }
  return rows;
}

const key = (r: { fg: string; surface: string; role: string; theme: string }): string => `${r.theme}|${r.role}|${r.fg}|${r.surface}`;

describe("ARCH-21 token-pair contrast", () => {
  const rows = evaluate();

  it("gates the raw ratio, never a rounded one (WCAG does not round: 2.999:1 fails 3:1)", () => {
    // Dark --stamp-line on --stamp-bg is 2.99901:1; rounding to 2 decimals first made it 3.00 and passed it unlisted.
    const r = ratio(value("--stamp-line", "dark"), value("--stamp-bg", "dark"));
    expect(r).toBeGreaterThan(2.999);
    expect(r).toBeLessThan(3);
    expect(r >= MIN.graphic).toBe(false);
    expect(shown(r)).toBe(2.99);
    const row = rows.find((x) => key(x) === "dark|graphic|--stamp-line|--stamp-bg");
    expect(row?.pass).toBe(false);
  });

  it("every pair names tokens that exist in the generated tokens", () => {
    expect(doc.pairs.length).toBeGreaterThan(0);
    for (const p of doc.pairs) {
      expect(value(p.surface, p.theme), `${p.surface} (${p.theme})`).toMatch(/^#[0-9A-F]{6}$/i);
      if (p.role !== "focus") expect(value(p.fg, p.theme), `${p.fg} (${p.theme})`).toMatch(/^#[0-9A-F]{6}$/i);
    }
    expect(value("--mark-core", "light")).not.toBe("");
    expect(value("fa4-halo", "light")).not.toBe("");
  });

  it("covers every role and both themes, with a focus pair for every surface", () => {
    for (const role of ["text", "graphic", "control-border", "focus"] as const) expect(doc.pairs.some((p) => p.role === role), role).toBe(true);
    for (const theme of ["light", "dark"] as const) {
      const surfaces = new Set(doc.pairs.filter((p) => p.theme === theme && p.role !== "focus").map((p) => p.surface));
      const focus = new Set(doc.pairs.filter((p) => p.theme === theme && p.role === "focus").map((p) => p.surface));
      for (const s of surfaces) expect(focus.has(s), `${theme} focus on ${s}`).toBe(true);
    }
  });

  it("prints every ratio", () => {
    const table = rows.map((r) => ({ fg: r.fg, surface: r.surface, role: r.role, theme: r.theme, ratio: shown(r.ratio).toFixed(2), result: r.pass ? "pass" : "FAIL" }));
    console.log(`ARCH-21 contrast pairs (${rows.length}):\n${table.map((t) => `${t.theme.padEnd(5)} ${t.role.padEnd(14)} ${t.fg.padEnd(22)} on ${t.surface.padEnd(20)} ${t.ratio.padStart(6)} ${t.result}`).join("\n")}`);
    for (const n of doc.recorded_not_gated) console.log(`recorded, not gated (${n.owner}): ${n.theme} ${n.a} vs ${n.b} ${shown(ratio(value(n.a, n.theme), value(n.b, n.theme))).toFixed(2)} ${n.note}`);
    expect(table.length).toBe(doc.pairs.length);
  });

  it("no failing pair is unlisted; every listed pair still fails, with its measured ratio and TEAM NOTE status", () => {
    const failing = rows.filter((r) => !r.pass);
    const listed = new Map(allow.map((a) => [key(a), a]));
    const unlisted = failing.filter((r) => !listed.has(key(r))).map((r) => `${key(r)} ${shown(r.ratio)}`);
    expect(unlisted, "NEW failing pairs (write a TEAM NOTE; never change the colour silently)").toEqual([]);
    const stillFailing = new Set(failing.map(key));
    for (const a of allow) {
      expect(stillFailing.has(key(a)), `${key(a)} passes now; remove it from contrast-allowlist.json`).toBe(true);
      expect(a.status).toBe("TEAM NOTE v3-e pending");
      const raw = rows.find((r) => key(r) === key(a))?.ratio;
      expect(a.ratio, `${key(a)} ratio`).toBe(raw === undefined ? undefined : shown(raw));
    }
  });

  it("chart data ink clears 3:1 on the chart surfaces in both themes (ARCH-21, V30 WP3)", () => {
    // Every "var(--x)" the chart code draws with, except text colours and the hollow-mark fill, is data ink: >= 3:1 (WCAG 1.4.11) on
    // --bg-surface (the chart panel) and --bg-canvas, light and dark. Aliases (--ramp-5 -> --data-seq-5) resolve through tokens.css.
    const NOT_INK = new Set(["--accent-on", "--text-2", "--surface"]);
    const alias = new Map([...css.matchAll(/(--[a-z0-9-]+):var\((--[a-z0-9-]+)\)/g)].map((m) => [m[1], m[2]]));
    const resolve = (name: string): string => (alias.has(name) ? resolve(alias.get(name) as string) : name);
    const dir = join(APP, "src/charts");
    const files = execFileSync("ls", [dir], { encoding: "utf8" }).split("\n").filter((f) => f.endsWith(".tsx") && !f.includes(".test."));
    const ink = new Set(files.flatMap((f) => [...readFileSync(join(dir, f), "utf8").matchAll(/"var\((--[a-z0-9-]+)\)"/g)].map((m) => m[1])).filter((n) => !NOT_INK.has(n)));
    expect(ink.size).toBeGreaterThan(0);
    const low: string[] = [];
    for (const theme of ["light", "dark"] as const)
      for (const n of ink)
        for (const surface of ["--bg-surface", "--bg-canvas"]) {
          const r = ratio(value(resolve(n), theme), value(surface, theme));
          if (r < MIN.graphic) low.push(`${theme} ${n} on ${surface} ${shown(r)}`);
        }
    expect(low).toEqual([]);
  });

  it("the FA4 focus ring clears 3:1 on every surface in both themes", () => {
    for (const r of rows.filter((x) => x.role === "focus")) expect(r.pass, key(r)).toBe(true);
  });

  it("records the pairs the WP2 components draw in CSS (tier swatch edge, stamp edges on their fill, range bar, futures dots, .st-bad)", () => {
    // Read from components.css and tokens.css, not from the PNGs (dashed-stamp fix run): the stamp edge is drawn over the fill, which the
    // dashed kinds carry under their gaps, so edge on fill is the boundary every stamp kind shows.
    const want: Array<[string, string, Role]> = [
      ["--line-control", "--bg-surface", "graphic"],
      ["--stamp-line", "--stamp-bg", "graphic"], ["--stamp-line", "--bg-surface", "graphic"],
      ["--status-good-text", "--status-good-bg", "graphic"], ["--status-warn-text", "--status-warn-bg", "graphic"], ["--status-warn-text", "--bg-surface", "graphic"],
      ["--bg-inset", "--bg-surface", "graphic"], ["--data-seq-5", "--bg-inset", "graphic"], ["--bg-inverse", "--data-seq-5", "graphic"], ["--bg-inverse", "--bg-inset", "graphic"],
      ["--data-gain-3", "--bg-surface", "graphic"], ["--text-secondary", "--bg-surface", "graphic"],
      ["--status-bad-text", "--status-bad-bg", "text"],
    ];
    const have = new Set(doc.pairs.map(key));
    for (const theme of ["light", "dark"] as const) for (const [fg, surface, role] of want) expect(have.has(key({ fg, surface, role, theme })), `${theme} ${role} ${fg} on ${surface}`).toBe(true);
  });

  it("records the tier-fill adjacency item for F7 WP2 / V29 / V31 without gating it", () => {
    expect(doc.recorded_not_gated.some((n) => n.a.startsWith("--tier-") && n.owner.includes("F7 WP2"))).toBe(true);
  });

  // County outline (--map-border) against adjacent map fills: no single colour clears 3:1 against every fill (measured best 1.34 light,
  // 1.16 dark; the fills include mid-luminance classes). LEAD DECISION (c) 2026-11-16 keeps the F3 outline: WCAG 1.4.11 is met by the
  // text alternative (each county's class and value in the listbox name and the table; outcomeLegend.test.tsx checks it). See the
  // TEAM LEAD REVIEW row r2 in docs/reports/v2/session-V29.md (SC 1.4.11 cited there: the outline is not "required to understand the content").
  // ARCH-20 (a), (d) pattern pair test, added by session V29 (WP2a). Each status pattern (PROXY, not passed, no estimate), the county
  // outline and the focus ring is a two-layer stroke: core --mark-core plus the fixed FA4 white halo (FFFFFF). The BETTER layer must clear 3:1
  // against every fill a mark can sit on or next to, light and dark. A failing mark pair is never fixed here by changing a token (F1/V30
  // scope): it is listed in MARK_RECORDED with its measured ratio, and any new failing pair fails the test.
  describe("ARCH-20 mark pairs (better layer of --mark-core and halo >= 3:1 on every map fill)", () => {
    const MARKS = ["pattern-proxy", "pattern-not-passed", "pattern-no-estimate", "county-outline", "focus-ring"] as const;
    const FILLS = [
      "--tier-1", "--tier-2", "--tier-3", "--tier-excluded",
      "--data-seq-1", "--data-seq-2", "--data-seq-3", "--data-seq-4", "--data-seq-5", "--data-seq-6", "--data-seq-7",
      "--data-gain-1", "--data-gain-2", "--data-gain-3", "--data-loss-1", "--data-loss-2", "--data-loss-3", "--data-zero",
      "--bg-surface", "--bg-surface-2", "--bg-inset", "--bg-canvas", "--map-water",
    ];
    /** Measured failures recorded for the TEAM NOTE (theme|fill -> better-layer ratio, floored to 2 decimals). Empty means all pass. */
    const MARK_RECORDED: Record<string, number> = {};
    const better = (fill: string, theme: Theme): number => Math.max(ratio(value("--mark-core", theme), value(fill, theme)), ratio(value("fa4-halo", theme), value(fill, theme)));
    const markRows = (["light", "dark"] as const).flatMap((theme) => FILLS.map((fill) => ({ theme, fill, r: better(fill, theme) })));

    it("every fill exists in both themes and the core is theme-invariant", () => {
      for (const { theme, fill } of markRows) expect(value(fill, theme), `${fill} (${theme})`).toMatch(/^#[0-9A-F]{6}$/i);
      expect(value("--mark-core", "dark")).toBe(value("--mark-core", "light"));
    });

    it("--mark-core is declared exactly once, in the plain :root block, so no dark block (OS-dark @media, data-theme, scope) overrides it", () => {
      expect(gen).not.toMatch(/--mark-core\s*:/);
      const code = css.replace(/\/\*[\s\S]*?\*\//g, "");
      expect([...code.matchAll(/--mark-core\s*:/g)].length).toBe(1);
      const home = [...code.matchAll(/([^{}]+)\{([^{}]*)\}/g)].find((m) => /--mark-core\s*:/.test(m[2] ?? ""));
      expect((home?.[1] ?? "").trim()).toBe(":root");
    });

    it("no visible text sits on a tier or ramp fill: map text (the gallery callouts, the county map scale label) sits on a surface chip", () => {
      const src = (f: string) => readFileSync(join(APP, f), "utf8");
      for (const f of ["src/workbench/TierMap.tsx", "src/pages/home/MiniMap.tsx"]) expect(src(f), f).not.toMatch(/<text\b/);
      // CountyMap's one text is the V29 scale bar label, inside g.rs-scale after its --bg-surface chip (.rs-scale-chip) and filled
      // --text-secondary (text-secondary on bg-surface is a gated text pair, light and dark).
      const cm = src("src/pages/results/CountyMap.tsx");
      expect([...cm.matchAll(/<text\b/g)].length).toBe(1);
      expect(cm).toMatch(/className="rs-scale-chip" \/>[\s\S]{0,200}<text [^>]*className="rs-scale-t"/);
      expect(cm).toContain(".rs-scale-chip{fill:var(--bg-surface)}");
      expect(cm).toContain(".rs-scale-t{fill:var(--text-secondary)}");
      const fm = src("src/map/FloridaMap.tsx");
      const pill = /<rect[^>]*fill="var\(--surface\)"[^>]*\/>\s*<text[^>]*>\{label\}<\/text>\s*<text/.exec(fm);
      expect(pill, "callout text on its surface chip").not.toBeNull();
      expect([...fm.matchAll(/<text\b/g)].length).toBe(2);
    });

    it("prints every mark ratio", () => {
      console.log(`ARCH-20 mark pairs (better layer, same for ${MARKS.join(", ")}):\n${markRows.map((x) => `${x.theme.padEnd(5)} on ${x.fill.padEnd(16)} ${shown(x.r).toFixed(2).padStart(6)} ${x.r >= 3 ? "pass" : "FAIL"}`).join("\n")}`);
      expect(markRows.length).toBe(FILLS.length * 2);
    });

    it("no failing mark pair is unlisted; every listed pair still fails with its measured ratio", () => {
      const failing = markRows.filter((x) => x.r < 3);
      expect(failing.filter((x) => !(`${x.theme}|${x.fill}` in MARK_RECORDED)).map((x) => `${x.theme}|${x.fill} ${shown(x.r)}`)).toEqual([]);
      for (const [k, v] of Object.entries(MARK_RECORDED)) expect(shown(failing.find((x) => `${x.theme}|${x.fill}` === k)?.r ?? Number.NaN), k).toBe(v);
    });
  });

  it.skipIf(!HAS_PACK)("contrast-pairs.json equals the output of scripts/contrast-pairs.mjs", () => {
    const fresh = execFileSync("node", ["scripts/contrast-pairs.mjs", "--stdout"], { cwd: APP, encoding: "utf8", maxBuffer: 1 << 26 });
    expect(readFileSync(pairsPath, "utf8")).toBe(fresh);
    // Decoding every frame PNG grows with the pack (47 frames after F0b), past the 5 s default under a parallel run.
  }, 60_000);
});
