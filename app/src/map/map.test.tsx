// Unit tests for the Florida county map: paths, hatch, titles, fills, selection, callouts, HTML scale bar.
// Session 09; the 67 count comes from the converted data and is checked against the drawn paths.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FloridaMap, classOf } from "./FloridaMap";
import { counties } from "./flMapData";
import { ScaleBar } from "./ScaleBar";

const NONE = "var(--line)";
const allNull = Object.fromEntries(counties.map((c) => [c.fips, null as number | null]));

function pathFor(container: HTMLElement, fips: string): SVGPathElement {
  return container.querySelector(`path[data-fips="${fips}"]`) as SVGPathElement;
}

describe("Florida map", () => {
  it("renders 67 county paths", () => {
    expect(counties).toHaveLength(67);
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} />);
    expect(container.querySelectorAll("path[data-fips]")).toHaveLength(67);
  });

  it("hatch overlay count equals the proxy set size", () => {
    const proxy = new Set(["12001", "12003", "12005"]);
    const { container } = render(<FloridaMap values={{}} proxy={proxy} />);
    expect(container.querySelectorAll("path[data-hatch]")).toHaveLength(3);
  });

  it("every county has a title with its name", () => {
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} />);
    for (const c of counties) {
      expect(pathFor(container, c.fips).querySelector("title")?.textContent).toContain(c.name);
    }
  });

  it("null values use the no estimate fill and title says no estimate", () => {
    const { container } = render(<FloridaMap values={{ "12001": null, "12003": 300 }} proxy={new Set()} />);
    const p = pathFor(container, "12001");
    expect(p.getAttribute("fill")).toBe(NONE);
    expect(p.querySelector("title")?.textContent).toBe("Alachua: no estimate");
    expect(pathFor(container, "12003").getAttribute("fill")).not.toBe(NONE);
  });

  it("a zero value reads as 0 and a missing key reads as no estimate", () => {
    const { container } = render(<FloridaMap values={{ "12001": 0 }} proxy={new Set()} />);
    expect(pathFor(container, "12001").querySelector("title")?.textContent).toBe("Alachua: 0");
    expect(pathFor(container, "12003").querySelector("title")?.textContent).toBe("Baker: no estimate");
  });

  it("null county inside the proxy set shows both hatch and no estimate fill", () => {
    const { container } = render(<FloridaMap values={allNull} proxy={new Set(["12087"])} />);
    expect(pathFor(container, "12087").getAttribute("fill")).toBe(NONE);
    expect(container.querySelector('path[data-hatch="12087"]')).not.toBeNull();
    expect(container.querySelectorAll('path[data-fips="12087"] title')).toHaveLength(1);
    expect(container.querySelector('path[data-hatch="12087"] title')).toBeNull();
  });

  it("selecting a county fires onSelect with the 5 digit FIPS code", () => {
    const onSelect = vi.fn();
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} onSelect={onSelect} />);
    fireEvent.click(pathFor(container, "12086"));
    expect(onSelect).toHaveBeenCalledWith("12086");
  });

  it("Enter and Space select a focused county", () => {
    const onSelect = vi.fn();
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} onSelect={onSelect} />);
    const p = pathFor(container, "12011");
    expect(p.getAttribute("tabindex")).toBe("0");
    expect(p.getAttribute("role")).toBe("button");
    fireEvent.keyDown(p, { key: "Enter" });
    fireEvent.keyDown(p, { key: " " });
    fireEvent.keyDown(p, { key: "a" });
    expect(onSelect).toHaveBeenCalledTimes(2);
    expect(onSelect).toHaveBeenLastCalledWith("12011");
  });

  it("the selected county is marked with aria-pressed", () => {
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} selected="12095" />);
    expect(pathFor(container, "12095").getAttribute("aria-pressed")).toBe("true");
    expect(pathFor(container, "12011").getAttribute("aria-pressed")).toBe("false");
  });

  it("six class ramp assigns the documented class boundaries 50 250 1000 5000", () => {
    const k = [50, 250, 1000, 5000];
    expect([49, 50, 249, 250, 999, 1000, 4999, 5000].map((v) => classOf(v, k))).toEqual([0, 1, 1, 2, 2, 3, 3, 4]);
    expect(classOf(0, k)).toBe(0);
    expect(classOf(null, k)).toBe("none");
    expect(classOf(Number.NaN, k)).toBe("none");
  });

  it("callout draws a leader line and a pill for each entry and skips unknown FIPS", () => {
    const callouts = [
      { fips: "12031", label: "Duval", value: 2400, dx: 40, dy: -30 },
      { fips: "12095", label: "Orange", value: 3100, dx: 50, dy: -8 },
      { fips: "99999", label: "Nowhere", value: 1, dx: 0, dy: 0 },
    ];
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} callouts={callouts} />);
    expect(container.querySelectorAll("line[data-callout]")).toHaveLength(2);
    expect(container.querySelectorAll("g[data-callout-pill]")).toHaveLength(2);
    expect(container.textContent).toContain("Duval");
    expect(container.textContent).toContain("+2,400");
    expect(container.textContent).not.toContain("Nowhere");
  });

  it("svg viewBox is 0 0 1000 979 and the whole state fits at 390 px (panhandle and Keys inside the viewBox)", () => {
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} />);
    const svg = container.querySelector("svg.flmap") as SVGSVGElement;
    expect(svg.getAttribute("viewBox")).toBe("0 0 1000 979");
    expect(svg.getAttribute("width")).toBeNull();
    for (const c of counties) {
      for (const m of c.d.matchAll(/(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)/g)) {
        expect(Number(m[1])).toBeGreaterThanOrEqual(0);
        expect(Number(m[1])).toBeLessThanOrEqual(1000);
        expect(Number(m[2])).toBeGreaterThanOrEqual(0);
        expect(Number(m[2])).toBeLessThanOrEqual(979);
      }
    }
  });

  it("the map SVG draws no scale bar or north arrow (they are the HTML ScaleBar, as in the prototype)", () => {
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} />);
    expect(container.querySelector("[data-testid='scale-bar']")).toBeNull();
    expect(container.querySelector("[data-testid='north-arrow']")).toBeNull();
  });

  it("negative values keep a minus and no plus in the title and the callout pill", () => {
    const callouts = [{ fips: "12031", label: "Duval", value: -3, dx: 40, dy: -30 }];
    const { container } = render(<FloridaMap values={{ "12001": -5 }} proxy={new Set()} callouts={callouts} />);
    expect(pathFor(container, "12001").querySelector("title")?.textContent).toBe("Alachua: -5");
    expect(container.querySelector("g[data-callout-pill]")?.textContent).toBe("Duval-3");
  });

  it("scale prop enlarges the callout pill for phones", () => {
    const callouts = [{ fips: "12031", label: "Duval", value: 10, dx: 40, dy: -30 }];
    const { container } = render(<FloridaMap values={{}} proxy={new Set()} callouts={callouts} scale={1.7} />);
    expect(container.querySelector("g[data-callout-pill]")?.getAttribute("transform")).toMatch(/scale\(1\.7\)/);
  });

  it("the HTML scale bar shows the north arrow and 0, 50, 100, 200 Miles, labelled approximate", () => {
    render(<ScaleBar />);
    const bar = screen.getByTestId("scale-bar");
    expect(bar.textContent).toMatch(/N.*0.*50.*100.*200 Miles/);
    expect(bar.getAttribute("aria-label")).toMatch(/approximate/i);
    expect(screen.getByTestId("north-arrow")).toBeTruthy();
  });

  it("hostile inputs stay inside the viewBox and never produce undefined or infinity text", () => {
    const callouts = [{ fips: "12031", label: "x".repeat(200), value: 1e21, dx: 40, dy: -30 }];
    const { container } = render(
      <FloridaMap values={{ "12001": Infinity, "12003": -Infinity, "12005": 1e21 }} proxy={new Set()} callouts={callouts} classes={[1, 2, 3, 4, 5, 6, 7]} />,
    );
    const w = Number(container.querySelector("g[data-callout-pill] rect")?.getAttribute("width"));
    expect(w).toBeLessThanOrEqual(300);
    expect(container.innerHTML).not.toContain("undefined");
    expect(container.innerHTML).not.toContain("\u221e");
    expect(pathFor(container, "12001").querySelector("title")?.textContent).toBe("Alachua: no estimate");
    expect(pathFor(container, "12005").querySelector("title")?.textContent).not.toMatch(/\d{12}/);
    expect(container.querySelector("g[data-callout-pill]")?.textContent).not.toMatch(/\d{12}/);
  });
});
