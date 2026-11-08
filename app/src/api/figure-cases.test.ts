// Runs the shared invalid-Figure table (engine/tests/fixtures/figure-invalid-cases.json) through parseFigure and parseAnswers;
// the engine runs the same table against the pydantic Figure, so the app gate refuses every Figure the engine refuses.
// Session V09 made it (project-lead gate, 2026-11-08).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { parseAnswers, parseFigure } from "./validate";

type Case = { name: string; base: "county" | "state"; set: Record<string, unknown>; unset: string[] };
type Doc = { base: Record<"county" | "state", Record<string, unknown>>; cases: Case[] };
const DOC = JSON.parse(readFileSync(join(__dirname, "..", "..", "..", "engine", "tests", "fixtures", "figure-invalid-cases.json"), "utf8")) as Doc;
const METHODS = { option_rule: "synthetic@1" };

function build(c: Case): Record<string, unknown> {
  const f: Record<string, unknown> = { ...structuredClone(DOC.base[c.base]), ...structuredClone(c.set) };
  for (const k of c.unset) delete f[k];
  return f;
}
const answers = (f: Record<string, unknown>) => ({
  schema_version: "1.0.0",
  run_hash: f.run_hash,
  methods: METHODS,
  methods_ref: f.methods_ref,
  figures: [f],
});

describe("shared invalid-Figure table", () => {
  it.each(["county", "state"] as const)("the %s base Figure passes", (level) => {
    expect(parseFigure(structuredClone(DOC.base[level]))).toMatchObject({ ok: true });
  });
  it("has cases", () => expect(DOC.cases.length).toBeGreaterThan(20));
  it.each(DOC.cases.map((c) => [c.name, c] as const))("refuses %s as a Figure and inside an answers file", (_name, c) => {
    expect(parseFigure(build(c))).toMatchObject({ ok: false, refused: true });
    expect(parseAnswers(answers(build(c)))).toMatchObject({ ok: false, refused: true });
  });
});
