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

// Session V27 (static adapter, D-4.12): the judged build reads the published site and never ships a fixture number.
describe("static judged build reads the published site (V27)", () => {
  it("ships no fixture run, bill index or fixture DataSource", () => {
    for (const f of files) {
      for (const h of ["cafe", "dead", "beef", "0bad"]) expect(f.text.includes(h.repeat(16)), `${f.name} ${h}`).toBe(false);
      expect(f.text.includes("2e2cb981009bebbff24b3672334d176ec88152b8ec0e23c7c4db852089e5d9e6"), f.name).toBe(false);
      expect(f.text.includes("Example County"), f.name).toBe(false);
      expect(f.text.includes("synthetic-run"), f.name).toBe(false);
      expect(/fixtureSource|run\.[0-9a-f]{64}/i.test(f.name), f.name).toBe(false);
    }
  });
  it("carries the static adapter, which reads publish.json under data/", () => {
    expect(files.some((f) => f.text.includes("publish.json") && f.text.includes("places_unit.json"))).toBe(true);
  });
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

// Session V23 (deploy): a static build under a sub-path (GitHub Pages project site) keeps every index.html link under that base,
// the Inter font preload included; a root-absolute preload 404s there.
describe("static build under a --base path (V23 deploy)", () => {
  it("puts every root-absolute href and src of index.html under the base", () => {
    const sub = mkdtempSync(join(tmpdir(), "b2p-static-base-"));
    try {
      execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", "--mode", "static", "--base", "/b2p-sub/", "--outDir", sub, "--emptyOutDir", "--logLevel", "error"], { cwd: APP, stdio: "pipe", env: { ...process.env, NODE_ENV: "production" } });
      const html = readFileSync(join(sub, "index.html"), "utf8");
      const links = [...html.matchAll(/\b(?:href|src)="(\/[^"]*)"/g)].map((m) => m[1]);
      expect(links.some((l) => l.endsWith(".woff2"))).toBe(true);
      for (const l of links) expect(l.startsWith("/b2p-sub/"), l).toBe(true);
    } finally {
      rmSync(sub, { recursive: true, force: true });
    }
  }, 180_000);
});
