// Playwright config: builds the app, serves it with vite preview on fixed port 4391 (strictPort, so a busy port fails clearly), and runs Chromium at desktop and phone sizes.
// Session 00 made it; Session 09 added the snapshot path so baselines sit in e2e/__screenshots__ per project.
// Session F1 made webServer an array: the API first (re-seeded synthetic sample, every LLM and data variable unset, no .env), then the
// unchanged preview, which proxies /api to it. The F1 resume run (B4) removes the whole workspace/sample before seeding: seed_sample
// returns early while state/seeded.json exists, so removing only projects/ left every run without the sample project. The API project runs only with E2E_API=1; the pixel gate has its own config and never starts the API.
// Session F5 (WP3) added, for E2E_API=1 only, a second API on port 8001 for the W2b model_config seed: its own empty workspace and a
// non-NaviGator https base URL with dummy test values (no real key; load_config refuses the host before any request leaves).
// Session V28 (fix branch, 2026-11-16): ports come from e2e/ports.ts (B2P_E2E_PORT, B2P_E2E_API_PORT, B2P_E2E_API2_PORT, defaults
// 4391, 8000, 8001), and no server is ever reused: an e2e run attached to another worktree's preview on 4391 and tested its build.
import { defineConfig, devices } from "@playwright/test";
import { ports } from "./e2e/ports";

// 4391 (the default) avoids the vite preview default (4173) that other local projects often hold.
const { preview: port, api: apiPort, api2: api2Port } = ports();
const baseURL = `http://127.0.0.1:${port}`;
const withApi = process.env.E2E_API === "1";
// Copied from the api/tests/walkthrough.sh header: the API isolated from the repo .env and any real workspace or data folder.
const apiEnv = "env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL -u B2P_DATA_DIR -u B2P_LAYERS_DIR -u B2P_WORKSPACE B2P_API_ENV_FILE=/nonexistent";
// Session V27: static/** is the judged static site's own run (playwright.static.config.ts, pnpm e2e:static).
// V31: login/** runs only under playwright.login.config.ts, which starts the API with its test credential file.
const ignore = ["figma/**", "api/**", "study/**", "static/**", "login/**"];

export default defineConfig({
  testDir: "./e2e",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  snapshotPathTemplate: "{testDir}/__screenshots__/{projectName}/{arg}{ext}",
  use: { baseURL },
  projects: [
    {
      name: "desktop-1440x900",
      testIgnore: ignore,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
    {
      name: "phone-390x844",
      testIgnore: ignore,
      use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } },
    },
    ...(withApi ? [{ name: "api", testMatch: "api/**/*.spec.ts", use: { ...devices["Desktop Chrome"] } }] : []),
  ],
  webServer: [
    {
      // Every run starts from the same seed: the whole synthetic sample (projects and the state/seeded.json marker) is removed and re-seeded first.
      command: `rm -rf ../workspace/sample && ${apiEnv} make -C .. api-sample && ${apiEnv} make -C .. api API_PORT=${apiPort}`,
      url: `http://127.0.0.1:${apiPort}/api/health`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    ...(withApi
      ? [
          {
            command: `rm -rf ../workspace/e2e-model-config && mkdir -p ../workspace/e2e-model-config && cd .. && ${apiEnv} B2P_WORKSPACE=workspace/e2e-model-config B2P_LLM_BASE_URL=https://llm.example.invalid/v1 B2P_LLM_API_KEY=e2e-dummy-not-a-key B2P_LLM_MODEL=e2e-dummy-model uv run python -m b2p_api.app serve --port ${api2Port}`,
            url: `http://127.0.0.1:${api2Port}/api/health`,
            reuseExistingServer: false,
            timeout: 180_000,
          },
        ]
      : []),
    {
      command: `pnpm build && B2P_E2E_API_PORT=${apiPort} pnpm preview --host 127.0.0.1 --port ${port} --strictPort`,
      url: baseURL,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
