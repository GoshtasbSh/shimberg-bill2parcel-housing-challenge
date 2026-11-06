// Tests for laterField and the fixture source: the design fixture and later-fields.json load only in the Vite mode figma.
// Session F1 made them (WP3); the synthetic fixture is what a clean checkout and CI read.
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });

describe("laterField", () => {
  it("is the only reader of later-fields.json", () => {
    const src = join(__dirname, "..");
    const hits = execFileSync("grep", ["-rl", "later-fields", src, "--exclude=*.test.*"], { encoding: "utf8" }).trim().split("\n");
    expect(hits).toEqual([join(__dirname, "laterField.ts")]);
  });
  it("returns undefined outside the Vite mode figma", async () => {
    const { laterField } = await import("./laterField");
    expect(laterField("run_hash")).toBeUndefined();
  });
  it("answers in the figma mode without throwing when the key is absent", async () => {
    vi.stubEnv("MODE", "figma");
    const { laterField } = await import("./laterField");
    expect(laterField("no_such_field_anywhere")).toBeUndefined();
  });
});

describe("fixture source", () => {
  it("gives no design fixture outside the figma mode", async () => {
    const { designFixture } = await import("./source");
    expect(designFixture("spec-focus-states")).toBeUndefined();
  });
  it("loads the committed synthetic fixture in any mode", async () => {
    const { syntheticFixture } = await import("./source");
    const fx = syntheticFixture("sample");
    expect(fx?.synthetic).toBe(true);
    expect(fx?.fields.every((f) => /synthetic/i.test(f.value))).toBe(true);
  });
  it("loads the design fixture in the figma mode when pnpm fixtures:design has run", async (ctx) => {
    vi.stubEnv("MODE", "figma");
    const { designFixture, designFrames } = await import("./source");
    if (designFrames().length === 0) ctx.skip(); // clean checkout: no design pack, notice in the skip
    expect(designFixture("spec-focus-states")?.frame).toBe("spec-focus-states");
  });
});

describe("figma-state hook", () => {
  it("is null outside the figma mode even with the query set", async () => {
    window.history.replaceState(null, "", "/gallery?figma-state=focus-all");
    const { figmaState } = await import("../figma/state");
    expect(figmaState()).toBeNull();
  });
  it("reads ?figma-state in the figma mode", async () => {
    vi.stubEnv("MODE", "figma");
    window.history.replaceState(null, "", "/gallery?figma-state=focus-all");
    const { figmaState } = await import("../figma/state");
    expect(figmaState()).toBe("focus-all");
  });
});
