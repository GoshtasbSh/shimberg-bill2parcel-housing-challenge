// Playwright config of the judge walk (tools/judge_walk.sh): it starts no server; the walk serves the static build itself on a free port
// and passes it as JUDGE_WALK_BASE. Session F7 made it at the project lead's request (2026-11-22); the walk copies it into the clone.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: "routes.spec.ts",
  retries: 0,
  workers: 2,
  reporter: "list",
  use: { baseURL: process.env.JUDGE_WALK_BASE },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } } },
  ],
});
