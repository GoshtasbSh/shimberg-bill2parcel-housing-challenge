// The pack-missing path of `pnpm e2e:figma` / `make figma-diff` (RUNBOOK-v3 section 5.0 CI): with no design pack the runner skips with a
// notice and exits 0; with FIGMA_REQUIRED=1 it exits non-zero with "figma-diff: design pack missing". Session F1 made it (WP2, WP3 leftover c).
// B2P_FIGMA_PACK points the runner at an empty temp folder, so docs/design is never touched.
import { spawnSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const RUN = join(__dirname, "..", "run.ts");
const empty = mkdtempSync(join(tmpdir(), "b2p-nopack-"));
const run = (env: Record<string, string>) =>
  spawnSync(process.execPath, ["--no-warnings", RUN], { encoding: "utf8", env: { ...process.env, FIGMA_REQUIRED: "", ...env, B2P_FIGMA_PACK: empty }, timeout: 60_000 });

describe("figma-diff without the design pack", () => {
  it("skips with a notice and exits 0", () => {
    const r = run({});
    expect(r.status).toBe(0);
    expect(r.stdout).toMatch(/figma-diff: .*absent.*pixel gate skipped/);
  });
  it("with FIGMA_REQUIRED=1 exits non-zero with 'figma-diff: design pack missing'", () => {
    const r = run({ FIGMA_REQUIRED: "1" });
    expect(r.status).not.toBe(0);
    expect(r.stderr).toContain("figma-diff: design pack missing");
  });
});
