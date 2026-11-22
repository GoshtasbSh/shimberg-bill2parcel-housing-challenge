// The ARCH-17 bundle gate: a production build of the runtime validator (validate.ts plus validateFigure.gen.js) has no unresolved
// `ajv` import (the ajv runtime helper ucs2length is bundled), and its bytes stay within the value recorded in app/perf-budget.json,
// which ARCH-18 counts in the 90 KB first-route budget. Session V09 made it (WP2).
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import { ajvImports, buildValidator } from "../../scripts/ajv-bundle-gate.mjs";

const APP = join(__dirname, "..", "..");
const budget = JSON.parse(readFileSync(join(APP, "perf-budget.json"), "utf8"));
let built: Awaited<ReturnType<typeof buildValidator>>;

/** Measurement provenance (V30, lead decision 2026-11-16): the entry names a cloud machine or a local machine, and a local measurement
 *  also records the node, vite and zlib versions it was built with, so the bytes can be reproduced. */
type Measured = { machine?: unknown; tools?: Record<string, unknown> };
export function provenanceProblems(v: Measured): string[] {
  const machine = typeof v.machine === "string" ? v.machine : "";
  const kind = /^cloud machine\b/.test(machine) ? "cloud" : /^local machine\b/.test(machine) ? "local" : null;
  if (!kind) return [`machine must start with "cloud machine" or "local machine": ${JSON.stringify(v.machine)}`];
  if (kind === "local") return ["node", "vite", "zlib"].filter((k) => typeof v.tools?.[k] !== "string" || !v.tools[k]).map((k) => `local measurement without tools.${k}`);
  return [];
}

beforeAll(async () => {
  built = await buildValidator(mkdtempSync(join(tmpdir(), "b2p-validator-")));
}, 120_000);

describe("validator bundle gate (ARCH-17, ARCH-18 bytes)", () => {
  it("finds import specifiers of ajv and ignores ajv's own code strings", () => {
    expect(ajvImports(`import x from "ajv";import*as y from"ajv/dist/runtime/equal.js";const z=require("ajv/dist/runtime/ucs2length");import("ajv")`)).toHaveLength(4);
    expect(ajvImports("t.code=`require(\"ajv/dist/runtime/ucs2length\").default`;var s=\"from ajv\"")).toEqual([]);
  });
  it("the built validator has no ajv import and bundles the ucs2length helper", () => {
    expect(built.files.length).toBeGreaterThan(0);
    expect(ajvImports(built.text)).toEqual([]);
    expect(built.text).toMatch(/charCodeAt/);
    expect(built.text).toMatch(/parseAnswers/);
  });
  it("a measurement names its machine, and a local one its node, vite and zlib versions", () => {
    expect(provenanceProblems({ machine: "cloud machine, 2026-11-08" })).toEqual([]);
    expect(provenanceProblems({ machine: "local machine (bench Mac)", tools: { node: "v22", vite: "8", zlib: "1.3" } })).toEqual([]);
    expect(provenanceProblems({ machine: "local machine (bench Mac)", tools: { node: "v22" } })).toHaveLength(2);
    // The old wording passed the loose check only because it contains the words "cloud machine".
    expect(provenanceProblems({ machine: "re-measured on the bench Mac, not a cloud machine" })).toHaveLength(1);
  });
  it("its gzip bytes do not grow past the recorded measurement", () => {
    const v = budget.measured.validator;
    expect(provenanceProblems(v)).toEqual([]);
    expect(built.gzipBytes).toBeLessThanOrEqual(v.gzipBytes + 64);
    expect(built.gzipBytes).toBeLessThanOrEqual(budget.caps.firstRouteJsGzipBytes);
  });
});
