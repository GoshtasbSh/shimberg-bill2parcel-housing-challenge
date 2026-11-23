// The app reads the lever point schema the engine writes (lead 2026-11-23); the design fixture script writes the same one.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LEVER_POINT_SCHEMA } from "./leverPoint";

const repo = join(__dirname, "..", "..", "..");

describe("lever point schema", () => {
  it("equals engine/b2p/levers.py POINT_SCHEMA", () => {
    const py = readFileSync(join(repo, "engine", "b2p", "levers.py"), "utf8");
    expect(py.match(/^POINT_SCHEMA = "([^"]+)"$/m)?.[1]).toBe(LEVER_POINT_SCHEMA);
  });
  it("is the one the design fixture script writes", () => {
    const mjs = readFileSync(join(repo, "app", "scripts", "workbench-fixtures.mjs"), "utf8");
    expect([...mjs.matchAll(/"b2p\.lever_point\/\d+"/g)].map((m) => m[0])).toEqual([`"${LEVER_POINT_SCHEMA}"`]);
  });
});
