// Tests for createSource (app/src/data/source.ts): the ARCH-4 run_hash check runs before any load, every Figure passes the V09 validator,
// and each loader answer maps to exactly one result variant. Session F2 made them (WP3), written before the code.
import { describe, expect, expectTypeOf, it, vi } from "vitest";
import answers from "../gate/fixtures/answers.valid.synthetic.json";
import { HEX64_SOURCE } from "./hex64.testutil";
import { createSource, isRunHash, RUN_HASH, type RawUnit, type Result, type ShellUnit, type UnitLoader, type UnitRequest } from "./source";

const H = answers.run_hash;
const shellData = (over: Record<string, unknown> = {}) => ({
  run_hash: H,
  schema_version: answers.schema_version,
  methods_ref: answers.methods_ref,
  figures: answers.figures.filter((f) => f.level === "state"),
  places: [{ kind: "county", name: "Example County A (synthetic)", fips: "12001" }],
  ...over,
});

function loader(answer: (h: string, r: UnitRequest) => RawUnit): UnitLoader & { load: ReturnType<typeof vi.fn> } {
  return { load: vi.fn(async (h: string, r: UnitRequest) => answer(h, r)), laterField: () => undefined, latestKnown: () => null };
}
const found = (data: unknown, superseded_by: string | null = null): RawUnit => ({ found: true, data, fixture: true, superseded_by });

describe("run_hash check (ARCH-4)", () => {
  it("uses the same pattern as the V09 validator", () => {
    expect(RUN_HASH.source).toBe(HEX64_SOURCE);
    expect(isRunHash("a".repeat(64))).toBe(true);
    expect(isRunHash("A".repeat(64))).toBe(false);
    expect(isRunHash("a".repeat(63))).toBe(false);
  });
  it.each(["", "design", "A".repeat(64), "a".repeat(65), "../etc/passwd", `${"a".repeat(63)}g`])("a bad run_hash %j gives unknown_run and makes no load", async (bad) => {
    const l = loader(() => found(shellData()));
    const src = createSource(l);
    for (const call of [() => src.shell(bad), () => src.county(bad, "12001"), () => src.grid(bad, "12001", 0), () => src.run(bad), () => src.rules(bad), () => src.ledger(bad), () => src.methods(bad)]) {
      const r = await call();
      expect(r.status).toBe("unknown_run");
    }
    expect(l.load).not.toHaveBeenCalled();
  });
});

