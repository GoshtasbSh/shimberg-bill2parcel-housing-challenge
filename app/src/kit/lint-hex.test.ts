// Tests for scripts/lint-hex.mjs, the "no raw hex colour outside tokens.css and tokens.gen.css" lint (RUNBOOK-v3 F1 Lint line).
// It runs the lint on app/src (must pass) and on temporary folders with a planted hex in a .tsx, a .svg, inline SVG and a JSX fill prop (each must fail).
// Session F1 made it (WP1); the planted values are built at run time so this file holds no hex literal itself.
import { execFileSync } from "node:child_process";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

const APP = process.cwd();
const H = (v: string): string => `#${v}`;
const dirs: string[] = [];

function lint(dir?: string): { code: number; out: string } {
  try {
    const out = execFileSync("node", ["scripts/lint-hex.mjs", ...(dir ? [dir] : [])], { cwd: APP, encoding: "utf8", stdio: "pipe" });
    return { code: 0, out };
  } catch (e) {
    const err = e as { status: number; stdout: string; stderr: string };
    return { code: err.status, out: `${err.stdout}${err.stderr}` };
  }
}

function plant(name: string, text: string): string {
  const d = mkdtempSync(join(tmpdir(), "b2p-hex-"));
  dirs.push(d);
  mkdirSync(join(d, "kit"), { recursive: true });
  writeFileSync(join(d, name), text);
  return d;
}

afterEach(() => {
  while (dirs.length) rmSync(dirs.pop()!, { recursive: true, force: true });
});

describe("lint-hex", () => {
  it("app/src passes", () => {
    const r = lint();
    expect(r.out).toBe("lint-hex: ok\n");
    expect(r.code).toBe(0);
  });

  it("fails on a hex colour in a .tsx style", () => {
    const r = lint(plant("A.tsx", `export const A = () => <div style={{ color: "${H("12ab3f")}" }} />;\n`));
    expect(r.code).toBe(1);
    expect(r.out).toMatch(/A\.tsx:1/);
  });

  it("fails on a hex fill in a .svg file", () => {
    const r = lint(plant("i.svg", `<svg viewBox="0 0 24 24"><path d="M0 0" fill="${H("FFF")}"/></svg>\n`));
    expect(r.code).toBe(1);
    expect(r.out).toMatch(/i\.svg:1/);
  });

  it("fails on inline SVG and JSX fill/stroke props in a .tsx", () => {
    const r = lint(plant("B.tsx", `export const B = () => (\n  <svg><path d="M0 0" stroke={"${H("00756A")}"} fill="${H("0a0b0c80")}" /></svg>\n);\n`));
    expect(r.code).toBe(1);
    expect(r.out).toMatch(/B\.tsx:2/);
  });

  it("fails on a hex colour in a .css or .ts file", () => {
    expect(lint(plant("x.css", `.a{background:${H("abc")}}\n`)).code).toBe(1);
    expect(lint(plant("y.ts", `export const c = "${H("abcdef")}";\n`)).code).toBe(1);
  });

  it("allows hex only in kit/tokens.css and kit/tokens.gen.css", () => {
    const d = plant("kit/tokens.css", `:root{--a:${H("abcdef")}}\n`);
    writeFileSync(join(d, "kit/tokens.gen.css"), `:root{--b:${H("123456")}}\n`);
    expect(lint(d).code).toBe(0);
  });
});
