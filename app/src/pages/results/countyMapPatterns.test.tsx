// Unit tests of the ARCH-20 status patterns on the results county map (V29 WP2b): PROXY, not passed and no estimate are two-layer
// strokes (core --mark-core over the FA4 white halo, opacity 1, each layer at least 1.5 screen px at any map width) drawn in an overlay
// after every county, hidden from assistive technology; the tier map carries no not-passed pattern; figma mode draws none (the frames
// do not, so the pixel gates stay as they are). Session V29 made them on the Session F3 results map; every county value is synthetic.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CountyFigure } from "../../api/figure";
import type { ShellUnit } from "../../data/source";
import { patternWord, type Pattern } from "../../map/mapspec";
import { CORE_PX, GAP_PX, HALO, HALO_PX, PATTERN_ANGLE, PATTERN_ORDER } from "../../map/patternGeom";
import CountyMap, { MAP_PATTERNS } from "./CountyMap";
import { PatternLegend } from "./PatternLegend";
import { gateOf, nameOf, patternsOf, presentPatterns, rowsOf, type MapGate } from "./data";

const style = { stroke: 1, dash: [2, 2] as [number, number] };
const parse = (width: number, patternsOf?: (fips: string) => Pattern[]) =>
  new DOMParser().parseFromString(
    renderToStaticMarkup(<CountyMap width={width} height={width * 0.979} classOf={() => "tier-1"} style={style} label="map" patternsOf={patternsOf} />),
    "image/svg+xml",
  );
const PAT: Record<string, Pattern[]> = { "12001": ["proxy"], "12003": ["not_passed", "no_estimate"] };

