// Tests for the generated icon components in app/src/kit/figma-icons/: each keeps the exported Figma SVG's viewBox and every path d/points exactly, and no hex colour is left.
// The source comparison needs docs/design/figma-v2/icons and skips with a notice when the pack is absent; the no-hex and currentColor checks always run.
// Session F1 made it (WP1).
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const APP = process.cwd();
const SRC = join(APP, "..", "docs/design/figma-v2/icons");
const OUT = join(APP, "src/kit/figma-icons");
const HAS_PACK = existsSync(join(SRC, "INDEX.json"));
const HEX = /#[0-9a-fA-F]{3,8}\b/;

const generated = readdirSync(OUT).filter((f) => f.endsWith(".tsx"));
const slug = (file: string): string => file.replace(/\.tsx$/, "");

function geometry(svg: string): { viewBox: string; shapes: string[] } {
  const viewBox = /viewBox="([^"]+)"/.exec(svg)?.[1] ?? "";
  const shapes = [...svg.matchAll(/\s(d|points)="([^"]+)"/g)].map((m) => `${m[1]}=${m[2]}`);
  return { viewBox, shapes };
}

describe("generated icons", () => {
  it("there is at least one generated icon and an index", () => {
    expect(generated.length).toBeGreaterThan(0);
    expect(existsSync(join(OUT, "index.ts"))).toBe(true);
  });

  it("no generated icon carries a hex colour; one-colour icons paint with currentColor", () => {
    for (const f of generated) {
      const text = readFileSync(join(OUT, f), "utf8");
      expect(text, f).not.toMatch(HEX);
      expect(text, f).toMatch(/currentColor|var\(--/);
    }
  });

  it.skipIf(!HAS_PACK)("one generated icon per exported SVG, and the generator output is current", () => {
    const svgs = readdirSync(SRC).filter((f) => f.endsWith(".svg")).map((f) => f.replace(/\.svg$/, "")).sort();
    expect(generated.map(slug).sort()).toEqual(svgs);
    expect(() => execFileSync("node", ["scripts/icons.mjs", "--check"], { cwd: APP, encoding: "utf8", stdio: "pipe" })).not.toThrow();
  });

  it.skipIf(!HAS_PACK)("each icon keeps the source viewBox and every path d/points exactly", () => {
    for (const f of generated) {
      const src = readFileSync(join(SRC, `${slug(f)}.svg`), "utf8");
      const out = readFileSync(join(OUT, f), "utf8");
      expect(geometry(out), f).toEqual(geometry(src));
      expect(geometry(src).shapes.length, f).toBeGreaterThan(0);
    }
  });

  it.skipIf(!HAS_PACK)("an UNBOUND paint in INDEX.json stops the build", () => {
    let err = "";
    try {
      execFileSync("node", ["scripts/icons.mjs", "--check", "--plant-unbound"], { cwd: APP, encoding: "utf8", stdio: "pipe" });
    } catch (e) {
      err = String((e as { stderr?: string }).stderr ?? e);
    }
    expect(err).toMatch(/UNBOUND/);
  });
});
