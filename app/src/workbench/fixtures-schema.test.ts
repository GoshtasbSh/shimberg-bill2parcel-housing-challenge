// Validates every workbench fixture response against the OpenAPI response schema of its endpoint and status (app/src/api/openapi.json,
// copied by `make types`). Object schemas without their own additionalProperties are closed (additionalProperties: false), so a fixture
// can never carry an invented field; declared maps keep theirs. Session F5 made it (WP1). Runs on the design fixture (skips with a notice
// when app/src/fixtures/design-v2/workbench/ is absent) and always on the committed synthetic set app/src/fixtures/synthetic/workbench/.
// WP2 moved the validator to openapiCheck.ts and added the W3 frames.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { closeObjects, fixtureErrors } from "./openapiCheck";

const SRC = join(__dirname, "..");
const DESIGN = join(SRC, "fixtures", "design-v2", "workbench");
const SYNTH = join(SRC, "fixtures", "synthetic", "workbench");
/** The F5 frames whose fixtures must hold responses (WP1: w1, w2, w2b, m8; WP2: w3, w3c, w3d, w3e; WP3: w5, w6 and w6-rerunning,
 *  the last only as the source of the pending state, since F6 owns that frame). */
export const F5_FRAMES = ["w1", "w2", "w2b", "m8", "w3", "w3c", "w3d", "w3e", "w5", "w6", "w6-rerunning"];

type Fx = { frame?: string; workbench?: { responses?: Record<string, unknown> }; responses?: Record<string, unknown> };
const read = (dir: string, f: string): Fx => JSON.parse(readFileSync(join(dir, f), "utf8")) as Fx;

describe("workbench fixture schema validator", () => {
  it("closes object schemas and keeps declared maps", () => {
    const s = closeObjects({ type: "object", properties: { a: { type: "object", additionalProperties: { type: "integer" } }, b: { properties: {} } } }) as Record<string, Record<string, Record<string, unknown>>>;
    expect(s.additionalProperties).toBe(false);
    expect(s.properties.a.additionalProperties).toEqual({ type: "integer" });
    expect(s.properties.b.additionalProperties).toBe(false);
  });
  it("refuses an invented field, a wrong status and an endpoint with no schema", () => {
    expect(fixtureErrors({ "GET /api/jobs/{job_id} 200": { id: "x", kind: "compile", project_id: null, state: "done", submitted_at: "2026-01-01T00:00:00Z", percent: 5 } })).toEqual([
      "GET /api/jobs/{job_id} 200: / must NOT have additional properties (percent)",
    ]);
    expect(fixtureErrors({ "GET /api/jobs/{job_id} 201": {} })[0]).toMatch(/no response schema/);
    expect(fixtureErrors({ "GET /api/nowhere 200": {} })[0]).toMatch(/no response schema/);
  });
  it("F6: an exact-path key (one saved lever point per level) is checked against its path template's schema", () => {
    expect(fixtureErrors({ "GET /api/jobs/j1 200": { id: "x", kind: "compile", project_id: null, state: "done", submitted_at: "2026-01-01T00:00:00Z", percent: 5 } })).toEqual([
      "GET /api/jobs/j1 200: / must NOT have additional properties (percent)",
    ]);
    expect(fixtureErrors({ "GET /api/projects/design/runs/0418/points/a/1 200": { schema: "b2p.lever_point/2" } })).toEqual([]);
  });
  it("accepts an ApiError body for a 409", () => {
    expect(fixtureErrors({ "POST /api/projects/{project_id}/compile 409": { code: "no_model", reason: "r", items: [] } })).toEqual([]);
  });
});

describe("synthetic workbench fixtures (committed, CI)", () => {
  const files = existsSync(SYNTH) ? readdirSync(SYNTH).filter((f) => f.endsWith(".json")) : [];
  it("exist", () => expect(files.length).toBeGreaterThan(0));
  it("include the WP2 review sample: a draft, committed versions, PATCH and commit replies (success and refusals)", () => {
    const keys = Object.keys(read(SYNTH, "review.json").responses ?? {});
    for (const k of ["GET /api/projects/{project_id}/draft 200", "GET /api/projects/{project_id}/rules 200", "PATCH /api/projects/{project_id}/draft/rules/{rule_id} 200", "PATCH /api/projects/{project_id}/draft/rules/{rule_id} 409", "PATCH /api/projects/{project_id}/draft/rules/{rule_id} 422", "POST /api/projects/{project_id}/rules/commit 201", "POST /api/projects/{project_id}/rules/commit 409"]) expect(keys).toContain(k);
  });
  it("include the WP3 run sample: W5 readiness and run start (202 and refusals), W6 run, counties, funnel and the input check", () => {
    const keys = Object.keys(read(SYNTH, "run.json").responses ?? {});
    for (const k of ["GET /api/layers/removed 200", "POST /api/projects/{project_id}/runs 202", "POST /api/projects/{project_id}/runs 409", "POST /api/projects/{project_id}/runs 400", "GET /api/jobs/{job_id} 200", "GET /api/projects/{project_id}/runs/{run_id} 200", "GET /api/projects/{project_id}/runs/{run_id}/counties 200", "GET /api/projects/{project_id}/runs/{run_id}/funnel 200", "GET /api/projects/{project_id}/runs/{run_id}/funnel 400", "GET /api/projects/{project_id}/runs/{run_id}/check 200"]) expect(keys).toContain(k);
  });
  for (const f of files) {
    it(`${f} matches the OpenAPI response schemas`, () => {
      const fx = read(SYNTH, f);
      expect(JSON.stringify(fx)).toMatch(/synthetic/);
      expect(fixtureErrors(fx.responses ?? {})).toEqual([]);
    });
  }
});

describe("design workbench fixtures (local, design pack)", () => {
  const present = existsSync(DESIGN);
  it("are present, or skipped with a notice", (ctx) => {
    if (!present) ctx.skip(); // clean checkout: app/src/fixtures/design-v2/workbench/ absent (pnpm fixtures:design makes it)
    expect(present).toBe(true);
  });
  for (const slug of F5_FRAMES) {
    it(`${slug} holds API responses that match the OpenAPI response schemas`, (ctx) => {
      if (!present) ctx.skip();
      const file = `${slug}.json`;
      expect(existsSync(join(DESIGN, file)), `${file} missing; run pnpm fixtures:design`).toBe(true);
      const responses = read(DESIGN, file).workbench?.responses;
      expect(responses, `${file} has no workbench.responses`).toBeTruthy();
      expect(Object.keys(responses ?? {}).length).toBeGreaterThan(0);
      expect(fixtureErrors(responses ?? {})).toEqual([]);
    });
  }
  it("every other workbench fixture with responses validates too", (ctx) => {
    if (!present) ctx.skip();
    const errs = readdirSync(DESIGN)
      .filter((f) => f.endsWith(".json") && !F5_FRAMES.includes(f.replace(/\.json$/, "")))
      .flatMap((f) => fixtureErrors(read(DESIGN, f).workbench?.responses ?? {}).map((e) => `${f}: ${e}`));
    expect(errs).toEqual([]);
  });
});
