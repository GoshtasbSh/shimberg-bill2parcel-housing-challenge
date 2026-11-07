// Tests for the single API base constant: it defaults to the same-origin /api proxy and only app/src/api/* reads it.
// Session F1 made them (WP3, App-to-API wiring).
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { API_BASE } from "./base";

describe("API_BASE", () => {
  it("defaults to /api, so the browser only calls its own origin", () => {
    expect(API_BASE).toBe("/api");
  });
  it("is used only by app/src/api/*", () => {
    const src = join(__dirname, "..");
    const hits = execFileSync("grep", ["-rl", "--exclude=*.test.*", "--exclude=*.d.ts", "-e", "API_BASE", "-e", "VITE_API_BASE", src], { encoding: "utf8" }).trim().split("\n");
    for (const h of hits) expect(h.startsWith(join(src, "api") + "/"), h).toBe(true);
  });
});
