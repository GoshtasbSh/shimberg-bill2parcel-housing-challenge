// Vite build config for the app plus the Vitest unit test settings.
// Session 00 made it; unit tests run in jsdom with jest-dom matchers, and e2e/ is left to Playwright.
// Session F1 added the /api proxy (dev and preview, so the browser only calls its own origin), the `figma` mode
// (`vite build --mode figma` writes dist-figma/ and previews on 4393 for the FIGMA PIXEL GATE) and the harness unit tests.
// Session F1 (WP2, perf) added fontPreload: the built index.html preloads only the Inter latin wght file (decision D1) (one variable file holds every
// weight the gallery LCP heading uses); every other face stays font-display: swap and loads on demand by unicode-range.
// Session F2 (WP2) added featureDefines: every app/src/content/features.ts check runs at build time and each __B2P_FEATURE__.<id> is
// defined true or false (all true in the Vite mode figma), so the claim of an unbuilt feature is compiled out of the bundle.
// Session F3 added ENTRY_SHARED: one code-splitting group for the modules the first route owns, so a lazy page that shares them
// (the results page is the third consumer) no longer splits them into six small preloaded chunks (first route 93,046 -> 91,600 B gz).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { builtMap } from "./scripts/features-check.mjs";
import { FEATURES } from "./src/content/features.ts";

/** The build-time feature flags and the NOT DONE list (app/src/content/features.ts). */
function featureDefines(figma: boolean): Record<string, string> {
  // B2P_FEATURES_ALL=1 (tests only) turns every check on in a non-figma build, to prove frame values never ship (review round 1, B2).
  const all = process.env.B2P_FEATURES_ALL === "1";
  const built = all ? Object.fromEntries(Object.keys(FEATURES).map((id) => [id, true])) : builtMap(FEATURES, fileURLToPath(new URL("..", import.meta.url)));
  const ids = Object.keys(FEATURES);
  return {
    ...Object.fromEntries(ids.map((id) => [`__B2P_FEATURE__.${id}`, JSON.stringify(figma || built[id])])),
    __B2P_NOT_DONE__: JSON.stringify(figma ? [] : ids.filter((id) => !built[id])),
    // Session V28 (BN-3): the session of each id, so NOT DONE lines never ship the registry's check metadata (file paths such as
    // app/src/api/figure.ts, which would put "/api/" into the static judged dist).
    __B2P_FEATURE_SESSIONS__: JSON.stringify(Object.fromEntries(ids.map((id) => [id, (FEATURES as Record<string, { session: string }>)[id].session]))),
  };
}

function fontPreload(): Plugin {
  let base = "/";
  return {
    name: "b2p-font-preload",
    apply: "build",
    // V23 deploy: the preload follows `--base` like Vite's own links, so a sub-path build (GitHub Pages project site) has no 404.
    configResolved(c) {
      base = c.base;
    },
    transformIndexHtml: {
      order: "post",
      handler(_html, ctx) {
        const file = Object.keys(ctx.bundle ?? {}).find((f) => /inter-latin-wght-normal-[\w-]+\.woff2$/.test(f));
        return file ? [{ tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: "", href: `${base}${file}` }, injectTo: "head" }] : [];
      },
    },
  };
}

