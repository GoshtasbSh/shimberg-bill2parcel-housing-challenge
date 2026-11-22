// Tests for FixtureSource (app/src/data/fixtureSource.ts) and the committed synthetic run fixtures in app/src/fixtures/synthetic/public/:
// every ok fixture passes the V09 validator (a fixture that fails it fails here), each non-ok variant has its fixture, the figma-only
// design run answers under the F1 harness run_hash in the Vite mode figma only, and laterField reads later-fields.json only there.
// Session F2 made them (WP3), written before the code.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { parseAnswers } from "../api/validate";

const DIR = join(__dirname, "..", "fixtures", "synthetic", "public");
const OK = "cafe".repeat(16);
const SUPERSEDED = "dead".repeat(16);
const REFUSED_SCHEMA = "beef".repeat(16);
const REFUSED_INVALID = "0bad".repeat(16);
const DESIGN = createHash("sha256").update("bill2parcel design fixture (not a run)").digest("hex");
const UNKNOWN = "1".repeat(64);

type RunFile = { _about: string; run_hash: string; superseded_by: string | null; answers: unknown };
const files = readdirSync(DIR).filter((f) => /^(figma-)?run\.[0-9a-f]{64}\.json$/.test(f));
const read = (f: string): RunFile => JSON.parse(readFileSync(join(DIR, f), "utf8"));

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("synthetic run fixtures", () => {
  it("one file per variant, named by its run_hash", () => {
    expect(files.sort()).toEqual([`figma-run.${DESIGN}.json`, `run.${REFUSED_INVALID}.json`, `run.${REFUSED_SCHEMA}.json`, `run.${OK}.json`, `run.${SUPERSEDED}.json`].sort());
    for (const f of files) expect(f).toContain(read(f).run_hash);
  });
  it.each(files.filter((f) => !f.includes(REFUSED_SCHEMA) && !f.includes(REFUSED_INVALID)))("%s passes the V09 validator", (f) => {
    const r = parseAnswers(read(f).answers);
    expect(r.ok ? "ok" : r.reason).toBe("ok");
  });
  it.each([REFUSED_SCHEMA, REFUSED_INVALID])("the refused fixture run.%s.json fails the V09 validator", (h) => {
    expect(parseAnswers(read(`run.${h}.json`).answers).ok).toBe(false);
  });
  it("every value is labelled synthetic and no file carries a design-fixture text", () => {
    for (const f of files) {
      const text = readFileSync(join(DIR, f), "utf8");
      expect(read(f)._about).toMatch(/synthetic/);
      for (const m of text.matchAll(/"(name|text|units_basis|scenario)": "([^"]*)"/g)) expect(m[2]).toMatch(/synthetic/);
    }
  });
});