describe("result variants", () => {
  it("ok: a valid shell passes the validator and carries fixture", async () => {
    const r = await createSource(loader(() => found(shellData()))).shell(H);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expectTypeOf(r.figure).toEqualTypeOf<ShellUnit>();
    expect(r.ok).toBe(true);
    expect(r.fixture).toBe(true);
    expect(r.figure.state).toHaveLength(1);
    expect(r.figure.places[0]).toEqual({ kind: "county", name: "Example County A (synthetic)", fips: "12001" });
  });
  it("loads one unit per call, with the route run_hash first", async () => {
    const l = loader(() => ({ found: false, latest_run_of_bill: null }));
    const src = createSource(l);
    await src.county(H, "12003");
    await src.grid(H, "12003", 2);
    expect(l.load.mock.calls).toEqual([
      [H, { unit: "county", fips: "12003" }],
      [H, { unit: "grid", fips: "12003", grid_index: 2 }],
    ]);
  });
  it("refused: schema 2.0.0 is refused and names the schema_version and run_hash", async () => {
    const figures = shellData().figures.map((f) => ({ ...f, schema_version: "2.0.0" }));
    const r = await createSource(loader(() => found(shellData({ figures })))).shell(H);
    expect(r).toEqual({ status: "refused", refused: true, schema_version: "2.0.0", run_hash: H });
  });
  // Session V27 (checker S1, S2): the unit head's own schema_version is checked, apart from each Figure's.
  it("refused: a unit head with no schema_version, or one that is not major.minor.patch, names no schema_version", async () => {
    for (const schema_version of [undefined, "", "1.0", "v1.0.0", 1]) {
      const r = await createSource(loader(() => found(shellData({ schema_version })))).shell(H);
      expect(r).toEqual({ status: "refused", refused: true, schema_version: null, run_hash: H });
    }
  });
  it("refused: a unit head of an unknown major (99.0.0, 2.0.0, 0.9.0) is refused even when every Figure passes", async () => {
    for (const schema_version of ["99.0.0", "2.0.0", "0.9.0"]) {
      const r = await createSource(loader(() => found(shellData({ schema_version })))).shell(H);
      expect(r).toEqual({ status: "refused", refused: true, schema_version, run_hash: H });
      const unit = { run_hash: H, schema_version, methods_ref: answers.methods_ref, county_fips: "12001", figures: [] };
      expect((await createSource(loader(() => found(unit))).county(H, "12001")).status).toBe("refused");
    }
  });
  it("ok: a unit head of the known major with another minor or patch (1.9.3) passes", async () => {
    expect((await createSource(loader(() => found(shellData({ schema_version: "1.9.3" })))).shell(H)).status).toBe("ok");
  });
  it("refused: a Figure missing coverage_tier is refused", async () => {
    const figures = shellData().figures.map(({ coverage_tier: _drop, ...f }) => f);
    expect((await createSource(loader(() => found(shellData({ figures })))).shell(H)).status).toBe("refused");
  });
  it("refused: a Figure of another run, a county Figure in the shell, or a bad place is refused", async () => {
    const other = shellData().figures.map((f) => ({ ...f, run_hash: "b".repeat(64) }));
    const county = answers.figures.filter((f) => f.level === "county");
    for (const data of [shellData({ figures: other }), shellData({ figures: county }), shellData({ places: [{ kind: "county", name: "x", fips: "1" }] }), shellData({ run_hash: "b".repeat(64) }), null]) {
      expect((await createSource(loader(() => found(data))).shell(H)).status).toBe("refused");
    }
  });
  it("county: only Figures of the asked county pass", async () => {
    const figs = answers.figures.filter((f) => f.level === "county");
    const unit = { run_hash: H, schema_version: "1.0.0", methods_ref: answers.methods_ref, county_fips: "12001" };
    const ok = await createSource(loader(() => found({ ...unit, figures: figs.filter((f) => f.county_fips === "12001") }))).county(H, "12001");
    expect(ok.status).toBe("ok");
    const mixed = await createSource(loader(() => found({ ...unit, figures: figs }))).county(H, "12001");
    expect(mixed.status).toBe("refused");
  });
  it("unknown_run: a well-formed run_hash not in the workspace names the latest run of the bill", async () => {
    const r = await createSource(loader(() => ({ found: false, latest_run_of_bill: H }))).shell("b".repeat(64));
    expect(r).toEqual({ status: "unknown_run", unknown_run: true, latest_run_of_bill: H });
  });
  it("superseded: read-only result names the newer run and keeps the validated figure", async () => {
    const r = await createSource(loader(() => found(shellData(), "b".repeat(64)))).shell(H);
    expect(r.status).toBe("superseded");
    if (r.status !== "superseded") throw new Error("narrowing");
    expect(r.by).toBe("b".repeat(64));
    expect(r.figure.state).toHaveLength(1);
  });
  it("superseded with a malformed newer run is refused, never linked", async () => {
    expect((await createSource(loader(() => found(shellData(), "not a hash"))).shell(H)).status).toBe("refused");
  });
  it("run, methods, rules and ledger check their shape", async () => {
    const run = { run_hash: H, run_id: "synthetic-run", lock_sha: "5e".repeat(32), seed: 0, engine_version: "0.0.0-synthetic" };
    expect((await createSource(loader(() => found(run))).run(H)).status).toBe("ok");
    expect((await createSource(loader(() => found({ ...run, seed: "x" }))).run(H)).status).toBe("refused");
    // Session F7 (Q2): the run's own analyses list (run manifest "analyses", id@semver); absent in an older run.json reads as none.
    const withA = await createSource(loader(() => found({ ...run, analyses: ["tornado_oat@1.0.0"] }))).run(H);
    expect(withA.status === "ok" && withA.figure.analyses).toEqual(["tornado_oat@1.0.0"]);
    const none = await createSource(loader(() => found(run))).run(H);
    expect(none.status === "ok" && none.figure.analyses).toEqual([]);
    for (const bad of [["tornado_oat"], [1], "tornado_oat@1.0.0"]) expect((await createSource(loader(() => found({ ...run, analyses: bad }))).run(H)).status).toBe("refused");
    const methods = { run_hash: H, methods_ref: answers.methods_ref, methods: answers.methods };
    expect((await createSource(loader(() => found(methods))).methods(H)).status).toBe("ok");
    expect((await createSource(loader(() => found({ ...methods, methods: { a: 1 } }))).methods(H)).status).toBe("refused");
    expect((await createSource(loader(() => found({ run_hash: H, rules: [{ id: "r" }] }))).rules(H)).status).toBe("ok");
    expect((await createSource(loader(() => found({ run_hash: H, entries: ["x"] }))).ledger(H)).status).toBe("refused");
  });
  it("the result type narrows on each literal discriminant", () => {
    type R = Result<ShellUnit>;
    expectTypeOf<Extract<R, { status: "refused" }>>().toHaveProperty("schema_version");
    expectTypeOf<Extract<R, { unknown_run: true }>>().toHaveProperty("latest_run_of_bill");
    expectTypeOf<Extract<R, { superseded: true }>["figure"]>().toEqualTypeOf<ShellUnit>();
    expectTypeOf<Extract<R, { ok: true }>["fixture"]>().toEqualTypeOf<boolean>();
  });
});