// Session V27 (gate audit 5.7, lead decision (b) 2026-11-22): the static build starts its data requests from index.html, so they no
// longer wait for the entry and the staticSource chunk: a fetch preload (crossorigin, like staticSource's same-origin fetch) for
// data/publish.json and data/bills.json under the Vite base, and for the default run's run.json when the build is given the site
// folder (B2P_PRELOAD_SITE; the default run is staticSource's: the first bill whose run publish.json lists, with run.json listed).
// No modulepreload: perf-bytes counts those links as first-route JS, and the cap holds.
const HEX64 = /^[0-9a-f]{64}$/;
function defaultRunJson(site: string | undefined): string | null {
  if (!site) return null;
  const read = (name: string): unknown => JSON.parse(readFileSync(join(site, name), "utf8"));
  const pub = read("publish.json") as { runs?: Array<{ run_id?: unknown; files?: Record<string, unknown> }> };
  const listed = new Map((pub.runs ?? []).filter((r) => typeof r.run_id === "string" && HEX64.test(r.run_id) && r.files).map((r) => [r.run_id as string, r.files ?? {}]));
  const bills = (read("bills.json") as { bills?: Array<{ run_id?: unknown }> }).bills ?? [];
  const first = bills.find((b) => typeof b.run_id === "string" && listed.has(b.run_id));
  return first && typeof listed.get(first.run_id as string)?.["run.json"] === "string" ? `runs/${first.run_id as string}/run.json` : null;
}
function staticDataPreload(): Plugin {
  let base = "/";
  return {
    name: "b2p-static-data-preload",
    apply: "build",
    configResolved(c) {
      base = c.base;
    },
    transformIndexHtml: {
      order: "post",
      handler() {
        const run = defaultRunJson(process.env.B2P_PRELOAD_SITE);
        return ["publish.json", "bills.json", ...(run ? [run] : [])].map((f) => ({ tag: "link", attrs: { rel: "preload", as: "fetch", crossorigin: "", href: `${base}data/${f}` }, injectTo: "head" as const }));
      },
    },
  };
}

/** Modules the first route loads that lazy pages share: node_modules, figmaKey and the icons of the D1/M1 bars (F5 follow-up 1).
 * Session V27 (first-route bytes): only the runtime packages the first route needs (react, react-dom, react-router, scheduler), so
 * a package only a lazy chunk imports (the ajv runtime of the lazy V09 validator) no longer lands in the first route (-157 B gz). */
const ENTRY_SHARED = /node_modules\/(react|react-dom|react-router|scheduler)\/|src\/kit\/figmaKey|src\/kit\/figma-icons\/(circle-slash|chevron-down|command|file-text|grid|map|menu|moon|search)\.tsx/;

// Session V28 (BN-3, ARCH-18 / D-4.12): the static judged build (`vite build --mode static`) loads an empty workbench registry in
// place of src/routes/workbench.tsx, so no workbench page, no API client and no "/api" string reaches dist-static/.
const WORKBENCH_REGISTRY = fileURLToPath(new URL("./src/routes/workbench.tsx", import.meta.url));
const NO_WORKBENCH = "\0b2p-static-no-workbench";
function staticNoWorkbench(): Plugin {
  return {
    name: "b2p-static-no-workbench",
    enforce: "pre",
    async resolveId(source, importer, options) {
      if (!importer || !/(^|\/)workbench(\.tsx)?$/.test(source)) return null;
      const hit = await this.resolve(source, importer, { ...options, skipSelf: true });
      return hit && hit.id === WORKBENCH_REGISTRY ? NO_WORKBENCH : null;
    },
    load: (id) => (id === NO_WORKBENCH ? "export const workbenchRoutes = [];" : null),
  };
}

// The API port follows B2P_E2E_API_PORT (default 8000) so each worktree's e2e preview proxies to its own API (Session V28 fix branch).
const proxy = { "/api": { target: `http://127.0.0.1:${process.env.B2P_E2E_API_PORT || "8000"}`, changeOrigin: false } };

export default defineConfig(({ mode }) => {
  const figma = mode === "figma";
  return {
    plugins: [react(), fontPreload(), ...(mode === "static" ? [staticNoWorkbench(), staticDataPreload()] : [])],
    define: featureDefines(figma),
    server: { proxy },
    preview: { proxy, ...(figma ? { port: 4393, strictPort: true } : {}) },
    // F3 run 10: the 2.3 KB U+2192 Inter file is never inlined into the CSS as a data URI (it would load on every page instead of on demand
    // by unicode-range); every other asset keeps the default 4 KB inline limit.
    build: { outDir: figma ? "dist-figma" : mode === "static" ? "dist-static" : "dist", assetsInlineLimit: (file: string) => (file.endsWith("inter-arrow-wght-normal.woff2") ? false : undefined), rolldownOptions: { output: { codeSplitting: { groups: [{ name: "shared", test: ENTRY_SHARED, priority: 10 }] } } } },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test-setup.ts"],
      // V30 (lead 2026-11-16): above the 5 s findBy wait, so a slow first render under load fails its query, not the test clock.
      testTimeout: 15000,
      include: ["src/**/*.test.{ts,tsx}", "e2e/figma/lib/**/*.test.ts"],
    },
  };
});
