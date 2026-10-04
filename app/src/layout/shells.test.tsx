// Unit tests for the chrome: top bar, breadcrumb, rail, manifest footer, sheet, bottom nav and the two shells.
// Session 09; sizes are checked on inline styles because jsdom does not lay out.
import { useState } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Breadcrumb, TopBar } from "../kit/TopBar";
import { ManifestFooter, Rail } from "../kit/Rail";
import { BottomNav, Sheet, type Snap } from "../kit/Sheet";
import { AppShell } from "./DesktopShell";
import { PhoneShell } from "./PhoneShell";

const MANIFEST = { engine: "engine 0.9.1", rules: "rules a1b2c3d", data: "data 2026-09-30", run: "run 0418", seed: "seed 20260930" };
const SECTIONS = Array.from({ length: 9 }, (_, i) => ({
  id: `s${i}`,
  label: `Section ${i + 1}`,
  status: i % 2 === 0 ? ("connected" as const) : ("partial" as const),
  value: `v${i}`,
}));

function mockMedia(matches: (q: string) => boolean): void {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: matches(q),
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

function railEl(): React.JSX.Element {
  return <Rail project="HB 1389" scope="State of Florida" sections={SECTIONS} active="s1" manifest={MANIFEST} />;
}

describe("shells and chrome", () => {
  it("rail lists the nine sections with their status values", () => {
    render(railEl());
    const nav = screen.getByRole("navigation", { name: "Project sections" });
    expect(nav.querySelectorAll("a")).toHaveLength(9);
    expect(screen.getByText("v3")).toBeInTheDocument();
    expect(screen.getAllByText("Connected").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /Section 2/ })).toHaveAttribute("aria-current", "page");
  });

  it("rail is 240px wide on desktop", () => {
    render(railEl());
    expect(screen.getByRole("complementary")).toHaveStyle({ width: "240px" });
  });

  it("top bar is 64px and shows the demo pill only when fixture is true", () => {
    const { rerender } = render(<TopBar fixture selectors={<span>sel</span>} />);
    expect(screen.getByRole("banner")).toHaveStyle({ minHeight: "64px" });
    expect(screen.getByText("Illustrative demo")).toBeInTheDocument();
    rerender(<TopBar fixture={false} selectors={<span>sel</span>} />);
    expect(screen.queryByText("Illustrative demo")).toBeNull();
  });

  it("brand dots use coral amber and accent", () => {
    render(<TopBar fixture selectors={null} />);
    const dots = screen.getByTestId("brand-dots").querySelectorAll("i");
    expect(Array.from(dots).map((d) => (d as HTMLElement).style.background)).toEqual(["var(--coral)", "var(--amber)", "var(--accent)"]);
  });

  it("breadcrumb renders mono chips for rules version and run id", () => {
    render(<Breadcrumb items={[{ label: "Projects" }, { label: "HB 1389" }, { label: "rules v1.2.0", mono: true }, { label: "run 0418", mono: true }]} />);
    expect(screen.getByText("rules v1.2.0")).toHaveClass("chip", "mono");
    expect(screen.getByText("run 0418")).toHaveClass("chip", "mono");
    expect(screen.getByText("HB 1389")).not.toHaveClass("mono");
  });

  function Harness({ start = "collapsed" as Snap }): React.JSX.Element {
    const [snap, setSnap] = useState<Snap>(start);
    return (
      <Sheet snap={snap} onSnap={setSnap}>
        <p>body</p>
      </Sheet>
    );
  }

  it("sheet snaps collapsed then half then full from the handle", () => {
    mockMedia(() => false);
    render(<Harness />);
    const handle = screen.getByRole("button", { name: /sheet/i });
    const sheet = screen.getByTestId("sheet");
    expect(sheet).toHaveAttribute("data-snap", "collapsed");
    fireEvent.click(handle);
    expect(sheet).toHaveAttribute("data-snap", "half");
    fireEvent.click(handle);
    expect(sheet).toHaveAttribute("data-snap", "full");
    fireEvent.click(handle);
    expect(sheet).toHaveAttribute("data-snap", "collapsed");
  });

  it("sheet handle works with keyboard and Escape collapses", () => {
    mockMedia(() => false);
    render(<Harness start="full" />);
    const handle = screen.getByRole("button", { name: /sheet/i });
    expect(handle.tagName).toBe("BUTTON");
    handle.focus();
    expect(handle).toHaveFocus();
    fireEvent.keyDown(handle, { key: "Escape" });
    expect(screen.getByTestId("sheet")).toHaveAttribute("data-snap", "collapsed");
    expect(handle).toHaveFocus();
  });

  it("reduced motion removes the sheet transition", () => {
    mockMedia((q) => q.includes("prefers-reduced-motion"));
    render(<Harness />);
    expect(screen.getByTestId("sheet").style.transition).toBe("none");
  });

  it("sheet uses a height transition when motion is allowed", () => {
    mockMedia(() => false);
    render(<Harness />);
    expect(screen.getByTestId("sheet").style.transition).toContain("height");
  });

  it("bottom nav is 64px plus the safe area inset with four items and 12px labels", () => {
    const items = ["Map", "Compare", "Evidence", "More"].map((label, i) => ({ id: label, label, icon: (["map", "compare", "chart", "more"] as const)[i] }));
    render(<BottomNav items={items} active="Map" />);
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(nav.getAttribute("style")).toContain("calc(64px + env(safe-area-inset-bottom))");
    expect(nav.querySelector("style")?.textContent).toContain("padding-bottom:env(safe-area-inset-bottom)");
    const labels = nav.querySelectorAll("span");
    expect(labels).toHaveLength(4);
    labels.forEach((l) => expect(l).toHaveStyle({ fontSize: "12px" }));
    expect(screen.getByRole("link", { name: "Map" })).toHaveAttribute("aria-current", "page");
  });

  it("phone shell gives the map 46 percent of the viewport", () => {
    render(<PhoneShell top={<div>top</div>} map={<div>map</div>} sheet={<div>sheet</div>} nav={<div>nav</div>} />);
    expect(screen.getByTestId("phone-map").getAttribute("style")).toContain("height: 46vh");
  });

  it("app shell picks the phone shell at 390 and the desktop shell at 1440", () => {
    const props = { top: <div>top</div>, rail: <div>rail</div>, map: <div>map</div>, sheet: <div>sheet</div>, nav: <div>nav</div>, children: <div>content</div> };
    mockMedia((q) => q === "(max-width: 480px)");
    const phone = render(<AppShell {...props} />);
    expect(screen.getByTestId("phone-map")).toBeInTheDocument();
    expect(screen.queryByText("rail")).toBeNull();
    phone.unmount();
    mockMedia(() => false);
    render(<AppShell {...props} />);
    expect(screen.queryByTestId("phone-map")).toBeNull();
    expect(screen.getByText("rail")).toBeInTheDocument();
    expect(screen.getByText("content")).toBeInTheDocument();
  });

  it("manifest footer shows engine, rules hash, data date, run and seed", () => {
    render(<ManifestFooter {...MANIFEST} />);
    for (const v of [MANIFEST.engine, MANIFEST.rules, MANIFEST.data]) expect(screen.getByText(v)).toBeInTheDocument();
    expect(screen.getByText(`${MANIFEST.run} \u00b7 ${MANIFEST.seed}`)).toBeInTheDocument();
  });
  it("demo pill matches the prototype tag geometry", () => {
    render(<TopBar fixture selectors={null} />);
    expect(screen.getByText("Illustrative demo")).toHaveStyle({ display: "inline-flex", alignItems: "center", height: "24px", padding: "0 10px", borderRadius: "12px" });
  });

  it("rail spacing and type sizes match the prototype side styles", () => {
    render(railEl());
    expect(screen.getByRole("complementary")).toHaveStyle({ padding: "16px 12px", display: "flex", flexDirection: "column" });
    expect(screen.getByText("HB 1389")).toHaveStyle({ fontSize: "15px" });
    const scope = screen.getByText(/Scope:/);
    expect(scope).toHaveStyle({ fontSize: "12px", marginTop: "2px" });
    expect(scope.parentElement).toHaveStyle({ padding: "8px 10px 14px" });
    const nav = screen.getByRole("navigation", { name: "Project sections" });
    expect(nav).toHaveStyle({ display: "flex", flexDirection: "column", gap: "2px" });
    const link = screen.getByRole("link", { name: /Section 1/ });
    expect(link).toHaveStyle({ gap: "10px", padding: "0 10px" });
    expect(link.querySelector("svg")).not.toBeNull();
    expect(screen.getByText("v3")).toHaveStyle({ fontSize: "12px" });
  });

  it("rail items get a surface-2 hover background", () => {
    const { container } = render(railEl());
    const css = container.querySelector("style")?.textContent ?? "";
    expect(css).toMatch(/:hover/);
    expect(css).toContain("var(--surface-2)");
  });

  it("manifest footer is pinned to the rail bottom with the prototype spacing", () => {
    render(<ManifestFooter {...MANIFEST} />);
    const foot = screen.getByRole("contentinfo");
    expect(foot).toHaveStyle({ marginTop: "auto", padding: "12px 10px 4px", lineHeight: "1.5" });
  });

  it("bottom nav active item is not bolder than the others", () => {
    const items = [{ id: "a", label: "A", icon: "map" as const }, { id: "b", label: "B", icon: "chart" as const }];
    render(<BottomNav items={items} active="a" />);
    expect(screen.getByRole("link", { name: "A" })).toHaveStyle({ fontWeight: "500" });
  });

  it("phone top bar uses a 60px row and keeps the selectors", () => {
    render(<TopBar fixture={false} selectors={<span>sel-here</span>} onMenu={() => {}} />);
    expect(screen.getByText("sel-here")).toBeInTheDocument();
    expect(screen.getByRole("banner").firstElementChild).toHaveStyle({ minHeight: "60px", padding: "0 16px", gap: "10px" });
  });

  it("earlier breadcrumb crumbs are links at least 44px tall", () => {
    render(<Breadcrumb items={[{ label: "Projects" }, { label: "HB 1389" }]} />);
    expect(screen.getByRole("link", { name: "Projects" })).toHaveStyle({ minHeight: "44px" });
  });

  it("fixture banner matches the prototype notice geometry and colors", () => {
    render(<TopBar fixture selectors={null} />);
    const label = screen.getByText("Illustrative numbers for design review");
    const note = label.parentElement as HTMLElement;
    expect(note).toHaveStyle({ height: "28px", padding: "0 24px", background: "var(--surface-2)", color: "var(--text-2)", fontSize: "12px", alignItems: "center" });
    expect(label.tagName).toBe("B");
    expect(label).toHaveStyle({ color: "var(--text)", fontWeight: "600" });
  });

  it("fixture banner uses 16px side padding on the phone top bar", () => {
    render(<TopBar fixture selectors={null} onMenu={() => {}} />);
    expect(screen.getByText("Illustrative numbers for design review").parentElement).toHaveStyle({ padding: "0 16px" });
  });

  it("rail sticks below the bar and notice at 93px when fixture is true", () => {
    render(<Rail project="HB 1389" scope="State" sections={SECTIONS} active="s1" manifest={MANIFEST} fixture />);
    const style = screen.getByRole("complementary").getAttribute("style") ?? "";
    expect(style).toContain("top: 93px");
    expect(style).toContain("height: calc(100vh - 93px)");
  });

  it("rail sticks at 64px without the notice when fixture is false", () => {
    render(railEl());
    const style = screen.getByRole("complementary").getAttribute("style") ?? "";
    expect(style).toContain("top: 64px");
    expect(style).toContain("height: calc(100vh - 64px)");
  });

  it("sheet handle keeps a 44px tap target around the 40 by 4 bar", () => {
    mockMedia(() => false);
    render(<Harness />);
    const handle = screen.getByRole("button", { name: /sheet/i });
    expect(handle).toHaveStyle({ minHeight: "44px", width: "100%" });
    const bar = handle.firstElementChild as HTMLElement;
    expect(bar).toHaveStyle({ width: "40px", height: "4px" });
  });

  it("rail aside and its nav carry different landmark names", () => {
    render(railEl());
    const names = [screen.getByRole("complementary"), screen.getByRole("navigation", { name: "Project sections" })].map((e) => e.getAttribute("aria-label"));
    expect(names[0]).not.toBe(names[1]);
  });

  it("sheet drops its height transition when reduced motion turns on after render", () => {
    let listener: (() => void) | null = null;
    let reduce = false;
    vi.stubGlobal("matchMedia", (q: string) => ({
      get matches() { return reduce; },
      media: q,
      addEventListener: (_t: string, cb: () => void) => { listener = cb; },
      removeEventListener: () => {},
    }));
    render(<Harness />);
    expect(screen.getByTestId("sheet").style.transition).toContain("height");
    reduce = true;
    act(() => listener?.());
    expect(screen.getByTestId("sheet").style.transition).toBe("none");
  });

  it("sheet body is inert while collapsed so clipped controls leave the tab order", () => {
    mockMedia(() => false);
    render(<Harness />);
    expect(screen.getByText("body").parentElement).toHaveAttribute("inert");
    fireEvent.click(screen.getByRole("button", { name: /sheet/i }));
    expect(screen.getByText("body").parentElement).not.toHaveAttribute("inert");
  });

  it("sheet is capped at 80vh and pads its body by the safe area", () => {
    mockMedia(() => false);
    render(<Harness start="full" />);
    const sheet = screen.getByTestId("sheet");
    expect(sheet.style.maxHeight).toBe("80vh");
    expect(screen.getByText("body").parentElement?.getAttribute("style")).toContain("calc(16px + env(safe-area-inset-bottom))");
  });

  it("phone shell reserves 96px plus the safe area under the content", () => {
    const { container } = render(<PhoneShell top={<div>top</div>} map={<div>map</div>} sheet={<div>sheet</div>} nav={<div>nav</div>} />);
    expect((container.firstElementChild as HTMLElement).getAttribute("style")).toContain("calc(96px + env(safe-area-inset-bottom))");
  });
  it("sheet stacks above the sticky top bar and below the bottom nav so its handle stays visible", () => {
    mockMedia(() => false);
    const { container } = render(<><TopBar fixture selectors={null} /><Sheet snap="full" onSnap={() => {}}>b</Sheet><BottomNav items={[{ id: "a", label: "A", icon: "map" }]} active="a" /></>);
    const z = (el: Element | null): number => Number((el as HTMLElement).style.zIndex);
    expect(z(screen.getByTestId("sheet"))).toBeGreaterThan(z(container.querySelector("header")));
    expect(z(screen.getByTestId("sheet"))).toBeLessThan(z(container.querySelector("nav")));
  });
});
