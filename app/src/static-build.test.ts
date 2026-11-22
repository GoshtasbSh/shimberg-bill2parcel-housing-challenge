// The judged static build (ARCH-18, D-4.12; V28 Q2 answer: a build-time mode): `vite build --mode static` drops the workbench
// route registry and every API module, so the dist makes no /api/ request and has no route to the bills dashboard. Session V28
// made it (BN-3); the check runs on a fresh static build in a temp folder.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

const APP = join(__dirname, "..");
let out = "";
let files: Array<{ name: string; text: string }> = [];

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => (statSync(join(dir, n)).isDirectory() ? walk(join(dir, n)) : [join(dir, n)]));
}

beforeAll(() => {
  out = mkdtempSync(join(tmpdir(), "b2p-static-"));
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", "static", "--outDir", out, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe", env: { ...process.env, NODE_ENV: "production" } });
  files = walk(out)
    .filter((f) => /\.(js|html|css|json)$/.test(f))
    .map((f) => ({ name: f.slice(out.length + 1), text: readFileSync(f, "utf8") }));
}, 180_000);

afterAll(() => {
  if (out) rmSync(out, { recursive: true, force: true });
});

describe("static judged build (BN-3)", () => {
  it("builds JS", () => {
    expect(files.some((f) => f.name.endsWith(".js"))).toBe(true);
  });
  it('contains no "/api/" and no "/api" API base anywhere in the dist', () => {
    for (const f of files) {
      expect(f.text.includes("/api/"), f.name).toBe(false);
      expect(/["'`]\/api["'`]/.test(f.text), f.name).toBe(false);
    }
  });
  it("ships none of the workbench pages or the workbench API client", () => {
    for (const f of files) {
      expect(f.text.includes("x-b2p-client"), f.name).toBe(false);
      expect(/workbench/i.test(f.name), f.name).toBe(false);
    }
  });
  it('registers no /workbench route: the only "/workbench" text is the drawn M8 link target, which never renders here', () => {
    for (const f of files) {
      const hits = f.text.split("/workbench").length - 1;
      const drawn = f.text.split("/workbench/projects/:id/review").length - 1;
      expect(hits, f.name).toBe(drawn);
    }
  });
});
