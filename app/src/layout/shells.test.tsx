// Unit tests for the chrome: top bar, breadcrumb, rail, manifest footer, sheet, bottom nav and the two shells.
// Session 09; sizes are checked on inline styles because jsdom does not lay out.
import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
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

  it("bottom nav is 64px tall with four items and 12px labels", () => {
    const items = ["Map", "Compare", "Evidence", "More"].map((label, i) => ({ id: label, label, icon: (["map", "compare", "chart", "more"] as const)[i] }));
    render(<BottomNav items={items} active="Map" />);
    const nav = screen.getByRole("navigation", { name: "Primary" });
    expect(nav).toHaveStyle({ height: "64px" });
    const labels = nav.querySelectorAll("span");
    expect(labels).toHaveLength(4);
    labels.forEach((l) => expect(l).toHaveStyle({ fontSize: "12px" }));
    expect(screen.getByRole("link", { name: "Map" })).toHaveAttribute("aria-current", "page");
  });

  it("phone shell gives the map 46 percent of the viewport", () => {
    render(<PhoneShell top={<div>top</div>} map={<div>map</div>} sheet={<div>sheet</div>} nav={<div>nav</div>} />);
    expect(screen.getByTestId("phone-map")).getAttribute("style")).toContain("height: 46vh");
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
    for (const v of Object.values(MANIFEST)) expect(screen.getByText(new RegExp(v))).toBeInTheDocument();
  });
});
