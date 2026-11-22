// The e2e servers never test a foreign build: every Playwright web server starts fresh (reuseExistingServer false, so a busy port fails
// loudly instead of attaching to another worktree's preview), and each worktree may pick its own ports through B2P_E2E_PORT,
// B2P_E2E_API_PORT, B2P_E2E_API2_PORT and B2P_E2E_FIGMA_PORT (defaults 4391, 8000, 8001, 4393). Session V28 made it (fix branch, 2026-11-16).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const APP = join(__dirname, "..");
type Server = { command: string; url: string; reuseExistingServer: boolean };
type Config = { use?: { baseURL?: string }; webServer: Server | Server[] };

async function load(file: string, env: Record<string, string>): Promise<Config> {
  vi.resetModules();
  for (const [k, v] of Object.entries(env)) vi.stubEnv(k, v);
  return (await import(/* @vite-ignore */ join(APP, file))).default as Config;
}
const servers = (c: Config): Server[] => (Array.isArray(c.webServer) ? c.webServer : [c.webServer]);
afterEach(() => vi.unstubAllEnvs());

describe("e2e servers (V28 fix)", () => {
  it.each(["playwright.config.ts", "playwright.figma.config.ts", "playwright.study.config.ts"])("%s never reuses a running server", async (file) => {
    for (const s of servers(await load(file, { E2E_API: "1", CI: "" }))) expect(s.reuseExistingServer, s.command).toBe(false);
  });
  it("defaults to today's ports", async () => {
    const c = await load("playwright.config.ts", { E2E_API: "1", B2P_E2E_PORT: "", B2P_E2E_API_PORT: "", B2P_E2E_API2_PORT: "", B2P_E2E_FIGMA_PORT: "" });
    expect(c.use?.baseURL).toBe("http://127.0.0.1:4391");
    expect(servers(c).map((s) => s.url)).toEqual(["http://127.0.0.1:8000/api/health", "http://127.0.0.1:8001/api/health", "http://127.0.0.1:4391"]);
  });
  it("takes each port from its B2P_E2E_* variable, end to end", async () => {
    const c = await load("playwright.config.ts", { E2E_API: "1", B2P_E2E_PORT: "4501", B2P_E2E_API_PORT: "8501", B2P_E2E_API2_PORT: "8502" });
    expect(c.use?.baseURL).toBe("http://127.0.0.1:4501");
    const [api, api2, preview] = servers(c);
    expect(api.url).toBe("http://127.0.0.1:8501/api/health");
    expect(api.command).toContain("API_PORT=8501");
    expect(api2.url).toBe("http://127.0.0.1:8502/api/health");
    expect(api2.command).toContain("--port 8502");
    expect(preview.command).toContain("--port 4501");
    expect(preview.command).toContain("B2P_E2E_API_PORT=8501");
    const figma = await load("playwright.figma.config.ts", { B2P_E2E_FIGMA_PORT: "4503" });
    expect(figma.use?.baseURL).toBe("http://127.0.0.1:4503");
  });
  it("refuses a port that is not a number", async () => {
    await expect(load("playwright.config.ts", { B2P_E2E_PORT: "43x" })).rejects.toThrow(/B2P_E2E_PORT/);
  });
  it("the preview proxy and make api follow the API port", () => {
    expect(readFileSync(join(APP, "vite.config.ts"), "utf8")).toMatch(/B2P_E2E_API_PORT/);
    expect(readFileSync(join(APP, "..", "Makefile"), "utf8")).toMatch(/serve --port \$\(API_PORT\)/);
  });
});
