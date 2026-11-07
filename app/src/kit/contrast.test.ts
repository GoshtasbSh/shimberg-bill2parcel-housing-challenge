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

  it.skipIf(!HAS_PACK)("contrast-pairs.json equals the output of scripts/contrast-pairs.mjs", () => {
    const fresh = execFileSync("node", ["scripts/contrast-pairs.mjs", "--stdout"], { cwd: APP, encoding: "utf8", maxBuffer: 1 << 26 });
    expect(readFileSync(pairsPath, "utf8")).toBe(fresh);
    // Decoding every frame PNG grows with the pack (47 frames after F0b), past the 5 s default under a parallel run.
  }, 60_000);
});
