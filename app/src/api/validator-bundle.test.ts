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
  it("its gzip bytes do not grow past the recorded measurement", () => {
    const v = budget.measured.validator;
    expect(v.machine).toMatch(/cloud machine/);
    expect(built.gzipBytes).toBeLessThanOrEqual(v.gzipBytes + 64);
    expect(built.gzipBytes).toBeLessThanOrEqual(budget.caps.firstRouteJsGzipBytes);
  });
});
