import { defineConfig, devices } from "@playwright/test";
import { ports } from "./e2e/ports";

const port = ports().figma; // B2P_E2E_FIGMA_PORT, default 4393 (Session V28 fix branch)
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./e2e/study",
  reporter: "list",
  use: { ...devices["Desktop Chrome"], baseURL },
  webServer: {
    command: `pnpm exec vite build --mode figma --logLevel warn && pnpm exec vite preview --mode figma --host 127.0.0.1 --port ${port} --strictPort`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
