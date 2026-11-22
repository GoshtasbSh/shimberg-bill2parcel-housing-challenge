// Unit tests of the Georgia/Alabama context band of the results county map: CountyMap draws one path per context state from the
// generated app/src/map/flContextData.ts (Census cb_2025 state file), under the counties, with the token class only, hidden from
// assistive technology and never focusable. Session F3 made them (run 9).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { context } from "../../map/flContextData";
import CountyMap from "./CountyMap";

const style = { stroke: 1, dash: [2, 2] as [number, number] };
const html = renderToStaticMarkup(<CountyMap width={300} height={293.7} classOf={() => "tier-1"} style={style} label="map" />);
const doc = new DOMParser().parseFromString(html, "image/svg+xml");

describe("results map context band (F3 run 9)", () => {
  it("the generated module holds Alabama and Georgia only", () => {
    expect(context.map((c) => c.fips)).toEqual(["01", "13"]);
    expect(context.map((c) => c.name)).toEqual(["Alabama", "Georgia"]);
    for (const c of context) expect(c.d).toMatch(/^M-?\d/);
  });

  it("draws one path per context state with the token class, before every county", () => {
    const paths = [...doc.querySelectorAll("path")];
    const ctx = paths.filter((p) => p.getAttribute("class") === "rs-ctx");
    expect(ctx.map((p) => p.getAttribute("data-state"))).toEqual(["01", "13"]);
    expect(ctx.map((p) => p.getAttribute("d"))).toEqual(context.map((c) => c.d));
    const firstCounty = paths.findIndex((p) => p.hasAttribute("data-fips"));
    expect(firstCounty).toBeGreaterThan(paths.indexOf(ctx[ctx.length - 1]));
  });

  it("is hidden from assistive technology, never focusable and has no tier class", () => {
    const g = doc.querySelector("g.rs-ctx-band");
    expect(g?.getAttribute("aria-hidden")).toBe("true");
    for (const p of g?.querySelectorAll("path") ?? []) {
      expect(p.hasAttribute("tabindex")).toBe(false);
      expect(p.getAttribute("class")).not.toMatch(/tier|gain|loss|zero|excluded|none/);
    }
  });

  it("styles the band with tokens only (fill --bg-inset, stroke --map-coast)", () => {
    const css = doc.querySelector("style")?.textContent ?? "";
    expect(css).toContain(".rs-ctx{fill:var(--bg-inset);stroke:var(--map-coast)");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i);
  });

  it("the context geometry is imported only by the lazy CountyMap chunk, never by the first route", () => {
    const src = (p: string) => readFileSync(join(__dirname, "..", "..", p), "utf8");
    expect(src("pages/results/CountyMap.tsx")).toContain('from "../../map/flContextData"');
    for (const f of ["main.tsx", "routes/public/results.tsx", "pages/results/mapSlot.tsx", "pages/results/Results.tsx"]) {
      expect(src(f)).not.toContain("flContextData");
    }
  });
});
