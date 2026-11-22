// File access for the FIGMA PIXEL GATE: the design pack under docs/design/figma-v2/ (FRAME-MAP.csv, routes.json, keys/, nodes/, strings/,
// meta/, frames/), STATUS.md, app/e2e/figma/masks.json and the token CSS. It reads frames only from the pack's FRAME-MAP.csv, never ../panel.
// Session F1 made it (WP3); run.ts and the specs share it, and imports carry .ts extensions so Node runs run.ts by type stripping.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { EffectStyle, FigmaNode, MaskEntry } from "./checks.ts";
import { parseFrameMap, parseStatus, resolveScope, resolveSession, type FrameRow, type Scope } from "./scope.ts";

export const FIGMA_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
export const APP = resolve(FIGMA_DIR, "..", "..");
export const REPO = resolve(APP, "..");
/** The design pack; B2P_FIGMA_PACK overrides it (WP2: the pack-missing test points it at an empty folder instead of deleting docs/design). */
export const PACK = process.env.B2P_FIGMA_PACK ? resolve(process.env.B2P_FIGMA_PACK) : join(REPO, "docs", "design", "figma-v2");
export const REPORT = join(FIGMA_DIR, "report");
export const THEMES = ["light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

export type RouteSpec = {
  frame: string;
  route: string;
  viewport: { width: number; height: number; isMobile: boolean; hasTouch: boolean; deviceScaleFactor: number };
  screenshot: { mode: "full-page" | "viewport" | "clip"; width: number; height: number; key?: string };
  actions: Array<{ op: "click" | "press"; value?: string; source_key?: string; key?: string; frame?: string }>;
  figma_state: { value: string } | null;
  ready_key: string;
  route_proposed?: string;
  state_id?: string;
  blocked: unknown;
};
export type KeyEntry = { light_id: string; dark_id: string; light_box: number[]; dark_box: number[] };
export type TextNode = {
  key: string;
  characters: string;
  visible: boolean;
  textLines?: number;
  openTypeFeatures?: Record<string, number>;
  style: { fontFamily: string; fontWeight: number; fontSize: number; lineHeightPx: number; letterSpacing: number; textCase?: string; variationSettings?: Record<string, number> };
};

const json = <T,>(p: string): T => JSON.parse(readFileSync(p, "utf8")) as T;

export const packPresent = (): boolean => existsSync(join(PACK, "FRAME-MAP.csv"));
export const pngPath = (slug: string, theme: Theme): string => join(PACK, "frames", theme, `${slug}.png`);

export function currentBranch(): string {
  try {
    return execFileSync("git", ["rev-parse", "--abbrev-ref", "HEAD"], { cwd: REPO, encoding: "utf8" }).trim();
  } catch {
    return "";
  }
}

/** The built-frame scope for this run (section 1 step 2), from the pack's FRAME-MAP.csv and STATUS.md. */
export function loadScope(env: NodeJS.ProcessEnv = process.env): Scope {
  const rows = parseFrameMap(readFileSync(join(PACK, "FRAME-MAP.csv"), "utf8"));
  const statusPath = join(REPO, "docs", "reports", "v2", "STATUS.md");
  const st = parseStatus(existsSync(statusPath) ? readFileSync(statusPath, "utf8") : "");
  return resolveScope({
    rows,
    merged: st.merged,
    decisions: st.decisions,
    session: resolveSession({ B2P_SESSION: env.B2P_SESSION }, currentBranch()),
    figmaAll: env.FIGMA_ALL === "1",
    required: env.FIGMA_REQUIRED === "1",
    hasPng: (slug) => THEMES.every((t) => existsSync(pngPath(slug, t))),
  });
}

/** FRAME-MAP.csv rows (frame, slug, builder, size, state_id, route_proposed). */
export const loadFrameRows = (): FrameRow[] => parseFrameMap(readFileSync(join(PACK, "FRAME-MAP.csv"), "utf8"));

export function loadRoutes(): Map<string, RouteSpec> {
  const r = json<{ routes: RouteSpec[] }>(join(PACK, "routes.json"));
  return new Map(r.routes.map((x) => [x.frame, x]));
}
export const loadKeys = (slug: string): Record<string, KeyEntry> => json<{ keys: Record<string, KeyEntry> }>(join(PACK, "keys", `${slug}.json`)).keys;
export const loadNodes = (slug: string, theme: Theme): FigmaNode[] => json<{ nodes: FigmaNode[] }>(join(PACK, "nodes", theme, `${slug}.json`)).nodes;
export const loadStrings = (slug: string, theme: Theme): TextNode[] => json<{ texts: TextNode[] }>(join(PACK, "strings", theme, `${slug}.json`)).texts;
export const loadMeta = (slug: string, theme: Theme): string => readFileSync(join(PACK, "meta", theme, `${slug}.xml`), "utf8");
export const loadEffects = (): EffectStyle[] => json<{ styles: EffectStyle[] }>(join(PACK, "effects.json")).styles;
export const loadMasks = (): MaskEntry[] => json<{ masks: MaskEntry[] }>(join(FIGMA_DIR, "masks.json")).masks;

/** Custom property names declared in tokens.gen.css and the hand-written tokens.css (blocks 1-3; aliases resolve to the same values). */
export function tokenNames(): string[] {
  const names = new Set<string>();
  for (const f of ["tokens.gen.css", "tokens.css"]) {
    const css = readFileSync(join(APP, "src", "kit", f), "utf8");
    for (const m of css.matchAll(/(--[\w-]+)\s*:\s*([^;}]+)/g)) if (/^\s*(#|rgb|hsl|color-mix|var\()/i.test(m[2])) names.add(m[1]);
  }
  return [...names];
}

/**
 * Route placeholders (routes.json rules, TN-8) from the design fixture: :run from "run NNNN", :bill from "HB NNNN", <fips> from
 * "FIPS NNNNN". The fixture has no 64-hex run_hash (it shows an abbreviated one), so <run_hash> is a fixed sha256 of a label, which
 * passes the ARCH-4 pattern and is no real run; :id is the label "design" until F5 names a project id. Both are TEAM NOTE items.
 */
export function placeholders(): Record<string, string> {
  const dir = join(APP, "src", "fixtures", "design-v2");
  const values: string[] = [];
  if (existsSync(dir)) for (const f of readdirSync(dir).filter((n) => n.endsWith(".json") && n !== "later-fields.json")) values.push(...json<{ data: Array<{ value: string }> }>(join(dir, f)).data.map((d) => d.value));
  const find = (re: RegExp) => values.map((v) => re.exec(v)?.[1]).find(Boolean);
  return {
    run: find(/\brun (\d{3,})\b/i) ?? "0000",
    bill: (find(/\bHB (\d+)\b/) ?? "0000").replace(/^/, "hb"),
    fips: find(/\bFIPS (\d{5})\b/) ?? "00000",
    id: "design",
    run_hash: createHash("sha256").update("bill2parcel design fixture (not a run)").digest("hex"),
  };
}

/** The URL for a frame: routes.json route with placeholders filled, plus ?figma-state when the frame has one. */
export function frameUrl(r: RouteSpec, state: string | null = r.figma_state?.value ?? null): string {
  const p = placeholders();
  let url = r.route.replace(/:(bill|run|id)\b/g, (_, k: string) => p[k]).replace(/<(run_hash|fips)>/g, (_, k: string) => p[k]);
  if (state) url += `${url.includes("?") ? "&" : "?"}figma-state=${encodeURIComponent(state)}`;
  return url;
}