describe("FixtureSource", () => {
  it("ok: shell, county, grid, run, methods, rules and ledger of the synthetic run, fixture true", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    const src = FixtureSource();
    const shell = await src.shell(OK);
    expect(shell.status).toBe("ok");
    if (shell.status !== "ok") throw new Error("narrowing");
    expect(shell.fixture).toBe(true);
    expect(shell.figure.state.every((f) => f.level === "state")).toBe(true);
    expect(shell.figure.places.map((p) => p.kind)).toEqual(["county", "county", "district"]);
    const county = await src.county(OK, "12001");
    expect(county.status === "ok" && county.figure.figures.every((f) => f.county_fips === "12001")).toBe(true);
    for (const r of [await src.grid(OK, "12001", 0), await src.run(OK), await src.methods(OK), await src.rules(OK), await src.ledger(OK)]) expect(r.status).toBe("ok");
  });
  it("a county or grid the run lacks is an empty ok unit, not an error", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    const r = await FixtureSource().county(OK, "12099");
    expect(r.status === "ok" && r.figure.figures).toEqual([]);
    const g = await FixtureSource().grid(OK, "12001", 9);
    expect(g.status === "ok" && g.figure.figures).toEqual([]);
  });
  it.each([REFUSED_SCHEMA, REFUSED_INVALID])("refused fixture %s gives refused for every Figure unit", async (h) => {
    const { FixtureSource } = await import("./fixtureSource");
    const src = FixtureSource();
    for (const r of [await src.shell(h), await src.county(h, "12001"), await src.grid(h, "12001", 0)]) expect(r).toMatchObject({ status: "refused", run_hash: h });
    expect(await src.shell(REFUSED_SCHEMA)).toMatchObject({ schema_version: "2.0.0" });
  });
  it("unknown: a well-formed run not in the fixtures links to the latest synthetic run of the bill", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    expect(await FixtureSource().shell(UNKNOWN)).toEqual({ status: "unknown_run", unknown_run: true, latest_run_of_bill: OK });
  });
  it("unknown: a malformed run_hash makes no load and still links to the latest run", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    const loads: string[] = [];
    const src = FixtureSource({ onLoad: (h) => loads.push(h) });
    expect(await src.shell("design")).toEqual({ status: "unknown_run", unknown_run: true, latest_run_of_bill: OK });
    await src.shell(OK);
    expect(loads).toEqual([OK]);
  });
  it("superseded: read-only, by the newer synthetic run", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    expect(await FixtureSource().shell(SUPERSEDED)).toMatchObject({ status: "superseded", by: OK, fixture: true });
  });
  it("the design run hash is unknown outside the Vite mode figma", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    expect((await FixtureSource().shell(DESIGN)).status).toBe("unknown_run");
  });
  it("the design run hash (F1 harness, routes.json <run_hash>) answers in the Vite mode figma", async () => {
    vi.stubEnv("MODE", "figma");
    const { FixtureSource } = await import("./fixtureSource");
    const r = await FixtureSource().shell(DESIGN);
    expect(r).toMatchObject({ status: "ok", fixture: true });
  });
  it("laterField is undefined outside the Vite mode figma", async () => {
    const { FixtureSource } = await import("./fixtureSource");
    expect(FixtureSource().laterField("run_id")).toBeUndefined();
  });
  it("laterField reads later-fields.json in the Vite mode figma (skips on a clean checkout)", async (ctx) => {
    vi.stubEnv("MODE", "figma");
    const { laterField } = await import("../fixtures/laterField");
    const { FixtureSource } = await import("./fixtureSource");
    const want = laterField("run_id", "d7");
    if (want === undefined) ctx.skip(); // no design pack: pnpm fixtures:design has not run
    expect(FixtureSource().laterField("run_id", "d7")).toBe(want);
  });
});

describe("later fields (RUNBOOK-v3 F2: typed apart from the V09 Figure)", () => {
  const schema = JSON.parse(readFileSync(join(__dirname, "..", "..", "..", "docs", "schemas", "figure.v1.json"), "utf8"));
  const figureKeys = new Set<string>(Object.values(schema.$defs as Record<string, { properties?: object }>).flatMap((d) => Object.keys(d.properties ?? {})));
  const owners: Record<string, string> = JSON.parse(readFileSync(join(__dirname, "..", "fixtures", "later-owners.json"), "utf8"));
  const OWNERS = new Set(["F2", "F5", "V28", "V28b", "V29", "V30", "V33"]);
  it("no owned later key is already a figure.v1.json key, and every owner is a known session", () => {
    for (const [k, o] of Object.entries(owners).filter(([k]) => k !== "_about")) {
      expect(figureKeys.has(k), k).toBe(false);
      expect(OWNERS.has(o), `${k}: ${o}`).toBe(true);
    }
  });
  it("every key of the generated later-field file has an owner and is not in figure.v1.json (skips on a clean checkout)", (ctx) => {
    let entries: Array<{ key: string; owner: string }>;
    try {
      entries = JSON.parse(readFileSync(join(__dirname, "..", "fixtures", "design-v2", "later-fields.json"), "utf8"));
    } catch {
      return ctx.skip(); // no design pack: pnpm fixtures:design has not run
    }
    for (const e of entries) {
      expect(figureKeys.has(e.key), e.key).toBe(false);
      expect(owners[e.key], e.key).toBe(e.owner);
    }
  });
});
