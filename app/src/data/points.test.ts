// Tests for the exact pre-computed point units of the judged static site (V27, after WP1c; D-4.12): the static adapter reads levers.json,
// levers/<lever>/<level>.json, clauses.json and clauses/<rule>/<level>.json as `make publish` lists them (engine/b2p/publish.py
// _lever_files, _clause_files), checks each against publish.json's sha, and the units refuse a point of another run, lever or level.
// Session V27 made them before the code; planted test data only (the synthetic answers).
import { createHash } from "node:crypto";
import { describe, expect, it, vi } from "vitest";
import answers from "../gate/fixtures/answers.valid.synthetic.json";
import { pyFloat } from "./points";
import { staticSource, type Fetcher } from "./staticSource";

const H = answers.run_hash;
const enc = (v: unknown): Uint8Array<ArrayBuffer> => new TextEncoder().encode(JSON.stringify(v));
const sha = (b: Uint8Array): string => createHash("sha256").update(b).digest("hex");
const LEVERS = { run_hash: H, note: "exact pre-computed points; other values need the workbench", levers: [{ lever: "fee_multiplier", levels: [0, 0.5, 1, 1.5, 2], default: 1 }] };
const point = (level: number, over: Record<string, unknown> = {}) => ({ schema: "b2p.lever_point/4", run_hash: H, lock_sha: null, levers_sha: "d".repeat(64), lever: "fee_multiplier", level, answers, adu: [], ...over });
// a whole answers file of another run (its figures agree with it), so only the point's own run_hash check refuses it (checker J10)
const other = { ...answers, run_hash: "b".repeat(64), figures: answers.figures.map((f) => ({ ...f, run_hash: "b".repeat(64) })) };
const CLAUSES = { run_hash: H, clauses: [{ rule_id: "fee-cut", field: "fee_share", default: 0.5, levels: [0.25, 0.75], affected: ["12001"] }] };
const amended = (level: number, over: Record<string, unknown> = {}) => ({ schema: "b2p.amended_figure/1", base_run_id: H, base_run_hash: H, scenario: "s", rule_id: "fee-cut",
  field: "fee_share", level, default: 0.5, rules_hash: "c".repeat(64), status: "edited", reviewer: "r", affected: ["12001"], reran: ["12001"], n_draws: 64,
  units_basis: "u", change_basis: "c", labels: ["planted, never real"], rows: [{ county_fips: "12001" }], ...over });

function site(files: Record<string, unknown>, listed: Record<string, string> = {}): Fetcher & ReturnType<typeof vi.fn> {
  const bytes = Object.fromEntries(Object.entries(files).map(([n, v]) => [n, enc(v)]));
  const shas = Object.fromEntries(Object.entries(bytes).map(([n, b]) => [n, sha(b)]));
  const all: Record<string, Uint8Array<ArrayBuffer>> = {
    "publish.json": enc({ site_version: 1, k: 5, runs: [{ project_id: "p", run_id: H, files: { ...shas, ...listed } }] }),
    "bills.json": enc({ bills: [{ project_id: "p", title: "t", label: "l", run_id: H }] }),
  };
  for (const [n, b] of Object.entries(bytes)) all[`runs/${H}/${n}`] = b;
  return vi.fn(async (path: string) => all[path] ?? null);
}

describe("pyFloat: the engine's repr(float) file names", () => {
  it.each([[0, "0.0"], [1, "1.0"], [2, "2.0"], [0.5, "0.5"], [0.25, "0.25"], [1.5, "1.5"], [-0.5, "-0.5"], [0.1, "0.1"]])("%s -> %s", (v, want) => {
    expect(pyFloat(v)).toBe(want);
  });
  it.each([1e-7, 1e16, Number.NaN, Number.POSITIVE_INFINITY])("refuses %s (no level name it could not match exactly)", (v) => {
    expect(pyFloat(v)).toBeNull();
  });
});

