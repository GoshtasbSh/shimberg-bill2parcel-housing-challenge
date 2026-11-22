// Tests for scripts/perf-bytes.mjs on a build made with `--base /<path>/` (V23 deploy, lead LOW): index.html then links
// "/<path>/assets/...", and the first-route bytes must still be counted. Session V23 made it; the dist here is a tiny planted folder.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { measureDist } from "../scripts/perf-bytes.mjs";

function dist(prefix: string): string {
  const d = mkdtempSync(join(tmpdir(), "b2p-perf-bytes-"));
  mkdirSync(join(d, "assets"));
  writeFileSync(join(d, "assets", "index-a.js"), "console.log(1)");
  writeFileSync(join(d, "assets", "index-a.css"), "body{}");
  writeFileSync(join(d, "assets", "inter-latin-wght-normal-x.woff2"), "w");
  writeFileSync(
    join(d, "index.html"),
    `<script type="module" src="${prefix}assets/index-a.js"></script><link rel="stylesheet" href="${prefix}assets/index-a.css"><link rel="preload" as="font" href="${prefix}assets/inter-latin-wght-normal-x.woff2">`,
  );
  return d;
}

describe("perf-bytes under a --base path (V23)", () => {
  it("counts the same first-route files for base /, /b2p-sub/ and ./", () => {
    for (const prefix of ["/", "/b2p-sub/", "/a/b/", "./"]) {
      const d = dist(prefix);
      try {
        const m = measureDist(d);
        expect(m.firstRouteJs.files, prefix).toEqual(["assets/index-a.js"]);
        expect(m.css.files, prefix).toEqual(["assets/index-a.css"]);
        expect(m.fonts.preloaded, prefix).toEqual(["assets/inter-latin-wght-normal-x.woff2"]);
        expect(m.firstRouteJs.gzipBytes, prefix).toBeGreaterThan(0);
      } finally {
        rmSync(d, { recursive: true, force: true });
      }
    }
  });
});
