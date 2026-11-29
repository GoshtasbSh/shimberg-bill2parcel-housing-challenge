// Tests for app/src/api/workbench.ts: the CrossSiteGuard header on every non-GET request, paths per s08-api, ApiError kept verbatim,
// and the rule that only routes/workbench.tsx and app/src/workbench/ import the module. Session F5 made them (WP1); WP2 widened the
// importer scan (L4: single quotes, .ts suffix, dynamic import()) and proved it with planted files.
import { mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { ApiError, liveTransport, workbenchApi } from "../api/workbench";

function recorder(status = 200, body: unknown = {}) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetcher = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} });
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  }) as unknown as typeof fetch;
  return { calls, api: workbenchApi(liveTransport(fetcher)) };
}
const header = (init: RequestInit, name: string) => (init.headers as Record<string, string> | undefined)?.[name];

describe("workbench API module", () => {
  it("uploads a bill file as multipart form data with no JSON content type (Step 2 E)", async () => {
    const { calls, api } = recorder(201, {});
    const file = new File([new Uint8Array([37, 80, 68, 70])], "bill.pdf", { type: "application/pdf" });
    await api.billFile("p1", file);
    const { url, init } = calls[0];
    expect(url).toBe("/api/projects/p1/bill");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect(header(init, "content-type")).toBeUndefined();
    expect(header(init, "x-b2p-client")).toBe("app");
  });
  it("sends x-b2p-client: app on every non-GET request and never on a GET", async () => {
    const { calls, api } = recorder(201, {});
    await api.createProject("t");
    await api.billText("p1", "text");
    await api.billUrl("p1", "https://www.flsenate.gov/x");
    await api.compile("p1");
    await api.cancelJob("j1");
    await api.listProjects();
    await api.getProject("p1");
    await api.listJobs("p1");
    const writes = calls.filter((c) => c.init.method !== "GET");
    expect(writes).toHaveLength(5);
    for (const c of writes) expect(header(c.init, "x-b2p-client"), c.url).toBe("app");
    for (const c of calls.filter((x) => x.init.method === "GET")) expect(header(c.init, "x-b2p-client"), c.url).toBeUndefined();
  });

  it("uses the s08-api paths: projects nested, jobs and layers top-level", async () => {
    const { calls, api } = recorder(200, []);
    await api.getDraft("p 1");
    await api.listRules("p1");
    await api.listRuns("p1");
    await api.compileLog("p1");
    await api.listJobs("p1");
    await api.getJob("j1");
    await api.listLayers();
    expect(calls.map((c) => `${c.init.method} ${c.url}`)).toEqual([
      "GET /api/projects/p%201/draft",
      "GET /api/projects/p1/rules",
      "GET /api/projects/p1/runs",
      "GET /api/projects/p1/compile/log",
      "GET /api/jobs?project_id=p1",
      "GET /api/jobs/j1",
      "GET /api/layers",
    ]);
  });

  it("sends exactly the documented request bodies", async () => {
    const { calls, api } = recorder(201, {});
    await api.createProject("My title");
    await api.billText("p1", "abc");
    await api.billUrl("p1", "https://www.flsenate.gov/x");
    expect(calls.map((c) => c.init.body)).toEqual(['{"title":"My title"}', '{"text":"abc"}', '{"url":"https://www.flsenate.gov/x"}']);
  });

  // Session F5 (WP3): the review writes (WP2 checker unit gap) and the run calls of W5 and W6.
  it("sends x-b2p-client: app on PATCH /draft/rules, POST /rules/commit, POST /runs and POST /jobs/{id}/cancel", async () => {
    const { calls, api } = recorder(200, {});
    await api.patchRule("p1", "R-1", { action: "approve", base_hash: "0".repeat(64), reviewer: "A" });
    await api.commitRules("p1", { version: "1.0.0", note: "n", reviewer: "A", base_hash: "0".repeat(64), approve_pending: false });
    await api.startRun("p1", {});
    await api.cancelJob("j1");
    expect(calls.map((c) => `${c.init.method} ${c.url}`)).toEqual([
      "PATCH /api/projects/p1/draft/rules/R-1",
      "POST /api/projects/p1/rules/commit",
      "POST /api/projects/p1/runs",
      "POST /api/jobs/j1/cancel",
    ]);
    for (const c of calls) expect(header(c.init, "x-b2p-client"), c.url).toBe("app");
    expect(calls[2].init.body).toBe("{}");
  });

  it("uses the s08-api run paths: run, counties and funnel with ?scenario=, the input check and removed layers; never /diff", async () => {
    const { calls, api } = recorder(200, []);
    await api.getRun("p1", "r 1");
    await api.runCounties("p1", "r1", "rules/1.0.0.yaml");
    await api.runFunnel("p1", "r1", "today");
    await api.runCheck("p1", "r1");
    await api.listRemovedLayers();
    expect(calls.map((c) => `${c.init.method} ${c.url}`)).toEqual([
      "GET /api/projects/p1/runs/r%201",
      "GET /api/projects/p1/runs/r1/counties?scenario=rules%2F1.0.0.yaml",
      "GET /api/projects/p1/runs/r1/funnel?scenario=today",
      "GET /api/projects/p1/runs/r1/check",
      "GET /api/layers/removed",
    ]);
    expect(Object.keys(api).some((k) => /diff/i.test(k))).toBe(false);
  });

  it("throws ApiError with the API's code, reason and items exactly as sent", async () => {
    const { api } = recorder(409, { code: "no_model", reason: "No model is set up.", items: ["a", "b"] });
    const e = await api.compile("p1").catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e).toMatchObject({ status: 409, code: "no_model", reason: "No model is set up.", items: ["a", "b"] });
  });

  it("is imported only by routes/workbench.tsx and app/src/workbench/", () => {
    const src = join(__dirname, "..");
    const ok = (f: string) => f === join(src, "routes", "workbench.tsx") || f.startsWith(join(src, "workbench") + "/") || f === join(src, "api", "workbench.ts");
    expect(importers(src).filter((f) => !ok(f))).toEqual([]);
  });

  it("the importer scan catches double and single quotes, a .ts suffix and dynamic import() (L4 plants)", () => {
    const d = mkdtempSync(join(tmpdir(), "b2p-imp-"));
    try {
      const plant = (name: string, text: string) => writeFileSync(join(d, name), text);
      plant("a.tsx", 'import { workbenchApi } from "../api/workbench";\n');
      plant("b.ts", "import type { Rule } from '../api/workbench';\n");
      plant("c.ts", 'export * from "./api/workbench.ts";\n');
      plant("d.tsx", 'const m = await import("../api/workbench");\n');
      plant("e.ts", "const m = import( '../../src/api/workbench.ts' );\n");
      plant("f.ts", 'import { x } from "../api/workbenchish";\n// api/workbench in a comment is not an import\n');
      expect(importers(d).map((f) => f.slice(d.length + 1)).sort()).toEqual(["a.tsx", "b.ts", "c.ts", "d.tsx", "e.ts"]);
    } finally {
      rmSync(d, { recursive: true, force: true });
    }
  });
});

