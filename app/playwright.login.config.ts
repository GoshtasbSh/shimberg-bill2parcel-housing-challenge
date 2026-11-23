// Playwright config for the workbench login (Session V23, lead GO on item 4; ARCH-24 (b), TL12): the API runs on loopback with a
// test-only credential file written to a temp folder (e2e/login/serve_api.py), the production build is served by vite preview with
// its /api proxy, and the specs log in through the page. Ports from e2e/ports.ts: B2P_E2E_LOGIN_PORT (4399) and
// B2P_E2E_LOGIN_API_PORT (8002).
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";
import { ports } from "./e2e/ports";

const { login: port, loginApi: apiPort } = ports();
const dir = join(tmpdir(), `b2p-login-e2e-${apiPort}`);
const vite = "node node_modules/vite/bin/vite.js";

export default defineConfig({
  testDir: "./e2e/login",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://127.0.0.1:${port}` },
  projects: [
    { name: "login-desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "login-phone", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: `rm -rf '${dir}' && mkdir -p '${dir}' && cd .. && exec uv run python app/e2e/login/serve_api.py '${dir}' ${apiPort}`,
      url: `http://127.0.0.1:${apiPort}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `${vite} build --outDir '${dir}/dist' --emptyOutDir --logLevel error && B2P_E2E_API_PORT=${apiPort} exec ${vite} preview --outDir '${dir}/dist' --host 127.0.0.1 --port ${port} --strictPort`,
      url: `http://127.0.0.1:${port}/`,
      reuseExistingServer: false,
      timeout: 300_000,
    },
  ],
});