// Session V27 (lead item a, D-3.16 e): the beta_sweep unit. The loader gives { run_hash, rows } with the engine's BetaSweepRow list
// (b2p.manifests, beta_sweep.json); the state rows become the chart's BetaSweep, point 0 first. Planted test rows only.
const NOTE = "beta not identified";
const row = (scenario: string, beta: number, median: number | null, over: Record<string, unknown> = {}) => ({
  scenario, level: "state", county_fips: null, beta, median, p10: median, p90: median, note: NOTE,
  label: "estimate: alpha refitted per draw at each sweep beta", no_estimate_reason: median === null ? "refused county" : null, ...over,
});
const ROWS = [
  row("bill1", 0, 10), row("bill2", 0, 20), row("bill1", 0.04, 30), row("bill2", 0.04, 25),
  row("bill1", 0.08, 40, { level: "county", county_fips: "12001" }), row("bill1", 0.08, 50), row("bill2", 0.08, null),
];

describe("absent units (lead fix 2 after 7c9c6ea)", () => {
  it("a loader's absent unit is refused with absent: true and is never parsed", async () => {
    const r = await createSource(loader(() => ({ found: true, data: { run_hash: H, rows: ROWS }, fixture: false, superseded_by: null, absent: true }))).sweep(H);
    expect(r).toEqual({ status: "refused", refused: true, schema_version: null, run_hash: H, absent: true });
  });
  it("a unit that fails its check is refused without absent", async () => {
    const r = await createSource(loader(() => found(null))).sweep(H);
    expect(r.status === "refused" && r.absent).toBeFalsy();
  });
});

describe("beta sweep unit (V27, D-3.16 e)", () => {
  it("state rows become the BetaSweep: points by beta from 0, medians by scenario, cap = the top beta, rule = the label", async () => {
    const l = loader(() => found({ run_hash: H, rows: ROWS }));
    const r = await createSource(l).sweep(H);
    expect(l.load.mock.calls).toEqual([[H, { unit: "sweep" }]]);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expect(r.figure.run_hash).toBe(H);
    expect(r.figure.sweep).toEqual({
      rule: "estimate: alpha refitted per draw at each sweep beta",
      betaCap: 0.08,
      planted: false,
      points: [
        { label: "beta 0 (no builder response)", beta: 0, medians: { bill1: 10, bill2: 20 } },
        { label: "beta 0.04", beta: 0.04, medians: { bill1: 30, bill2: 25 } },
        { label: "beta 0.08", beta: 0.08, medians: { bill1: 50, bill2: null } },
      ],
    });
  });
  it("a planted label marks the sweep planted", async () => {
    const rows = ROWS.map((x) => ({ ...x, label: "planted beta sweep: never real" }));
    const r = await createSource(loader(() => found({ run_hash: H, rows }))).sweep(H);
    expect(r.status === "ok" && r.figure.sweep.planted).toBe(true);
  });
  it.each([
    ["another run", { run_hash: "b".repeat(64), rows: ROWS }],
    ["no rows", { run_hash: H, rows: [] }],
    ["no state rows", { run_hash: H, rows: ROWS.filter((x) => x.level !== "state") }],
    ["no beta 0", { run_hash: H, rows: ROWS.filter((x) => x.beta !== 0) }],
    ["a negative beta", { run_hash: H, rows: [...ROWS, row("bill3", -1, 1)] }],
    ["a text median", { run_hash: H, rows: [...ROWS, row("bill3", 0, "9" as unknown as number)] }],
    ["a twice-given point", { run_hash: H, rows: [...ROWS, row("bill1", 0, 11)] }],
    ["two labels", { run_hash: H, rows: [...ROWS, row("bill3", 0, 1, { label: "other" })] }],
    ["a row that is not an object", { run_hash: H, rows: [...ROWS, "x"] }],
    ["no unit", null],
  ])("refused: %s", async (_name, data) => {
    expect((await createSource(loader(() => found(data))).sweep(H)).status).toBe("refused");
  });
  it("a malformed run_hash makes no load", async () => {
    const l = loader(() => found({ run_hash: H, rows: ROWS }));
    expect((await createSource(l).sweep("design")).status).toBe("unknown_run");
    expect(l.load).not.toHaveBeenCalled();
  });
});

describe("validator stays lazy (ARCH-18 first-route budget)", () => {
  it("source.ts never imports api/validate statically", async () => {
    const { readFileSync } = await import("node:fs");
    const text = readFileSync(`${__dirname}/source.ts`, "utf8");
    expect(text).not.toMatch(/^import[^;]*from\s+["']\.\.\/api\/validate["']/m);
    expect(text).toMatch(/import\(["']\.\.\/api\/validate["']\)/);
  });
});
