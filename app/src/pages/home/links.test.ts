// Tests for the home page link rule (app/src/pages/home/links.ts): the destination routes equal routes.json (when the private design
// pack is present), placeholders fill or leave the link out, and only registered pages render outside the Vite mode figma. Session F2
// made them (WP1); the figma-mode href of every d1/m1 links.json source is checked in app/e2e/figma/links-d1.spec.ts.
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { FIGMA_RUN_HASH } from "../../data/defaultRun";
import { DEST, fill, isBuilt, linkTo } from "./links";

const ROUTES = join(__dirname, "..", "..", "..", "..", "docs", "design", "figma-v2", "routes.json");

describe("links.ts", () => {
  it("DEST equals routes.json route of each destination frame (skips without the private pack)", (ctx) => {
    if (!existsSync(ROUTES)) ctx.skip();
    const routes = new Map((JSON.parse(readFileSync(ROUTES, "utf8")) as { routes: Array<{ frame: string; route: string }> }).routes.map((r) => [r.frame, r.route]));
    for (const [frame, route] of Object.entries(DEST)) expect(route, frame).toBe(routes.get(frame));
  });
  it("fill() replaces :bill, :run, :id and <run_hash>, and gives null when an alias is unknown", () => {
    const h = "a".repeat(64);
    expect(fill(DEST.d7, { bill: "hb1", run: "0001", run_hash: h })).toBe(`/fl/hb1/0001/reproduce?run_hash=${h}`);
    expect(fill(DEST.d7, { run_hash: h })).toBeNull();
    expect(fill(DEST.d6, { run_hash: h })).toBe("/how-it-works");
  });
  it("only registered routes render outside the Vite mode figma", () => {
    expect(isBuilt("/")).toBe(true);
    expect(isBuilt("/fl/hb1/0001/rules")).toBe(true);
    expect(isBuilt("/fl/hb1/0001/unregistered")).toBe(false);
    const hash = "a".repeat(64);
    expect(linkTo("d5", { bill: "hb1", run: "0001", run_hash: hash })).toBe(`/fl/hb1/0001/rules?run_hash=${hash}`);
  });
  it("D6, D7 and D10 are built (F2 WP2): their links render outside the Vite mode figma once the aliases are known", () => {
    const h = "a".repeat(64);
    expect(isBuilt("/how-it-works")).toBe(true);
    expect(isBuilt("/fl/hb1/0001/reproduce")).toBe(true);
    expect(isBuilt("/ut/hb1/0001")).toBe(true);
    expect(linkTo("d6", { run_hash: h })).toBe("/how-it-works");
    expect(linkTo("d7", { bill: "hb1", run: "0001", run_hash: h })).toBe(`/fl/hb1/0001/reproduce?run_hash=${h}`);
    expect(linkTo("d7", { run_hash: h })).toBeNull();
  });
  it("the figma-mode default run is the F1 harness run_hash (app/e2e/figma/lib/pack.ts)", () => {
    expect(FIGMA_RUN_HASH).toBe(createHash("sha256").update("bill2parcel design fixture (not a run)").digest("hex"));
  });
});
