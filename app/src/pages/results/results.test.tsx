// Unit tests of the Florida results pages (Session F3, WP1): the table rows built from county Figures, the client-side sort (every
// column, both directions, rows with no value last, each row keeps its own stamp), the tier counts, the "about" style, the results
// route registration (one lazy route, nothing new on "/"), and the copy rules (no em dash, no raw hex in the new files). Run 10: the phone
// sheet's why action is a keyboard button.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RESULTS } from "../../content/results";
import type { CountyFigure } from "../../api/figure";
import type { ShellUnit } from "../../data/source";
import { resultsRoutes } from "../../routes/public/results";
import { about, gateOf, mapClassOf, rowsOf, sortRows, tierCounts, type MapGate, type Row } from "./data";
import { Actions, frameOf } from "./parts";

const fig = (fips: string, tier: CountyFigure["coverage_tier"], median: number | null, p10: number | null = null, p90: number | null = null): CountyFigure =>
  ({ level: "county", county_fips: fips, coverage_tier: tier, median, p10, p90, side: null, backtest_pass: null, no_value_reason: median === null ? "excluded (ACSC)" : null }) as unknown as CountyFigure;

const shell = {
  run_hash: "a".repeat(64),
  schema_version: "1.0.0",
  methods_ref: "b".repeat(64),
  state: [],
  places: [
    { kind: "county", name: "Bay", fips: "12005" },
    { kind: "county", name: "Alachua", fips: "12001" },
    { kind: "county", name: "Monroe", fips: "12087" },
    { kind: "district", id: "d1", name: "District 1", county_fips: "12001" },
  ],
} as ShellUnit;

const rows: Row[] = rowsOf(shell, [fig("12005", "tier_3", 120, 20, 290), fig("12001", "tier_1", 410, 90, 820), fig("12087", "excluded", null)]);

describe("results rows", () => {
  it("names each row from the shell places and keeps the Figure fields", () => {
    expect(rows.map((r) => r.name)).toEqual(["Bay", "Alachua", "Monroe"]);
    expect(rows[1]).toMatchObject({ fips: "12001", tier: "tier_1", median: 410, p10: 90, p90: 820, noValue: null });
    expect(rows[2].noValue).toBe("excluded (ACSC)");
  });
  it("counts the coverage tiers", () => {
    expect(tierCounts(rows)).toEqual({ t1: 1, t2: 0, t3: 1, ex: 1 });
  });
  it("formats about numbers to two significant figures from 100 up", () => {
    expect(about(9412)).toBe("9,400");
    expect(about(17049)).toBe("17,000");
    expect(about(87)).toBe("87");
  });
});

