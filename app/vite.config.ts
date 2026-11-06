// Vite build config for the app plus the Vitest unit test settings.
// Session 00 made it; unit tests run in jsdom with jest-dom matchers, and e2e/ is left to Playwright.
// Session F1 added the /api proxy (dev and preview, so the browser only calls its own origin), the `figma` mode
// (`vite build --mode figma` writes dist-figma/ and previews on 4393 for the FIGMA PIXEL GATE) and the harness unit tests.
// Session F1 (WP2, perf) added fontPreload: the built index.html preloads only the Inter latin wght file (decision D1) (one variable file holds every
// weight the gallery LCP heading uses); every other face stays font-display: swap and loads on demand by unicode-range.
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

function fontPreload(): Plugin {
  return {
    name: "b2p-font-preload",
    apply: "build",
    transformIndexHtml: {
      order: "post",
      handler(_html, ctx) {
        const file = Object.keys(ctx.bundle ?? {}).find((f) => /inter-latin-wght-normal-[\w-]+\.woff2$/.test(f));
        return file ? [{ tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: "", href: `/${file}` }, injectTo: "head" }] : [];
      },
    },
  };
}

const proxy = { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } };

export default defineConfig(({ mode }) => {
  const figma = mode === "figma";
  return {
    plugins: [react(), fontPreload()],
    server: { proxy },
    preview: { proxy, ...(figma ? { port: 4393, strictPort: true } : {}) },
    build: { outDir: figma ? "dist-figma" : "dist" },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test-setup.ts"],
      include: ["src/**/*.test.{ts,tsx}", "e2e/figma/lib/**/*.test.ts"],
    },
  };
});