describe("lever units", () => {
  it("levers: the index with each lever's baked levels, default and the D-4.12 note", async () => {
    const r = await staticSource(site({ "levers.json": LEVERS })).points(H, { unit: "levers" });
    expect(r.status === "ok" && r.figure).toEqual(LEVERS);
  });
  it("leverPoint: the listed point file, its answers through the V09 validator", async () => {
    const f = site({ "levers.json": LEVERS, "levers/fee_multiplier/0.5.json": point(0.5) });
    const r = await staticSource(f).points(H, { unit: "lever_point", lever: "fee_multiplier", level: 0.5 });
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expect(r.figure.level).toBe(0.5);
    expect(r.figure.answers.figures.map((x) => x.median)).toEqual(answers.figures.map((x) => x.median));
    expect(f).toHaveBeenCalledWith(`runs/${H}/levers/fee_multiplier/0.5.json`);
  });
  it.each([
    ["another run", point(0.5, { run_hash: "b".repeat(64) })],
    ["another lever", point(0.5, { lever: "rent_scale" })],
    ["another level", point(1.5)],
    ["another schema (the V25 /1 point, before levers_sha)", point(0.5, { schema: "b2p.lever_point/1" })],
    ["answers of another run (checker J10)", point(0.5, { answers: other })],
    ["answers of an unknown major", point(0.5, { answers: { ...answers, schema_version: "9.0.0" } })],
  ])("leverPoint refuses %s", async (_n, body) => {
    expect((await staticSource(site({ "levers/fee_multiplier/0.5.json": body })).points(H, { unit: "lever_point", lever: "fee_multiplier", level: 0.5 })).status).toBe("refused");
  });
  it("leverPoint: an unlisted point, a lever id that is no slug or a level with no exact name fetches nothing", async () => {
    const f = site({ "levers.json": LEVERS });
    const src = staticSource(f);
    for (const [lever, level] of [["fee_multiplier", 0.75], ["../x", 0.5], ["fee_multiplier", 1e-9]] as const) {
      expect((await src.points(H, { unit: "lever_point", lever, level })).status).toBe("refused");
    }
    expect(f.mock.calls.map((c) => c[0]).filter((p: string) => p.includes("/levers/"))).toEqual([]);
  });
  it("an unlisted point or index is absent (not computed); a listed one that fails its check is refused, not absent (lead fix 2)", async () => {
    const src = staticSource(site({ "levers/fee_multiplier/0.5.json": point(0.5) }, { "levers/fee_multiplier/0.5.json": "0".repeat(64) }));
    const absent = await src.points(H, { unit: "levers" });
    expect(absent.status === "refused" && absent.absent).toBe(true);
    const bad = await src.points(H, { unit: "lever_point", lever: "fee_multiplier", level: 0.5 });
    expect(bad.status === "refused" && !bad.absent).toBe(true);
  });
  it("a tampered point (bytes not matching the listed sha) is refused", async () => {
    const f = site({ "levers/fee_multiplier/0.5.json": point(0.5) }, { "levers/fee_multiplier/0.5.json": "0".repeat(64) });
    expect((await staticSource(f).points(H, { unit: "lever_point", lever: "fee_multiplier", level: 0.5 })).status).toBe("refused");
  });
});

describe("clause units", () => {
  it("clauses: the index; clauseLevel: the listed amended Figure", async () => {
    const f = site({ "clauses.json": CLAUSES, "clauses/fee-cut/0.25.json": amended(0.25) });
    const src = staticSource(f);
    const idx = await src.points(H, { unit: "clauses" });
    expect(idx.status === "ok" && idx.figure).toEqual(CLAUSES);
    const lvl = await src.points(H, { unit: "clause_level", rule_id: "fee-cut", level: 0.25 });
    expect(lvl.status).toBe("ok");
    if (lvl.status !== "ok") throw new Error("narrowing");
    expect(lvl.figure.figure.rows).toEqual([{ county_fips: "12001" }]);
    expect(lvl.figure.figure.labels).toEqual(["planted, never real"]);
  });
  it.each([
    ["another base run", amended(0.25, { base_run_hash: "b".repeat(64) })],
    ["another rule", amended(0.25, { rule_id: "other" })],
    ["another level", amended(0.75)],
    ["another schema", amended(0.25, { schema: "x" })],
    ["no rows", amended(0.25, { rows: "x" })],
  ])("clauseLevel refuses %s", async (_n, body) => {
    expect((await staticSource(site({ "clauses/fee-cut/0.25.json": body })).points(H, { unit: "clause_level", rule_id: "fee-cut", level: 0.25 })).status).toBe("refused");
  });
  it.each([
    ["levers", { run_hash: H, note: "n", levers: [{ lever: "fee_multiplier", levels: ["1"], default: 1 }] }],
    ["levers", { run_hash: "b".repeat(64), note: "n", levers: [] }],
    ["clauses", { run_hash: H, clauses: [{ rule_id: "../x", field: "f", default: 1, levels: [1], affected: [] }] }],
  ] as const)("a malformed %s index is refused", async (unit, body) => {
    expect((await staticSource(site({ [`${unit}.json`]: body })).points(H, { unit })).status).toBe("refused");
  });
});
