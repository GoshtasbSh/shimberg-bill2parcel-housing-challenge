// The feature-gate dist test (RUNBOOK-v3 F2): it builds production with the current registry and proves that every sentence or command
// tied to an unbuilt feature (features.ts) is absent from the production bundle and listed under NOT DONE there, while the Vite mode
// figma build holds every one of them. Session F2 made it (WP2), on the pattern of app/src/fixtures/dist.test.ts.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { builtMap } from "../../scripts/features-check.mjs";
import { FEATURES } from "./features";

const APP = join(__dirname, "..", "..");
const REPO = join(APP, "..");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => (statSync(join(dir, n)).isDirectory() ? files(join(dir, n)) : [join(dir, n)]));
}
function buildJs(mode: string, env: NodeJS.ProcessEnv = {}): string {
  const out = mkdtempSync(join(tmpdir(), `b2p-features-${mode}-`));
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", mode, "--outDir", out, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe", env: { ...process.env, ...env } });
  return files(out).filter((f) => f.endsWith(".js")).map((f) => readFileSync(f, "utf8")).join("\n");
}

/** Every `__B2P_FEATURE__.<id> ? <expr> : null` in the page copy, with the string literals (template text parts) of <expr>. */
export function claims(): Array<{ id: string; text: string }> {
  const out: Array<{ id: string; text: string }> = [];
  for (const f of ["home.ts", "how-it-works.ts", "reproduce.ts", "utah.ts"]) {
    const src = readFileSync(join(__dirname, f), "utf8");
    for (const m of src.matchAll(/__B2P_FEATURE__\.(\w+)\s*\?\s*([\s\S]*?)\s*:\s*null\b/g)) {
      const body = m[2];
      for (const s of body.matchAll(/"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g)) {
        const parts = s[1] !== undefined ? [JSON.parse(`"${s[1]}"`) as string] : s[2] !== undefined ? [s[2]] : (s[3] as string).split(/\$\{[^}]*\}/);
        // Short words ("data", "yes") also occur in unrelated code; claims are sentences, commands and labels of 8 characters or more.
        for (const p of parts) if (p.trim().length >= 8) out.push({ id: m[1], text: p });
      }
    }
  }
  return out;
}

/** App source text outside the gated expressions (other modules, and the ungated rest of the copy files): a claim string also found
 *  there (a slot id, a heading another page uses) cannot be proved absent by a grep, so the absence check skips it. */
function ungatedSource(skip: RegExp = /$^/): string {
  const dirs = [join(APP, "src")];
  const texts: string[] = [];
  for (const d of dirs) for (const f of files(d).filter((x) => /\.(ts|tsx)$/.test(x) && !/\.test\.tsx?$/.test(x) && !x.includes("design-v2") && !skip.test(x))) {
    const src = readFileSync(f, "utf8");
    texts.push(/content[\\/](home|how-it-works|reproduce|utah)\.ts$/.test(f) ? src.replace(/__B2P_FEATURE__\.(\w+)\s*\?\s*([\s\S]*?)\s*:\s*null\b/g, "") : src);
  }
  return texts.join("\n");
}

