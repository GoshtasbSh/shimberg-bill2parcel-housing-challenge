// Unit tests of the real-data outcome legend (V29, lead-agreed gap fix 2026-11-16): once the pooled gate opens, the results map colours
// counties by outcome class, so the legend lists one swatch per class that appears, with its per-1,000 range from the shared break set,
// plus the about-zero class, under the map's legend title; wording from vocab group map. Before the gate the tier legend stays. Session
// V29 made them on the Session F3 results pages; every county value is synthetic.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { vocabLabel } from "../../api/vocab";
import type { CountyFigure } from "../../api/figure";
import type { ShellUnit } from "../../data/source";
import { fmtCount, legendTitle } from "../../map/mapspec";
import { breakSetOf, gateOf, legendClasses, mapClassOf, nameOf, rowsOf, type MapGate } from "./data";
import { OutcomeLegend } from "./OutcomeLegend";

const m = (id: string) => vocabLabel("map" as never, id as never);
const cf = (fips: string, median: number, p10 = median, p90 = median, scope: "difference" | "level" = "difference"): CountyFigure =>
  ({ level: "county", county_fips: fips, coverage_tier: "tier_1", median, p10, p90, side: null, backtest_pass: true, residential_parcels: 1000, proxy_zoning: false, no_value_reason: null, stamp_scope: scope }) as unknown as CountyFigure;
const fipsOf = (i: number) => String(12001 + 2 * i);
const shellOf = (n: number) => ({ run_hash: "a".repeat(64), state: [], places: Array.from({ length: n }, (_, i) => ({ kind: "county", name: fipsOf(i), fips: fipsOf(i) })) }) as unknown as ShellUnit;
const open = (scope: "difference" | "level"): MapGate => ({ ...gateOf(null, null), pooled: true, scope, key: { lockSha: "c", engineVersion: "2", metric: `homes_${scope}` } });

describe("real-data outcome legend (V29)", () => {
  const vals = [-6, -3, -1, 1, 2, 3, 4, 5, 6, 7, 8, 9];
  const rows = rowsOf(shellOf(vals.length), vals.map((v, i) => cf(fipsOf(i), v)).concat(cf(fipsOf(vals.length), 0, -1, 1)));
  const gate = open("difference");

  it("lists exactly the classes the map draws, in ramp order (loss 3..1, about zero, gain 1..3)", () => {
    const drawn = new Set(rows.map((r) => mapClassOf(rows, gate)(r.fips)));
    const items = legendClasses(rows, gate);
    expect(new Set(items.map((i) => i.cls))).toEqual(drawn);
    const order = ["loss-3", "loss-2", "loss-1", "zero", "gain-1", "gain-2", "gain-3"];
    expect(items.map((i) => i.cls)).toEqual(order.filter((c) => drawn.has(c as never)));
  });

  it("each class reads its per-1,000 range from the shared break set, in vocab words", () => {
    const set = breakSetOf(rows, gate);
    expect(set.gainEdges).toEqual([4, 7]);
    const by = new Map(legendClasses(rows, gate).map((i) => [i.cls, i.range]));
    expect(by.get("gain-1")).toBe(`0 ${m("range_to")} 4`);
    expect(by.get("gain-2")).toBe(`4 ${m("range_to")} 7`);
    expect(by.get("gain-3")).toBe(`7 ${m("range_and_over")}`);
    expect(by.get("zero")).toBe(m("about_zero"));
    expect(by.get("loss-1")).toMatch(new RegExp(`^-\\d+(\\.\\d+)? ${m("range_to")} 0$`));
    expect([...by.values()].some((r) => r.endsWith(m("range_and_under")))).toBe(true);
  });

  it("WCAG 1.4.11 by text (LEAD DECISION (c) 2026-11-16): every county's name carries its class and value, so no fill is the only cue", () => {
    const cls = mapClassOf(rows, gate);
    const name = nameOf(rows, gate);
    for (const r of rows) {
      const n = name(r.fips);
      const c = cls(r.fips);
      expect(n, r.fips).toContain(fmtCount(r.median, "difference"));
      const m2 = /^(gain|loss)-(\d)$/.exec(c);
      if (m2) expect(n, r.fips).toContain(`${m2[1]} class ${m2[2]} of 3`);
      if (c === "zero") expect(n, r.fips).toContain(m("about_zero"));
    }
  });

  it("a level Figure lists the sequential classes it draws", () => {
    const lv = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14];
    const r = rowsOf(shellOf(lv.length), lv.map((v, i) => cf(fipsOf(i), v, v, v, "level")));
    const items = legendClasses(r, open("level"));
    expect(items.every((i) => /^seq-[1-7]$/.test(i.cls))).toBe(true);
    expect(items.length).toBeGreaterThan(1);
    expect(items[items.length - 1]!.range.endsWith(m("range_and_over"))).toBe(true);
  });

  it("renders the legend title and one swatch with its range per class; nothing before the gate", () => {
    const { container, rerender } = render(<OutcomeLegend rows={rows} gate={gate} />);
    expect(container.textContent).toContain(legendTitle("difference"));
    const lis = [...container.querySelectorAll("li")];
    expect(lis.length).toBe(legendClasses(rows, gate).length);
    for (const li of lis) expect(li.querySelector(".rs-ol-sw")?.className).toMatch(/rs-ol-sw (seq|gain|loss)-\d|rs-ol-sw zero/);
    rerender(<OutcomeLegend rows={rows} gate={{ ...gate, pooled: false }} />);
    expect(container.querySelector("ul")).toBeNull();
  });

  it("Desk and Phone show it in real-data mode once the gate is open", () => {
    for (const f of ["Desk.tsx", "Phone.tsx"]) {
      const src = readFileSync(join(__dirname, f), "utf8");
      expect(src, f).toMatch(/FIGMA \|\| !gate\.pooled \? null : <OutcomeLegend rows=\{rows\} gate=\{gate\} \/>/);
    }
  });
});
