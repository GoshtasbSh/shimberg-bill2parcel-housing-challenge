// Playwright config for the judged static site (D-4.12, Session V27 static adapter): it publishes one clearly synthetic 2.x run with the
// real `make publish` code (e2e/static/make_site.py), builds `vite build --mode static`, puts the site under dist/data and serves it
// with vite preview on B2P_E2E_STATIC_PORT (4397, strictPort, never reused). B2P_STATIC_SITE=<folder of a make publish output> serves
// that site instead (a real Alachua run checked locally; never committed). No API server runs: the static site has none.
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";
import { ports } from "./e2e/ports";

const { static: port } = ports();
const dir = join(tmpdir(), `b2p-static-e2e-${port}`);
process.env.B2P_STATIC_E2E_DIR = dir; // the spec reads the published index from here
const given = process.env.B2P_STATIC_SITE;
const site = given ? `cp -R '${given}' '${dir}/site'` : `(cd .. && uv run python app/e2e/static/make_site.py '${dir}/site')`;
const vite = "node node_modules/vite/bin/vite.js";

export default defineConfig({
  testDir: "./e2e/static",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://127.0.0.1:${port}` },
  projects: [
    { name: "static-desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "static-phone", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } } },
  ],
  webServer: {
    command: `rm -rf '${dir}' && mkdir -p '${dir}' && ${site} && ${vite} build --mode static --outDir '${dir}/dist' --emptyOutDir --logLevel error && cp -R '${dir}/site' '${dir}/dist/data' && exec ${vite} preview --outDir '${dir}/dist' --host 127.0.0.1 --port ${port} --strictPort`,
    url: `http://127.0.0.1:${port}/data/publish.json`,
    reuseExistingServer: false,
    timeout: 300_000,
  },
});
