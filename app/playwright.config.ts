// Playwright config: builds the app, serves it with vite preview on fixed port 4391 (strictPort, so a busy port fails clearly), and runs Chromium at desktop and phone sizes.
// Session 00 made it; Session 09 added the snapshot path so baselines sit in e2e/__screenshots__ per project.
// Session F1 made webServer an array: the API first (re-seeded synthetic sample, every LLM and data variable unset, no .env), then the
// unchanged preview, which proxies /api to it. The F1 resume run (B4) removes the whole workspace/sample before seeding: seed_sample
// returns early while state/seeded.json exists, so removing only projects/ left every run without the sample project. The API project runs only with E2E_API=1; the pixel gate has its own config and never starts the API.
import { defineConfig, devices } from "@playwright/test";

// 4391 avoids the vite preview default (4173) that other local projects often hold.
const port = 4391;
const baseURL = `http://127.0.0.1:${port}`;
const withApi = process.env.E2E_API === "1";
// Copied from the api/tests/walkthrough.sh header: the API isolated from the repo .env and any real workspace or data folder.
const apiEnv = "env -u B2P_LLM_BASE_URL -u B2P_LLM_API_KEY -u B2P_LLM_MODEL -u B2P_DATA_DIR -u B2P_LAYERS_DIR -u B2P_WORKSPACE B2P_API_ENV_FILE=/nonexistent";
const ignore = ["figma/**", "api/**"];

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
      command: `rm -rf ../workspace/sample && ${apiEnv} make -C .. api-sample && ${apiEnv} make -C .. api`,
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `pnpm build && pnpm preview --host 127.0.0.1 --port ${port} --strictPort`,
      url: baseURL,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});
