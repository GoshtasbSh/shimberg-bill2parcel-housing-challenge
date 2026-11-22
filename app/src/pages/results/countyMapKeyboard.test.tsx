// Unit tests of the ARCH-20 keyboard map and the D-3.4 table rules on the Session F3 results pages (V29 WP3b): the map is one tab stop,
// a listbox with one option per county in table order, arrows / Home / End move, Enter selects, every option is named with county,
// tier, backtest status, value, class, interval, excluded share and patterns; the active county has a two-layer outline; the table
// values are signed by stamp_scope, never a bare 0, capped, and "% of today" shows only when today's median is at least 10.
// Session V29 made them; every county value is synthetic.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CountyFigure } from "../../api/figure";
import type { ShellUnit } from "../../data/source";
import { vocabLabel } from "../../api/vocab";
import { counties } from "../../map/flMapData";
import CountyMap, { SCALE_MILES } from "./CountyMap";
import { aboutCount, gateOf, nameOf, rowsOf, shareOf, type MapGate } from "./data";
import { CountyTable, frameOf, type TableCopy } from "./parts";

const style = { stroke: 1, dash: [2, 2] as [number, number] };
const ORDER = ["12003", "12001", "12005"];
const NAME: Record<string, string> = { "12001": "Alachua; Tier 1", "12003": "Baker; Tier 2", "12005": "Bay; Tier 3" };

function setup(onSelect = vi.fn()) {
  const r = render(
    <CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={style} label="Florida counties" listbox={{ order: ORDER, nameOf: (f) => NAME[f] ?? f, onSelect }} />,
  );
  const box = r.container.querySelector("svg")!;
  return { box, onSelect, active: () => box.getAttribute("aria-activedescendant"), opt: (fips: string) => r.container.querySelector(`[role="option"][data-fips="${fips}"]`)! };
}

