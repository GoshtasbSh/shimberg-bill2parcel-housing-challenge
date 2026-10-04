// Playwright config: builds the app, serves it with vite preview on fixed port 4391 (strictPort, so a busy port fails clearly), and runs Chromium at desktop and phone sizes.
// Session 00 made it; Session 09 added the snapshot path so baselines sit in e2e/__screenshots__ per project.
import { defineConfig, devices } from "@playwright/test";

// 4391 avoids the vite preview default (4173) that other local projects often hold.
const port = 4391;
const baseURL = `http://127.0.0.1:${port}`;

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
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
    {
      name: "phone-390x844",
      use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } },
    },
  ],
  webServer: {
    command: `pnpm build && pnpm preview --host 127.0.0.1 --port ${port} --strictPort`,
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
