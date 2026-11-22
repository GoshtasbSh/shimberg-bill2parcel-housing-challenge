// Playwright config for the FIGMA PIXEL GATE (RUNBOOK-v3 section 5.0): serves only the `vite build --mode figma` output on 4393 (4392 is often held by a WP1 font-measure preview) and
// never starts or calls the API. Projects: "gate" (pixel gate, fonts, banner, no-API, a11y, component gate) and "axe" (report only).
// Session F1 made it (WP3); `pnpm e2e:figma` (run.ts) and `make figma-diff` drive the gate project, `pnpm e2e:axe` the axe project.
import { defineConfig, devices } from "@playwright/test";
import { ports } from "./e2e/ports";

const port = ports().figma; // B2P_E2E_FIGMA_PORT, default 4393 (Session V28 fix branch)
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./e2e/figma",
  testMatch: "*.spec.ts",
  outputDir: "./e2e/figma/report/test-output",
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 120_000,
  reporter: process.env.CI ? "github" : "list",
  use: { ...devices["Desktop Chrome"], baseURL, deviceScaleFactor: 1 },
  projects: [
    { name: "gate", testIgnore: "axe.spec.ts" },
    { name: "axe", testMatch: "axe.spec.ts" },
  ],
  webServer: {
    command: `pnpm exec vite build --mode figma --logLevel warn && pnpm exec vite preview --mode figma --host 127.0.0.1 --port ${port} --strictPort`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