describe("ARCH-20 keyboard map (V29 WP3b)", () => {
  it("without listbox the map stays a picture (role img, no option, no tab stop)", () => {
    const { container } = render(<CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={style} label="map" />);
    expect(container.querySelector("svg")?.getAttribute("role")).toBe("img");
    expect(container.querySelectorAll('[role="option"]').length).toBe(0);
    expect(container.querySelector("svg")?.hasAttribute("tabindex")).toBe(false);
  });

  it("is one tab stop: a named listbox with one option per county in table order, no county focusable", () => {
    const { box } = setup();
    expect(box.getAttribute("role")).toBe("listbox");
    expect(box.getAttribute("tabindex")).toBe("0");
    expect(box.getAttribute("aria-label")).toBe("Florida counties");
    // Paint order is the outline file's; the reading order is the table order through aria-owns and aria-posinset.
    const byId = (id: string) => box.querySelector(`[id="${id}"]`)!;
    const owned = (box.getAttribute("aria-owns") ?? "").split(" ").map(byId);
    expect(owned.map((o) => o.getAttribute("role"))).toEqual(["option", "option", "option"]);
    expect(owned.map((o) => o.getAttribute("data-fips"))).toEqual(ORDER);
    expect(owned.map((o) => o.getAttribute("aria-posinset"))).toEqual(["1", "2", "3"]);
    expect(owned.map((o) => o.getAttribute("aria-setsize"))).toEqual(["3", "3", "3"]);
    expect(owned.map((o) => o.getAttribute("aria-label"))).toEqual(ORDER.map((f) => NAME[f]));
    const opts = [...box.querySelectorAll('[role="option"]')];
    expect(opts.length).toBe(3);
    expect(box.querySelectorAll("[tabindex]").length).toBe(0);
    expect(new Set(opts.map((o) => o.id)).size).toBe(3);
  });

  it("arrows move in table order, Home and End jump, focus starts on the first county", () => {
    const { box, active, opt } = setup();
    fireEvent.focus(box);
    expect(active()).toBe(opt("12003").id);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(active()).toBe(opt("12001").id);
    fireEvent.keyDown(box, { key: "ArrowRight" });
    expect(active()).toBe(opt("12005").id);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(active()).toBe(opt("12005").id);
    fireEvent.keyDown(box, { key: "ArrowUp" });
    expect(active()).toBe(opt("12001").id);
    fireEvent.keyDown(box, { key: "Home" });
    expect(active()).toBe(opt("12003").id);
    fireEvent.keyDown(box, { key: "End" });
    expect(active()).toBe(opt("12005").id);
    fireEvent.keyDown(box, { key: "ArrowLeft" });
    expect(active()).toBe(opt("12001").id);
  });

  it("the active county is kept by fips, so a new order (a table sort) keeps it (LOW 4)", () => {
    const nameOf = (f: string) => NAME[f] ?? f;
    const r = render(<CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={style} label="m" listbox={{ order: ORDER, nameOf }} />);
    const box = r.container.querySelector("svg")!;
    fireEvent.focus(box);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    const id = box.getAttribute("aria-activedescendant");
    expect(r.container.querySelector(`[id="${id}"]`)?.getAttribute("data-fips")).toBe("12001");
    r.rerender(<CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={style} label="m" listbox={{ order: ["12005", "12003", "12001"], nameOf }} />);
    const id2 = box.getAttribute("aria-activedescendant");
    expect(r.container.querySelector(`[id="${id2}"]`)?.getAttribute("data-fips")).toBe("12001");
    fireEvent.keyDown(box, { key: "ArrowUp" });
    expect(r.container.querySelector(`[id="${box.getAttribute("aria-activedescendant")}"]`)?.getAttribute("data-fips")).toBe("12003");
  });

  it("Enter selects the active county (aria-selected, onSelect with its fips)", () => {
    const { box, onSelect, opt } = setup();
    fireEvent.focus(box);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith("12001");
    expect(opt("12001").getAttribute("aria-selected")).toBe("true");
    expect(opt("12003").getAttribute("aria-selected")).toBe("false");
  });

  it("the active county gets a two-layer outline drawn last (halo under core, non-scaling, each layer >= 1.5 px)", () => {
    const { box } = setup();
    fireEvent.focus(box);
    const ring = box.querySelector("g.rs-act");
    expect(ring?.getAttribute("aria-hidden")).toBe("true");
    const [halo, core] = [...(ring?.querySelectorAll("path") ?? [])];
    expect(halo?.getAttribute("stroke")).toBe("white");
    expect(core?.getAttribute("stroke")).toBe("var(--mark-core)");
    for (const p of [halo, core]) expect(p?.getAttribute("vector-effect")).toBe("non-scaling-stroke");
    const hw = Number(halo?.getAttribute("stroke-width"));
    const cw = Number(core?.getAttribute("stroke-width"));
    expect(cw).toBeGreaterThanOrEqual(1.5);
    expect((hw - cw) / 2).toBeGreaterThanOrEqual(1.5);
    const all = [...box.querySelectorAll("path")];
    expect(all.indexOf(halo!)).toBeGreaterThan(all.map((p) => p.hasAttribute("data-fips")).lastIndexOf(true));
    expect(halo?.getAttribute("d")).toBe(counties.find((c) => c.fips === "12003")?.d);
  });

  it("draws an SVG scale bar in map units from UNIT_METRES (Q6), hidden from the listbox tree, described through aria-describedby", () => {
    const { container } = render(
      <CountyMap width={500} height={489.5} classOf={() => "tier-1"} style={style} label="map" scaleBar listbox={{ order: ORDER, nameOf: (f) => f }} />,
    );
    const bar = container.querySelector("g.rs-scale");
    expect(bar?.getAttribute("aria-hidden")).toBe("true");
    expect(bar?.hasAttribute("role")).toBe(false);
    const box = container.querySelector("svg")!;
    const desc = document.getElementById(box.getAttribute("aria-describedby") ?? "-");
    expect(desc && box.contains(desc)).toBe(false);
    expect(desc?.textContent).toContain(`${SCALE_MILES} ${vocabLabel("map", "scale_unit")}`);
    // Inside the listbox only options (and hidden or presentational nodes) remain in the accessibility tree.
    for (const el of box.querySelectorAll("[role]")) expect(["option", "presentation"], el.tagName).toContain(el.getAttribute("role"));
    const len = Number(bar?.querySelector("rect.rs-scale-bar")?.getAttribute("width"));
    expect(len).toBeCloseTo((SCALE_MILES * 1609.344) / 781.3, 1);
  });
});

