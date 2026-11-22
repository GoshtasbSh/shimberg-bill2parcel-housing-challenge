// Tests for `pnpm fixtures:design` (scripts/fixtures-design.mjs): copy/data tagging, the later-fields split and its failures.
// Every input here is a tiny hand-written strings folder in a temp dir with made-up text, so no Figma text is committed.
// Session F1 made it (WP3).
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const APP = join(__dirname, "..", "..");
const SCRIPT = join(APP, "scripts", "fixtures-design.mjs");
type Field = { key: string; field: string; value: string };
type Fixture = { frame: string; data: Field[]; copy_count: number };

function text(frame: string, path: string, characters: string) {
  return { key: `${frame}/${path}`, characters, visible: true };
}
function pack(frames: Record<string, Array<[string, string]>>): string {
  const dir = mkdtempSync(join(tmpdir(), "b2p-fx-"));
  const strings = join(dir, "strings");
  mkdirSync(strings);
  for (const [frame, texts] of Object.entries(frames)) {
    writeFileSync(join(strings, `${frame}.json`), JSON.stringify({ frame, theme: "light", texts: texts.map(([p, c]) => text(frame, p, c)) }));
  }
  return dir;
}
function run(dir: string, ...args: string[]) {
  const r = spawnSync(process.execPath, [SCRIPT, "--strings", join(dir, "strings"), "--out", join(dir, "out"), ...args], { encoding: "utf8" });
  return { code: r.status, out: `${r.stdout}${r.stderr}` };
}
const read = <T,>(p: string): T => JSON.parse(readFileSync(p, "utf8")) as T;

const SAMPLE: Record<string, Array<[string, string]>> = {
  d9: [
    ["Top[0]/Brand[0]", "Bill2Parcel"],
    ["Top[0]/Nav[0]", "Questions"],
    ["Body[0]/Title[0]", "1. The answer"],
    ["Body[0]/Legend[0]", "8 in 10 futures"],
    ["Body[0]/Run[0]", "run 0001"],
    ["Body[0]/Hash[0]", "run_hash 0a0a…b1b1"],
    ["Body[0]/Range[0]", "about 10 (1 to 20)"],
    ["Body[0]/County[0]", "Alachua County"],
    ["Body[0]/Date[0]", "Opened Sep 2099"],
    ["Body[0]/Clause quote[0]/Quote[0]", "“A made-up clause for the test”"],
    ["Body[0]/Sec[0]/Heading row[0]/What we could not check[0]", "What we could not check"],
    ["Body[0]/Sec[0]/Para[0]", "A made-up limit sentence for the test."],
    ["Body[0]/Next[0]", "Showing all rows"],
  ],
  w9: [["Main[0]/Title[0]", "Project tasks"], ["Main[0]/Count[0]", "12 rules"]],
};

