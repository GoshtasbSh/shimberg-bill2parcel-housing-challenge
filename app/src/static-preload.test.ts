// The static judged build starts its data requests from index.html (gate audit 5.7, lead decision (b) 2026-11-22): a fetch preload
// for data/publish.json and data/bills.json, plus the default run's run.json when the build is given the site (B2P_PRELOAD_SITE),
// all under the Vite base; the entry starts the lazy validator in parallel on a run page. The default build gets none of it.
// Session V27 made the checks before the code; each runs on a fresh build in a temp folder.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

const APP = join(__dirname, "..");
const RUN = "ab".repeat(32);
const OTHER = "cd".repeat(32);
let tmp = "";

function build(name: string, args: string[], env: Record<string, string> = {}): string {
  const out = join(tmp, name);
  execFileSync(process.execPath, [join(APP, "node_modules/vite/bin/vite.js"), "build", ...args, "--outDir", out, "--emptyOutDir", "--logLevel", "error"], {
    cwd: APP,
    stdio: "pipe",
    env: { ...process.env, NODE_ENV: "production", ...env },
  });
  return out;
}

const html = (dir: string) => readFileSync(join(dir, "index.html"), "utf8");
const fetchLinks = (text: string) => [...text.matchAll(/<link rel="preload" as="fetch" crossorigin="" href="([^"]+)">/g)].map((m) => m[1]);

let based = "";
let plain = "";
let dflt = "";
beforeAll(() => {
  tmp = mkdtempSync(join(tmpdir(), "b2p-preload-"));
  const site = join(tmp, "site");
  mkdirSync(site);
  // the first bill whose run is published is the default run (staticSource readIndex): OTHER is listed first but not published
  writeFileSync(join(site, "publish.json"), JSON.stringify({ runs: [{ run_id: RUN, files: { "run.json": "0".repeat(64) } }] }));
  writeFileSync(join(site, "bills.json"), JSON.stringify({ bills: [{ run_id: OTHER, project_id: "x" }, { run_id: RUN, project_id: "a-bill" }] }));
  based = build("based", ["--mode", "static", "--base", "/sub/"], { B2P_PRELOAD_SITE: site });
  plain = build("plain", ["--mode", "static"]);
  dflt = build("default", []);
}, 300_000);

afterAll(() => {
  if (tmp) rmSync(tmp, { recursive: true, force: true });
});

describe("static build preloads its index and default run (5.7 option b)", () => {
  it("preloads publish.json, bills.json and the default run's run.json under --base", () => {
    expect(fetchLinks(html(based))).toEqual(["/sub/data/publish.json", "/sub/data/bills.json", `/sub/data/runs/${RUN}/run.json`]);
  });
  it("without the site it preloads the index only, at the root base", () => {
    expect(fetchLinks(html(plain))).toEqual(["/data/publish.json", "/data/bills.json"]);
  });
  it("the entry starts the lazy validator chunk itself (no link, so the first-route bytes stay as they are)", () => {
    const entry = html(plain).match(/<script type="module" crossorigin src="\/(assets\/index-[^"]+\.js)"/)?.[1];
    const validate = readdirSync(join(plain, "assets")).find((f) => /^validate-.*\.js$/.test(f));
    expect(entry && validate).toBeTruthy();
    expect(readFileSync(join(plain, entry as string), "utf8")).toContain(validate);
    expect(html(plain)).not.toContain(validate);
  });
  it("the default build preloads no data file", () => {
    expect(fetchLinks(html(dflt))).toEqual([]);
    expect(html(dflt)).not.toContain("data/");
  });
});