describe("county names and table values (V29 WP3b)", () => {
  const cf = (fips: string, tier: CountyFigure["coverage_tier"], median: number | null, p10: number | null, p90: number | null, side: "today" | null = null): CountyFigure =>
    ({ level: "county", county_fips: fips, coverage_tier: tier, median, p10, p90, side, backtest_pass: null, residential_parcels: 1000, proxy_zoning: false, no_value_reason: median === null ? "excluded (ACSC)" : null, stamp_scope: side ? "level" : "difference" }) as unknown as CountyFigure;
  const shell = { run_hash: "a".repeat(64), state: [], places: [{ kind: "county", name: "Alachua", fips: "12001" }, { kind: "county", name: "Bay", fips: "12005" }] } as unknown as ShellUnit;
  const rows = rowsOf(shell, [cf("12001", "tier_1", 410, -10, 820), cf("12005", "tier_2", 3, 1, 9)], [cf("12001", "tier_1", 2000, 1800, 2200, "today"), cf("12005", "tier_2", 9, 8, 10, "today")]);
  const gate: MapGate = gateOf(null, null);

  it("names every county with all eight parts (county, tier, backtest status, value, class, interval, excluded share, patterns)", () => {
    const n = nameOf(rows, gate)("12001");
    expect(n).toContain("Alachua");
    expect(n).toContain("Tier 1");
    expect(n).toContain("backtest not run yet");
    expect(n).toContain("+410");
    expect(n).toMatch(/interval, 8 in 10 futures: -10 to \+820/);
    expect(n).not.toContain(vocabLabel("map", "not_passed"));
    expect(n).not.toContain("patterns:");
    expect(nameOf(rows, gate)("12099")).toBe("12099");
  });

  it("table values are signed by stamp_scope, never a bare 0, capped", () => {
    expect(aboutCount(410, "difference")).toBe("about +410");
    expect(aboutCount(-9412, "difference")).toBe("about -9,400");
    expect(aboutCount(410, "level")).toBe("about 410");
    expect(aboutCount(0, "difference")).toBe("about zero");
    expect(aboutCount(0.4, "level")).toBe("about zero");
    expect(aboutCount(2_000_000_000, "difference")).toBe("over 999,999,999");
  });

  it("% of today shows only when today's median is at least 10, else today too small to compare; no today Figure, no share", () => {
    expect(rows[0]?.today).toBe(2000);
    expect(shareOf(rows[0]!)).toBe("20.5%");
    expect(shareOf(rows[1]!)).toBe("today too small to compare");
    expect(shareOf({ ...rows[0]!, today: null })).toBeNull();
  });

  it("CountyTable takes a lifted sort: onSort gets the header click, the rows follow the sort prop", () => {
    const onSort = vi.fn();
    const copy = { noValue: () => "-" } as unknown as TableCopy;
    const r = render(<CountyTable f={frameOf("" as never)} base="" rows={rows} copy={copy} sort={null} onSort={onSort} />);
    fireEvent.click(r.getByRole("button", { name: /County$/ }));
    expect(onSort).toHaveBeenCalledWith({ key: "county", dir: "ascending" });
    const names = () => [...r.container.querySelectorAll("tbody th")].map((t) => t.textContent);
    expect(names()).toEqual(["Alachua", "Bay"]);
    r.rerender(<CountyTable f={frameOf("" as never)} base="" rows={rows} copy={copy} sort={{ key: "county", dir: "descending" }} onSort={onSort} />);
    expect(names()).toEqual(["Bay", "Alachua"]);
  });

  it("the listbox follows the table's own sort (LOW 3): Desk and Phone lift the sort state and order the options by it", () => {
    for (const f of ["Desk.tsx", "Phone.tsx"]) {
      const src = readFileSync(join(__dirname, f), "utf8");
      expect(src, f).toMatch(/order: \(sort \? sortRows\(rows, sort\) : rows\)\.map\(\(r\) => r\.fips\)/);
      expect(src, f).toMatch(/<CountyTable [^>]*sort=\{[^}]*\} onSort=\{/);
    }
  });

  it("Desk passes the listbox and the scale bar in real-data mode only, never on the pending page (no digit, no empty listbox); Enter opens the county page (?geo=county:)", () => {
    const src = readFileSync(join(__dirname, "Desk.tsx"), "utf8");
    expect(src).toMatch(/listbox=\{FIGMA \|\| pending \? undefined : /);
    expect(src).toMatch(/scaleBar=\{!FIGMA && !pending\}/);
    expect(src).toMatch(/geo: `county:\$\{fips\}`/);
  });
});