describe("ARCH-20 status patterns on the county map (V29 WP2b)", () => {
  it("draws no pattern and no overlay without patternsOf (figma frames unchanged)", () => {
    const doc = parse(300);
    expect(doc.querySelectorAll("pattern").length).toBe(0);
    expect(doc.querySelector("g.rs-ovl")).toBeNull();
  });

  for (const width of [300, 760]) {
    it(`each pattern is a two-layer stroke, halo under core, each layer >= 1.5 screen px, opacity 1 (width ${width})`, () => {
      const doc = parse(width, (f) => PAT[f] ?? []);
      const pats = [...doc.querySelectorAll("pattern")];
      expect(pats.map((p) => p.getAttribute("data-pattern"))).toEqual(["proxy", "not_passed", "no_estimate"]);
      const px = width / 1000;
      for (const p of pats) {
        expect(p.getAttribute("patternUnits")).toBe("userSpaceOnUse");
        const [halo, core] = [...p.querySelectorAll("line")];
        expect(halo?.getAttribute("stroke")).toBe("white");
        expect(core?.getAttribute("stroke")).toBe("var(--mark-core)");
        const hw = Number(halo?.getAttribute("stroke-width")) * px;
        const cw = Number(core?.getAttribute("stroke-width")) * px;
        expect(cw).toBeCloseTo(1.5, 6);
        expect((hw - cw) / 2).toBeGreaterThanOrEqual(1.5 - 1e-9);
        for (const l of [halo, core]) expect(l?.hasAttribute("opacity") || l?.hasAttribute("stroke-opacity")).toBe(false);
      }
      const angles = pats.map((p) => p.getAttribute("patternTransform"));
      expect(new Set(angles).size).toBe(3);
    });
  }

  it("the map's pattern tiles use the one shared geometry (patternGeom.tsx), so the legend swatches match the map", () => {
    expect(MAP_PATTERNS).toEqual({ order: [...PATTERN_ORDER], angle: PATTERN_ANGLE, core: CORE_PX, halo: HALO_PX, gap: GAP_PX });
    expect(HALO).toBe("white");
  });

  it("the halo is the FA4 ring halo (tokens.css, white), the core is the theme-invariant --mark-core", () => {
    const css = readFileSync(join(__dirname, "..", "..", "kit", "tokens.css"), "utf8");
    expect(/0 0 0 7px #([0-9A-Fa-f]{6})/.exec(css)?.[1]?.toUpperCase()).toBe("F".repeat(6));
  });

  it("the overlay is drawn last, hidden, never hit-tested, one path per county and pattern", () => {
    const doc = parse(300, (f) => PAT[f] ?? []);
    const ovl = doc.querySelector("g.rs-ovl");
    expect(ovl?.getAttribute("aria-hidden")).toBe("true");
    expect(ovl?.getAttribute("pointer-events")).toBe("none");
    const all = [...doc.querySelectorAll("path")];
    const lastCounty = all.map((p) => p.hasAttribute("data-fips")).lastIndexOf(true);
    const ovlPaths = [...(ovl?.querySelectorAll("path") ?? [])];
    expect(all.indexOf(ovlPaths[0]!)).toBeGreaterThan(lastCounty);
    expect(ovlPaths.map((p) => `${p.getAttribute("data-over")}:${p.getAttribute("data-pattern")}`)).toEqual(["12001:proxy", "12003:not_passed", "12003:no_estimate"]);
    const ids = new Map([...doc.querySelectorAll("pattern")].map((p) => [p.getAttribute("data-pattern"), p.getAttribute("id")]));
    for (const p of ovlPaths) expect(p.getAttribute("fill")).toBe(`url(#${ids.get(p.getAttribute("data-pattern"))})`);
  });
});

describe("patternsOf (data.ts) and the pattern legend", () => {
  const cf = (fips: string, tier: CountyFigure["coverage_tier"], median: number | null, pass: boolean | null, proxy: boolean, res: number | null = 1000): CountyFigure =>
    ({ level: "county", county_fips: fips, coverage_tier: tier, median, p10: median, p90: median, side: null, backtest_pass: pass, residential_parcels: res, proxy_zoning: proxy, no_value_reason: median === null ? "excluded (ACSC)" : null, stamp_scope: "difference" }) as unknown as CountyFigure;
  const shell = { run_hash: "a".repeat(64), state: [], places: ["12001", "12003", "12005"].map((fips) => ({ kind: "county", name: fips, fips })) } as unknown as ShellUnit;
  const rows = rowsOf(shell, [cf("12001", "tier_3", 5, null, true), cf("12003", "excluded", null, null, false), cf("12005", "tier_1", 4, true, false, null)]);
  const gate = (pooled: boolean): MapGate => ({ ...gateOf(null, null), pooled });

  it("not passed only where backtest_pass is false, on the tier map and the outcome map alike (null is not run: no pattern)", () => {
    const failed = rowsOf(shell, [cf("12001", "tier_3", 5, false, true)]);
    for (const pooled of [false, true]) {
      const p = patternsOf(rows, gate(pooled));
      expect(p("12001")).toEqual(["proxy"]);
      expect(p("12003")).toEqual(["no_estimate"]);
      expect(p("12005")).toEqual(["no_estimate"]);
      expect(p("12099")).toEqual([]);
      expect(patternsOf(failed, gate(pooled))("12001")).toEqual(["proxy", "not_passed"]);
    }
  });
  it("the name, the overlay and the legend come from one rule: the name's patterns are patternsOf's, in order", () => {
    const all = rowsOf(shell, [cf("12001", "tier_3", 5, false, true), cf("12003", "excluded", null, null, false), cf("12005", "tier_1", 4, true, false, null)]);
    for (const pooled of [false, true]) {
      const g = gate(pooled);
      const p = patternsOf(all, g);
      const n = nameOf(all, g);
      for (const r of all) {
        const words = p(r.fips).map(patternWord);
        const tail = /patterns: (.*)$/.exec(n(r.fips))?.[1];
        expect(tail ?? null, r.fips).toBe(words.length ? words.join(", ") : null);
      }
      expect(presentPatterns(all, p)).toEqual(["proxy", "not_passed", "no_estimate"]);
    }
  });
  it("the legend shows one two-layer swatch and its words per pattern on the map, nothing when none", () => {
    const { container, rerender } = render(<PatternLegend present={["proxy", "no_estimate"]} />);
    const items = [...container.querySelectorAll("li")];
    expect(items.length).toBe(2);
    for (const li of items) {
      const lines = [...li.querySelectorAll("svg line")];
      expect(lines.map((l) => l.getAttribute("stroke"))).toEqual(["white", "var(--mark-core)"]);
      expect(li.textContent?.trim().length).toBeGreaterThan(0);
    }
    rerender(<PatternLegend present={[]} />);
    expect(container.querySelector("ul")).toBeNull();
  });
  it("Desk and Phone pass the patterns and the legend in real mode only", () => {
    for (const f of ["Desk.tsx", "Phone.tsx"]) {
      const src = readFileSync(join(__dirname, f), "utf8");
      expect(src, f).toMatch(/patternsOf=\{FIGMA \? undefined : /);
      expect(src, f).toMatch(/<PatternLegend /);
    }
  });
});
