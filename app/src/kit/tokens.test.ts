// Tests for the token split: tokens.gen.css is exactly what scripts/tokens.mjs makes from the Figma pack, and the hand-written tokens.css keeps its order, its selectors from main and the --mark-core rule.
// It also checks that the alias block (old names -> Figma names) holds exactly the old names still used in app/src, so it disappears once nothing uses them.
// Session F1 made it (WP1).
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

const APP = process.cwd();
const REPO = join(APP, "..");
const PACK = join(REPO, "docs/design/figma-v2");
const HAS_PACK = existsSync(join(PACK, "tokens.json"));
const GEN_PATH = join(APP, "src/kit/tokens.gen.css");
const CSS_PATH = join(APP, "src/kit/tokens.css");
const gen = readFileSync(GEN_PATH, "utf8");
const css = readFileSync(CSS_PATH, "utf8");

const LIGHT = ':root,[data-theme-scope="light"]';
const DARK_MEDIA = '@media (prefers-color-scheme: dark){:root:not([data-theme="light"])';
const DARK = ':root[data-theme="dark"],[data-theme-scope="dark"]';

function stripComments(s: string): string {
  return s.replace(/\/\*[\s\S]*?\*\//g, "");
}

/** Top-level blocks as [prelude, body]; an @media block keeps its inner rules in body. */
function topBlocks(s: string): Array<[string, string]> {
  const out: Array<[string, string]> = [];
  const src = stripComments(s);
  let i = 0;
  while (i < src.length) {
    const open = src.indexOf("{", i);
    const semi = src.indexOf(";", i);
    if (open < 0) break;
    if (semi >= 0 && semi < open) {
      out.push([src.slice(i, semi).trim(), ""]);
      i = semi + 1;
      continue;
    }
    let depth = 0;
    let j = open;
    for (; j < src.length; j++) {
      if (src[j] === "{") depth++;
      else if (src[j] === "}" && --depth === 0) break;
    }
    out.push([src.slice(i, open).trim(), src.slice(open + 1, j)]);
    i = j + 1;
  }
  return out;
}

/** Every style rule in a stylesheet as [selector, body], @media rules flattened. */
function rules(s: string): Array<[string, string]> {
  const out: Array<[string, string]> = [];
  for (const [pre, body] of topBlocks(s)) {
    if (pre.startsWith("@media") || pre.startsWith("@supports")) out.push(...rules(body));
    else if (!pre.startsWith("@")) out.push([pre.replace(/\s+/g, " "), body]);
  }
  return out;
}

function mainTokensCss(): string | null {
  for (const ref of ["main", "origin/main"]) {
    try {
      return execFileSync("git", ["show", `${ref}:app/src/kit/tokens.css`], { cwd: REPO, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
    } catch {
      /* try the next ref */
    }
  }
  return null;
}

/** Splits tokens.css into its numbered blocks by the "BLOCK n" marker comments. */
function block(n: number): string {
  const start = css.indexOf(`/* BLOCK ${n} `);
  expect(start, `BLOCK ${n} marker`).toBeGreaterThan(-1);
  const next = css.indexOf("/* BLOCK ", start + 5);
  return css.slice(start, next < 0 ? undefined : next);
}

function walk(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...walk(p));
    else out.push(p);
  }
  return out;
}

describe("tokens.gen.css", () => {
  it.skipIf(!HAS_PACK)("equals the output of scripts/tokens.mjs for the current pack", () => {
    const fresh = execFileSync("node", ["scripts/tokens.mjs", "--stdout"], { cwd: APP, encoding: "utf8" });
    expect(gen).toBe(fresh);
  });

  it.skipIf(!HAS_PACK)("holds every Figma colour variable in both modes", () => {
    const pack = JSON.parse(readFileSync(join(PACK, "tokens.json"), "utf8")) as { variables: Array<{ name: string; resolvedType: string }> };
    const blocks = topBlocks(gen);
    for (const v of pack.variables.filter((x) => x.resolvedType === "COLOR")) {
      const prop = `--${v.name.replace(/\//g, "-")}:`;
      for (const [pre, body] of blocks) expect(body, `${prop} under ${pre}`).toContain(prop);
    }
  });

  it("has only custom properties, in exactly the three selector groups tokens.css used on main", () => {
    const blocks = topBlocks(gen);
    expect(blocks.map(([p]) => p)).toEqual([LIGHT, "@media (prefers-color-scheme: dark)", DARK]);
    expect(blocks[1][1].trim().startsWith(':root:not([data-theme="light"]){')).toBe(true);
    const decls = (body: string): string[] => body.replace(/^[^{]*\{|\}\s*$/g, "").split(";").map((d) => d.trim()).filter(Boolean);
    for (const [, body] of blocks) for (const d of decls(body)) expect(d.startsWith("--"), d).toBe(true);
    // The dark groups carry the same colour names as the light group.
    const names = (body: string): string[] => decls(body).map((d) => d.split(":")[0]).filter((n) => !n.startsWith("--type-") && !n.startsWith("--elevation-"));
    expect(names(blocks[1][1])).toEqual(names(blocks[0][1]));
    expect(names(blocks[2][1])).toEqual(names(blocks[0][1]));
  });

  it("never holds --mark-core (ARCH-20 (d): it is not a Figma variable)", () => {
    expect(gen).not.toContain("--mark-core");
  });
});

describe("hand-written tokens.css", () => {
  it("imports tokens.gen.css with the other @imports, before any rule", () => {
    const blocks = topBlocks(css);
    const firstRule = blocks.findIndex(([p]) => !p.startsWith("@import"));
    const imports = blocks.slice(0, firstRule).map(([p]) => p);
    expect(imports).toContain('@import "./tokens.gen.css"');
    expect(blocks.slice(firstRule).some(([p]) => p.startsWith("@import"))).toBe(false);
  });

  it("keeps the blocks in the RUNBOOK-v3 F1 order: alias, non-Figma, ARCH-21 override, base rules", () => {
    const at = [1, 2, 3, 4].map((n) => css.indexOf(`/* BLOCK ${n} `));
    for (const p of at) expect(p).toBeGreaterThan(-1);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
  });

  it("keeps every selector present on main and has a rule for each", () => {
    const main = mainTokensCss();
    if (main === null) {
      console.warn("tokens.test: git ref main not found; selector check skipped");
      return;
    }
    const withRule = new Set(rules(css).filter(([, body]) => body.trim() !== "").map(([sel]) => sel));
    const lost = rules(main).map(([sel]) => sel).filter((sel) => !withRule.has(sel));
    expect(lost, "selectors on main with no non-empty rule now").toEqual([]);
  });

  it("defines --mark-core (18272D) once, in light :root only, never under a dark selector", () => {
    expect(css.match(/--mark-core\s*:/g)).toHaveLength(1);
    for (const [pre, body] of topBlocks(css)) {
      if (!/--mark-core\s*:/.test(body)) continue;
      expect(pre).toBe(":root");
      expect(body).toMatch(/--mark-core\s*:\s*\x2318272D\b/i);
    }
    for (const [pre, body] of topBlocks(css)) {
      const dark = pre.includes("dark") || pre.includes('[data-theme-scope="dark"]');
      if (dark) expect(body, pre).not.toMatch(/--mark-core\s*:/);
    }
  });

  it("has an ARCH-21 contrast-override block whose selector groups mirror tokens.gen.css and are empty at F1", () => {
    const b3 = topBlocks(block(3));
    expect(b3.map(([p]) => p)).toEqual([LIGHT, "@media (prefers-color-scheme: dark)", DARK]);
    expect(b3[1][1].replace(/\s/g, "")).toBe(':root:not([data-theme="light"]){}');
    expect(b3[0][1].trim()).toBe("");
    expect(b3[2][1].trim()).toBe("");
    expect(css).toContain(DARK_MEDIA);
  });

  it("focus ring is the ARCH-21 FA4 two-tone ring: 2px --mark-core core, 2px white (FFFFFF) halo outside it, Spec offset", () => {
    const rule = topBlocks(block(4)).find(([p]) => p === ":focus-visible");
    expect(rule).toBeDefined();
    const body = rule![1].replace(/\s+/g, " ");
    expect(body).toContain("outline:2px solid var(--mark-core)");
    // Spec frame 62:2876 / 74:8257 draws the ring 3px clear of the control (ring box = control + 5px).
    expect(body).toContain("outline-offset:3px");
    expect(body).toMatch(/box-shadow:0 0 0 3px var\(--focus-gap,var\(--bg-canvas\)\),0 0 0 7px \x23FFFFFF/);
  });
  it("buttons and stamps draw the FA4 ring as ::after at control radius + 3 (Spec ring frames 13 and 9), ruling 3a of 2026-11-06", () => {
    const flat = block(4).replace(/\s+/g, " ");
    expect(flat).toMatch(/\.btn\{[^}]*--ctl-r:10px/);
    expect(flat).toMatch(/:is\(\.btn,\.stamp\):focus-visible\{outline:none;box-shadow:none\}/);
    const after = /:is\(\.btn,\.stamp\):focus-visible::after\{([^}]*)\}/.exec(flat)?.[1] ?? "";
    expect(after).toContain('content:""');
    expect(after).toContain("position:absolute;inset:calc(-5px - var(--ctl-bw,0px))");
    expect(flat).toMatch(/\.btn\{[^}]*--ctl-bw:1px/);
    expect(after).toContain("border:2px solid var(--mark-core)");
    expect(after).toContain("border-radius:calc(var(--ctl-r) + 3px)");
    expect(after).toMatch(/box-shadow:0 0 0 2px \x23FFFFFF,inset 0 0 0 3px var\(--focus-gap,var\(--bg-canvas\)\)/);
  });
  // Session F7 (WP1 finding F7-2): useFocusH1 moves focus to the route h1 (tabindex -1, not in the Tab order), and Chromium then matched
  // :focus-visible and drew the FA4 ring with its white halo round the D1, D6, D7, D10, M1, M12 and M15 headings (pixel gate red, dark).
  // Results and county pages already suppress it per page; one rule here covers every route.
  it("the route focus target (h1 with tabindex -1) draws no ring; Tab-reachable controls keep it", () => {
    const flat = block(4).replace(/\s+/g, " ");
    expect(flat).toMatch(/h1\[tabindex="-1"\]:focus,h1\[tabindex="-1"\]:focus-visible\{outline:none;box-shadow:none\}/);
    expect(flat).not.toMatch(/(^|[},])\s*h1:focus-visible\{outline:none/);
  });
});

describe("alias block (old names -> Figma names)", () => {
  const aliasBody = block(1);
  const aliases = [...aliasBody.matchAll(/(--[a-z0-9-]+)\s*:\s*var\((--[a-z0-9-]+)\)/g)].map((m) => [m[1], m[2]] as const);
  const source = walk(join(APP, "src"))
    .filter((p) => !p.endsWith("tokens.css") && !p.endsWith("tokens.gen.css") && /\.(ts|tsx|css|svg)$/.test(p))
    .map((p) => [relative(APP, p), readFileSync(p, "utf8")] as const);
  const genNames = new Set([...gen.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]));
  // The old (pre-F1) token names, frozen from tokens.css at main 80180b9, the last main before the F1 merge. Reading them
  // from the live main ref broke once F1 merged: main then held F1's own new names (--ctl-r, --ctl-bw, --focus-gap).
  // Project lead fix-forward, 2026-11-07. Stored without the leading dashes so this list never counts as a use in app/src.
  const mainNames = new Set(
    [
      "accent", "accent-dark", "accent-soft", "accent-text", "amber", "bad", "bad-soft", "bg", "coral",
      "font", "good", "line", "line-2", "mono", "proxy", "radius", "radius-sm", "ramp-1", "ramp-2",
      "ramp-3", "ramp-4", "ramp-5", "ramp-6", "scrim", "shadow", "surface", "surface-2", "text",
      "text-2", "text-3", "warn", "warn-soft", "water",
    ].map((n) => `--${n}`),
  );
  const used = (name: string): string[] => {
    const re = new RegExp(`${name}(?![a-z0-9-])`);
    return source.filter(([, text]) => re.test(text)).map(([p]) => p);
  };

  it("every alias points at a Figma variable and never shadows one", () => {
    for (const [from, to] of aliases) {
      expect(genNames.has(to) || /^--font-(sans|mono)$/.test(to), `${from} -> ${to}`).toBe(true);
      expect(genNames.has(from), `${from} shadows a Figma variable`).toBe(false);
    }
  });

  it("holds exactly the old names still used in app/src (no unused alias, no used old name missing)", () => {
    for (const [from] of aliases) expect(used(from), `${from} is aliased but unused`).not.toEqual([]);
    const aliased = new Set(aliases.map(([f]) => f));
    const nonFigma = topBlocks(block(2)).flatMap(([, b]) => [...b.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]));
    const missing = [...mainNames].filter((n) => !genNames.has(n) && !aliased.has(n) && !nonFigma.includes(n) && used(n).length > 0);
    expect(missing).toEqual([]);
  });

  it("is deleted once no file in app/src uses an old name", () => {
    const anyUsed = aliases.some(([from]) => used(from).length > 0);
    expect(aliases.length > 0).toBe(anyUsed);
  });
});