describe("results map class (desk and phone share it)", () => {
  const withNc = rowsOf(shell, [fig("12005", "not_computed", null), fig("12001", "tier_1", 410, 90, 820), fig("12087", "excluded", null)]);
  it("draws a not-computed county and a county with no Figure as none, never as a tier", () => {
    const classOf = mapClassOf(withNc, gateOf(shell, null));
    expect(classOf("12005")).toBe("none");
    expect(classOf("12099")).toBe("none");
    expect(classOf("12001")).toBe("tier-1");
    expect(classOf("12087")).toBe("excluded");
  });
  it("is the only real-data class map: Desk.tsx and Phone.tsx keep no tier map of their own", () => {
    for (const f of ["Desk.tsx", "Phone.tsx"]) {
      const src = readFileSync(join(__dirname, f), "utf8");
      expect(src, f).not.toMatch(/TIER_CLASS/);
      expect(src, f).toMatch(/gate = gateOf\(/);
      expect(src, f).toMatch(/mapClassOf\(rows, gate\)/);
    }
  });
});

describe("ARCH-20 map gate (V29 WP1b): tier map first, outcome colour only after the pooled gate and only where backtest_pass is true", () => {
  const cf = (fips: string, tier: CountyFigure["coverage_tier"], median: number | null, pass: boolean | null, res: number | null = 1000): CountyFigure =>
    ({ ...fig(fips, tier, median, median, median), backtest_pass: pass, residential_parcels: res, stamp_scope: "difference" }) as unknown as CountyFigure;
  const many = ["12001", "12003", "12005", "12007", "12009", "12011"];
  const figs = [cf("12001", "tier_1", 9, true), cf("12003", "tier_2", -6, true), cf("12005", "tier_3", 0, true), cf("12007", "tier_1", 5, null), cf("12009", "excluded", null, true), cf("12011", "tier_2", 3, true)];
  const shellAll = { ...shell, places: many.map((fips) => ({ kind: "county", name: fips, fips })) } as ShellUnit;
  const rs = rowsOf(shellAll, figs);
  const gate = (pooled: boolean): MapGate => ({ pooled, key: { lockSha: "c".repeat(64), engineVersion: "2.0.0", metric: "homes_difference" }, scope: "difference" });
  it("carries residential_parcels and the proxy flag onto the rows", () => {
    expect(rs[0]).toMatchObject({ residential: 1000, proxy: null });
  });
  it("before the pooled gate passes, every county keeps its tier class (the tier map)", () => {
    const c = mapClassOf(rs, gate(false));
    expect(many.map(c)).toEqual(["tier-1", "tier-2", "tier-3", "tier-1", "excluded", "tier-2"]);
    expect(c("12099")).toBe("none");
  });
  it("after the gate, passed counties get signed classes; a not-passed county never gets a ramp fill", () => {
    const c = mapClassOf(rs, gate(true));
    expect(c("12001")).toMatch(/^gain-[123]$/);
    expect(c("12003")).toMatch(/^loss-[123]$/);
    expect(c("12005")).toBe("zero");
    expect(c("12007")).toBe("not-passed");
    expect(c("12009")).toBe("excluded");
    expect(c("12099")).toBe("none");
  });
  it("the county map styles every class mapClassOf can return, the seven sequential classes included", () => {
    const css = readFileSync(join(__dirname, "CountyMap.tsx"), "utf8");
    for (const c of ["tier-1", "tier-2", "tier-3", "excluded", "gain-1", "gain-2", "gain-3", "zero", "loss-1", "loss-2", "loss-3", "not-passed", "none", ...[1, 2, 3, 4, 5, 6, 7].map((i) => `seq-${i}`)])
      expect(css, c).toContain(`.rs-c.${c}{`);
  });
  it("the gate reads the headline Figure's pooled_gate_passed and stamp_scope and the run's lock sha and engine version", () => {
    const head = { level: "state", side: null, source_status: "simulated", pooled_gate_passed: false, stamp_scope: "difference" };
    const g = gateOf({ ...shell, state: [head] } as unknown as ShellUnit, { run_hash: "a".repeat(64), run_id: "r", lock_sha: "d".repeat(64), seed: 1, engine_version: "2.1.0", analyses: [] });
    expect(g).toEqual({ pooled: false, key: { lockSha: "d".repeat(64), engineVersion: "2.1.0", metric: "homes_difference" }, scope: "difference" });
    expect(gateOf({ ...shell, state: [] } as unknown as ShellUnit, null).pooled).toBe(false);
  });
});

describe("results sort", () => {
  const names = (rs: Row[]) => rs.map((r) => r.name);
  it("sorts by county name both ways", () => {
    expect(names(sortRows(rows, { key: "county", dir: "ascending" }))).toEqual(["Alachua", "Bay", "Monroe"]);
    expect(names(sortRows(rows, { key: "county", dir: "descending" }))).toEqual(["Monroe", "Bay", "Alachua"]);
  });
  it("sorts by tier order", () => {
    expect(names(sortRows(rows, { key: "tier", dir: "ascending" }))).toEqual(["Alachua", "Bay", "Monroe"]);
    expect(names(sortRows(rows, { key: "tier", dir: "descending" }))).toEqual(["Monroe", "Bay", "Alachua"]);
  });
  it("sorts by the median change with rows that have no value last in both directions", () => {
    expect(names(sortRows(rows, { key: "change", dir: "ascending" }))).toEqual(["Bay", "Alachua", "Monroe"]);
    expect(names(sortRows(rows, { key: "change", dir: "descending" }))).toEqual(["Alachua", "Bay", "Monroe"]);
  });
  it("keeps every row whole (its own tier, values and fips) after sorting", () => {
    const sorted = sortRows(rows, { key: "change", dir: "descending" });
    for (const r of sorted) expect(r).toBe(rows.find((x) => x.fips === r.fips));
  });
  it("keeps county order on ties (backtest is not computed for all rows)", () => {
    expect(names(sortRows(rows, { key: "backtest", dir: "ascending" }))).toEqual(["Bay", "Alachua", "Monroe"]);
  });
});

describe("results route", () => {
  it("registers /fl/:bill/:run once, as a lazy chunk (no route on /); WP3 adds /fl/:bill/:run/why, also lazy", () => {
    expect(resultsRoutes.map((r) => r.path)).toEqual(["/fl/:bill/:run", "/fl/:bill/:run/why"]);
    const src = readFileSync(join(__dirname, "..", "..", "routes", "public", "results.tsx"), "utf8");
    expect(src).toMatch(/lazy\(\(\) => import\("\.\.\/\.\.\/pages\/results\/Results"\)\)/);
    expect(src).toMatch(/lazy\(\(\) => import\("\.\.\/\.\.\/pages\/results\/Why"\)\)/);
    expect(src).not.toMatch(/^import .*pages\/results/m);
  });
});

describe("results files", () => {
  const dir = __dirname;
  const files = [...readdirSync(dir).filter((f) => /\.(tsx?|css)$/.test(f)).map((f) => join(dir, f)), join(dir, "..", "..", "content", "results.ts")];
  it("have no em dash and no raw hex colour, and name Session F3 in their head", () => {
    for (const f of files) {
      const text = readFileSync(f, "utf8");
      expect(text.includes(String.fromCharCode(0x2014)), f).toBe(false);
      if (!f.endsWith(".test.tsx")) expect(text, f).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
      expect(text.split("\n").slice(0, 4).join(" "), f).toMatch(/Session F3/);
    }
  });
});

describe("phone sheet why action (F3 run 10, WCAG 1.4.10 and 2.1.1 at 320 px)", () => {
  it("the M2 peek 'Why' is a keyboard button that opens the why view, named with its visible label (2.5.3)", () => {
    let opened = 0;
    render(<Actions items={[{ kind: "share" }, { kind: "why", href: null, onClick: () => opened++ }]} base="Sheet (peek)[0]/Frame[1]" f={frameOf("")} sayRef={{ current: null }} cite={() => ""} announce={() => undefined} />);
    const why = screen.getByRole("button", { name: RESULTS.why });
    expect(why.textContent).toBe(RESULTS.whyShort);
    expect(RESULTS.why.toLowerCase()).toContain(RESULTS.whyShort.toLowerCase());
    fireEvent.click(why);
    expect(opened).toBe(1);
  });
});