describe("fixtures:design", () => {
  it("tags a text equal to a vocab.ts status label as copy, never data (V09, DC-19)", () => {
    const dir = pack({ d9: [["Body[0]/Stamp[0]", "Tier 1 · local rules"], ["Body[0]/Note[0]", "Tier 1 has 12 counties"]] });
    const r = run(dir, "--schema", "none");
    expect(r.code, r.out).toBe(0);
    const d9 = read<Fixture>(join(dir, "out", "d9.json"));
    expect(d9.data.map((f) => f.value)).toEqual(["Tier 1 has 12 counties"]);
    expect(d9.copy_count).toBe(1);
  });
  it("tags a bare field-name label (the D7/M12 text \"run_hash\") as copy, so app code naming the field is no leak (F2, lead ruling 2026-11-08)", () => {
    const dir = pack({ d9: [["Body[0]/Label[0]", "run_hash"], ["Body[0]/Hash[0]", "run_hash 0a0a…b1b1"]] });
    const r = run(dir, "--schema", "none");
    expect(r.code, r.out).toBe(0);
    const d9 = read<Fixture>(join(dir, "out", "d9.json"));
    expect(d9.data.map((f) => f.value)).toEqual(["run_hash 0a0a…b1b1"]);
    expect(d9.copy_count).toBe(1);
  });
  it("tags copy and data, writes public and workbench fixtures, and skips the split without figure.v1.json", () => {
    const dir = pack(SAMPLE);
    const r = run(dir, "--schema", "none");
    expect(r.code, r.out).toBe(0);
    expect(r.out).toContain("fixtures:design: figure.v1.json absent (V09 not merged); later-fields split skipped");
    const d9 = read<Fixture>(join(dir, "out", "d9.json"));
    const byText = Object.fromEntries(d9.data.map((f) => [f.value, f.field]));
    expect(byText).toMatchObject({
      "run 0001": "run_id",
      "run_hash 0a0a…b1b1": "run_hash",
      "about 10 (1 to 20)": "range",
      "Alachua County": "county",
      "Opened Sep 2099": "date",
      "“A made-up clause for the test”": "clause_text",
      "A made-up limit sentence for the test.": "cannot_say",
    });
    for (const copy of ["Bill2Parcel", "Questions", "1. The answer", "8 in 10 futures", "What we could not check", "Showing all rows"]) {
      expect(Object.keys(byText)).not.toContain(copy);
    }
    expect(d9.copy_count).toBe(6);
    expect(readdirSync(join(dir, "out", "workbench"))).toEqual(["w9.json"]);
    expect(read<Fixture>(join(dir, "out", "workbench", "w9.json")).data.map((f) => f.value)).toEqual(["12 rules"]);
    expect(read<unknown[]>(join(dir, "out", "later-fields.json"))).toEqual([]);
  });

  it("moves fields the schema lacks to later-fields.json with the owner from later-owners.json", () => {
    const dir = pack(SAMPLE);
    writeFileSync(join(dir, "schema.json"), JSON.stringify({ type: "object", properties: { run_id: { type: "string" }, county: { type: "object", properties: { range: {} } } } }));
    const owners = { _about: "test map", run_hash: "V28", date: "V28b", clause_text: "V29", cannot_say: "V30", number: "V33" };
    writeFileSync(join(dir, "owners.json"), JSON.stringify(owners));
    const r = run(dir, "--schema", join(dir, "schema.json"), "--owners", join(dir, "owners.json"));
    expect(r.code, r.out).toBe(0);
    const later = read<Array<{ frame: string; key: string; node: string; value: string; owner: string }>>(join(dir, "out", "later-fields.json"));
    expect(later).toContainEqual({ frame: "d9", key: "run_hash", node: "d9/Body[0]/Hash[0]", value: "run_hash 0a0a…b1b1", owner: "V28" });
    expect(later).toContainEqual({ frame: "w9", key: "number", node: "w9/Main[0]/Count[0]", value: "12 rules", owner: "V33" });
    expect(later.map((l) => l.key)).not.toContain("run_id");
    const d9 = read<Fixture>(join(dir, "out", "d9.json"));
    expect(d9.data.map((f) => f.field).sort()).toEqual(["county", "range", "run_id"]);
  });

  it("sends note specimen caveats and citation to the later-field reader without moving other frame values", () => {
    const caveat = "Example limitation for the test";
    const citation = "Cite: Example HB 1234, run 5678. run_hash 0a0a…b1b1";
    const texts: Array<[string, string]> = [
      ["Note[0]/Limits[0]/Heading[0]", "What this cannot tell you"],
      ["Note[0]/Limits[0]/Item[0]", caveat],
      ["Note[0]/Citation[0]/Text[0]", citation],
    ];
    const dir = pack({ d8: texts, m13: texts, d9: texts });
    const r = run(dir);
    expect(r.code, r.out).toBe(0);
    const entries = read<Array<{ frame: string; key: string; value: string }>>(join(dir, "out", "later-fields.json"));
    for (const frame of ["d8", "m13"]) {
      expect(entries.filter((entry) => entry.frame === frame)).toEqual([
        expect.objectContaining({ key: "note_caveat", value: caveat }),
        expect.objectContaining({ key: "note_citation", value: citation }),
      ]);
      expect(read<Fixture>(join(dir, "out", `${frame}.json`)).data.map((field) => field.value)).toEqual(["HB 1234", "run 5678"]);
    }
    expect(read<Fixture>(join(dir, "out", "d9.json")).data.map((field) => field.value)).toEqual([caveat, citation]);
  });

  it("fails when a later field has no owner", () => {
    const dir = pack(SAMPLE);
    writeFileSync(join(dir, "schema.json"), JSON.stringify({ properties: { run_id: {} } }));
    writeFileSync(join(dir, "owners.json"), JSON.stringify({ run_hash: "V28" }));
    const r = run(dir, "--schema", join(dir, "schema.json"), "--owners", join(dir, "owners.json"));
    expect(r.code).not.toBe(0);
    expect(r.out).toMatch(/no owner in .*owners\.json for: .*county/);
  });

  it("fails when an owner is not one of F2, F5, V28, V28b, V29, V30, V33", () => {
    const dir = pack(SAMPLE);
    writeFileSync(join(dir, "owners.json"), JSON.stringify({ county: "F7" }));
    const r = run(dir, "--schema", "none", "--owners", join(dir, "owners.json"));
    expect(r.code).not.toBe(0);
    expect(r.out).toMatch(/owner F7 .*not one of F2, F5, V28, V28b, V29, V30, V33/);
  });

  it("fails when a copy string appears in a data field", () => {
    const dir = pack({
      d9: [["Sec[0]/What we could not check[0]", "What we could not check"], ["Sec[0]/Para[0]", "Held fixed here"]],
      d8: [["Body[0]/Label[0]", "Held fixed here"]],
    });
    const r = run(dir, "--schema", "none");
    expect(r.code).not.toBe(0);
    expect(r.out).toMatch(/copy string .*Held fixed here.* appears in a data field/);
  });

  it("fails when a data value sits inside a copy string, so the dist grep can never be dodged", () => {
    const dir = pack({
      d9: [["Sec[0]/What we could not check[0]", "What we could not check"], ["Sec[0]/Para[0]", "Rents held fixed"]],
      d8: [["Body[0]/Label[0]", "Rents held fixed in every future"]],
    });
    const r = run(dir, "--schema", "none");
    expect(r.code).not.toBe(0);
    expect(r.out).toMatch(/data value "Rents held fixed" .* appears inside copy string/);
  });

  it("fails on an empty strings folder (the fixture must never be empty)", () => {
    const dir = pack({});
    expect(run(dir, "--schema", "none").code).not.toBe(0);
  });
});

describe("committed fixture files", () => {
  it("later-owners.json maps field keys only to an allowed owner", () => {
    const owners = read<Record<string, string>>(join(__dirname, "later-owners.json"));
    for (const [k, v] of Object.entries(owners)) {
      if (k.startsWith("_")) continue;
      expect(k).toMatch(/^[a-z][a-z0-9_.]*$/);
      expect(["F2", "F5", "V28", "V28b", "V29", "V30", "V33"]).toContain(v);
    }
  });
  it("synthetic fixtures are labelled synthetic in every value and carry no Figma keys", () => {
    const dir = join(__dirname, "synthetic");
    const files = readdirSync(dir).filter((f) => f.endsWith(".json"));
    expect(files.length).toBeGreaterThan(0);
    for (const f of files) {
      const fx = read<{ synthetic: boolean; fields: Array<{ field: string; value: string }> }>(join(dir, f));
      expect(fx.synthetic).toBe(true);
      expect(fx.fields.length).toBeGreaterThan(0);
      for (const fld of fx.fields) {
        expect(fld.value).toMatch(/synthetic/i);
        expect(fld.field).toMatch(/^[a-z][a-z0-9_.]*$/);
      }
    }
  });
});