/** A string as a minifier may write it: raw, or with non-ASCII as \uXXXX escapes. */
const forms = (t: string): string[] => [t, t.replace(/[\u0080-￿]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`), JSON.stringify(t).slice(1, -1)];
const inBundle = (js: string, t: string): boolean => forms(t).some((f) => js.includes(f));

let prod = "";
let figma = "";
let allOn = "";
beforeAll(() => {
  prod = buildJs("production");
  figma = buildJs("figma");
  // Every feature check planted true in a production build (vite.config.ts B2P_FEATURES_ALL): what a merged session would ship.
  allOn = buildJs("production", { B2P_FEATURES_ALL: "1" });
}, 360_000);

/** The string literals of the figma-only frame-value modules (D6 and D7/M12), 6 characters or more. */
function frameValues(): string[] {
  const out: string[] = [];
  for (const f of ["figmaHow.ts", "figmaRepro.ts"]) {
    const src = readFileSync(join(APP, "src", "pages", "public", f), "utf8").replace(/^\/\/.*$/gm, "").replace(/\/\*\*[\s\S]*?\*\//g, "");
    for (const s of src.matchAll(/"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) {
      const parts = s[1] !== undefined ? [JSON.parse(`"${s[1]}"`) as string] : (s[2] as string).split(/\$\{[^}]*\}/);
      for (const p of parts) if (p.trim().length >= 8) out.push(p);
    }
  }
  return out;
}

describe("frame values never ship outside the Vite mode figma (review round 1, B2)", () => {
  it("with every feature check true, no registry row, method chip, citation link, variant, analysis, equation or data row is in production", () => {
    // Strings also written elsewhere in shipped source (the slot ids, real methods-map keys in reproduce.ts) are not frame values.
    const rest = ungatedSource(/figma(How|Repro)\.ts$/);
    const values = frameValues();
    expect(values.length).toBeGreaterThan(25);
    const leaks = values.filter((v) => !rest.includes(v) && inBundle(allOn, v));
    expect(leaks).toEqual([]);
    for (const v of ["max_g v<v>", "citation \u2197", "removed layer X"]) expect(inBundle(allOn, v), v).toBe(false);
    expect(inBundle(figma, "bebr_identity")).toBe(true);
    // V17 WP3: the registry rows and equations now ship from model-sources.ts (generated from the engine), so real values such as
    // "bebr_identity" are in production; the frame's own placeholders above never are.
    for (const v of ["bebr_identity", "design choice, no published source", "g = RLV / acquisition - 1"]) expect(inBundle(prod, v), v).toBe(true);
    // The planted build really has every check on: the gated headings ship there.
    expect(inBundle(allOn, "The model in five equations, and the check it has not passed yet")).toBe(true);
    // hazard.py exists since V17, so how_model_equations is built and production holds its heading.
    expect(inBundle(prod, "The model in five equations, and the check it has not passed yet")).toBe(true);
  });
});

describe("feature gate in the production bundle", () => {
  const built = builtMap(FEATURES, REPO);
  const list = claims();
  it("finds the gated claims of every page (the parser sees the copy)", () => {
    expect(list.length).toBeGreaterThan(20);
    expect(new Set(list.map((c) => c.id)).size).toBeGreaterThan(12);
  });
  it("leaves out every claim of an unbuilt feature, and the figma build holds it", () => {
    const off = list.filter((c) => !built[c.id]);
    expect(off.length).toBeGreaterThan(0);
    const rest = ungatedSource();
    const leaks = off.filter((c) => !rest.includes(c.text) && inBundle(prod, c.text)).map((c) => `${c.id}: ${c.text}`);
    expect(leaks).toEqual([]);
    const missing = off.filter((c) => !inBundle(figma, c.text)).map((c) => `${c.id}: ${c.text}`);
    expect(missing).toEqual([]);
  });
  it("keeps every claim of a built feature", () => {
    const on = list.filter((c) => built[c.id]);
    expect(on.filter((c) => !inBundle(prod, c.text)).map((c) => `${c.id}: ${c.text}`)).toEqual([]);
  });
  it("lists every unbuilt id under NOT DONE in production and none in the figma build", () => {
    const ids = Object.keys(built).filter((id) => !built[id]);
    const notDone = (js: string) => (/\[[`"](?:home|how|repro|ut)_[\w`",]*\]/.exec(js)?.[0] ?? "[]").replace(/`/g, '"');
    expect((JSON.parse(notDone(prod)) as string[]).sort()).toEqual(ids.sort());
    expect(figma).not.toMatch(/\[[`"](?:home|how|repro|ut)_[\w`",]*\]/);
  });
});