/** Source files (tests excluded) that import app/src/api/workbench by any import form: static, type-only, re-export or dynamic import(). */
function importers(dir: string): string[] {
  const re = /(?:from\s*|import\s*\(\s*|import\s+)["'][^"']*api\/workbench(?:\.ts)?["']/;
  const out: string[] = [];
  const walk = (d: string): void => {
    for (const name of readdirSync(d)) {
      const p = join(d, name);
      if (statSync(p).isDirectory()) {
        if (name !== "node_modules") walk(p);
      } else if (/\.(tsx?|mjs|js)$/.test(name) && !/\.test\./.test(name) && re.test(readFileSync(p, "utf8"))) out.push(p);
    }
  };
  walk(dir);
  return out;
}

// Session V27 (F6 WP1): the W6 slider calls over V25's routes. A point answered at once is the point; a point the server turned into a
// job is the job's id (the controller follows it, then reads the saved point); a point not saved yet reads as null.
describe("W6 slider calls (F6)", () => {
  it("levers, evaluate and readPoint use the V25 paths; evaluate posts the lever and level", async () => {
    const { calls, api } = recorder(200, []);
    await api.listLevers("p1", "r1");
    await api.evaluate("p1", "r1", "fee_multiplier", 1.5);
    await api.readPoint("p1", "r1", "fee_multiplier", 1.5);
    expect(calls.map((c) => `${c.init.method} ${c.url}`)).toEqual([
      "GET /api/projects/p1/runs/r1/levers",
      "POST /api/projects/p1/runs/r1/evaluate",
      "GET /api/projects/p1/runs/r1/points/fee_multiplier/1.5",
    ]);
    expect(JSON.parse(String(calls[1].init.body))).toEqual({ lever: "fee_multiplier", level: 1.5 });
  });
  it("a 200 evaluate is the point and a 202 is the job the server made", async () => {
    expect(await recorder(200, { schema: "b2p.lever_point/4" }).api.evaluate("p1", "r1", "cost_scale", 1.1)).toEqual({ kind: "point", point: { schema: "b2p.lever_point/4" } });
    expect(await recorder(202, { id: "j9", state: "queued" }).api.evaluate("p1", "r1", "cost_scale", 1.1)).toEqual({ kind: "job", job_id: "j9" });
  });
  it("a point not saved yet (404) reads as null; any other refusal is an ApiError", async () => {
    expect(await recorder(404, { code: "no_point", reason: "not made yet", items: [] }).api.readPoint("p1", "r1", "r_dev", 0.25)).toBeNull();
    await expect(recorder(400, { code: "not_a_level", reason: "x", items: [] }).api.readPoint("p1", "r1", "r_dev", 0.3)).rejects.toBeInstanceOf(ApiError);
    await expect(recorder(404, { code: "no_run", reason: "There is no run r1.", items: [] }).api.readPoint("p1", "r1", "r_dev", 0.25)).rejects.toBeInstanceOf(ApiError);
  });
});

