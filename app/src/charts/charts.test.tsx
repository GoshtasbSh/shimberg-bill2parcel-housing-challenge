// Tests for the four charts and their shared frame: table alternative, interval note, geometry and empty states.
// Session 09; numbers here are test data, not product figures.
import { describe, expect, it } from "vitest";
import { render, screen, within, fireEvent } from "@testing-library/react";
import { DotWhisker } from "./DotWhisker";
import { BuildOutCurve } from "./BuildOutCurve";
import { Funnel } from "./Funnel";
import { Tornado } from "./Tornado";

const dw = [
  { label: "Alpha", median: 1200, p10: 800, p90: 2500 },
  { label: "Beta", median: 300, p10: 100, p90: 900 },
];
const curve = { years: [2027, 2030, 2035], median: [10, 40, 90], p10: [5, 20, 50], p90: [15, 70, 140] };
const stages = [
  { label: "Parcels", value: 1000 },
  { label: "Eligible", value: 400 },
  { label: "Built", value: 0 },
];
const bars = [
  { label: "Small", low: 90, high: 110, base: 100 },
  { label: "Large", low: 40, high: 190, base: 100 },
  { label: "Mid", low: 70, high: 130, base: 100 },
];

const charts: [string, () => React.JSX.Element, string[]][] = [
  ["dot", () => <DotWhisker rows={dw} />, ["1,200", "800", "2,500"]],
  ["curve", () => <BuildOutCurve {...curve} />, ["2030", "40", "70"]],
  ["funnel", () => <Funnel stages={stages} />, ["1,000", "400", "0"]],
  ["tornado", () => <Tornado bars={bars} />, ["40", "190", "100"]],
];

describe("charts", () => {
  it.each(charts)("each chart toggles to a table with the same numbers (%s)", (_n, make, nums) => {
    render(make());
    expect(screen.queryByRole("table")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
    const table = screen.getByRole("table");
    for (const n of nums) expect(within(table).getAllByText(n).length).toBeGreaterThan(0);
  });

  it("toggle button reports pressed state and returns focus to itself", () => {
    render(<Funnel stages={stages} />);
    const btn = screen.getByRole("button", { name: "Show as table" });
    expect(btn).toHaveAttribute("aria-pressed", "false");
    btn.focus();
    fireEvent.click(btn);
    const after = screen.getByRole("button", { name: "Show as chart" });
    expect(after).toHaveAttribute("aria-pressed", "true");
    expect(after).toHaveFocus();
  });

  it.each(charts)("interval definition text is present on every chart (%s)", (_n, make) => {
    render(make());
    expect(
      screen.getByText(/80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of draws/),
    ).toBeInTheDocument();
  });

  it("dot and whisker places the median between p10 and p90", () => {
    const { container } = render(<DotWhisker rows={dw} />);
    const dots = container.querySelectorAll("[data-mark='median']");
    const whiskers = container.querySelectorAll("[data-mark='whisker']");
    expect(dots).toHaveLength(2);
    dots.forEach((d, i) => {
      const cx = Number(d.getAttribute("cx"));
      const x1 = Number(whiskers[i].getAttribute("x1"));
      const x2 = Number(whiskers[i].getAttribute("x2"));
      expect(x1).toBeLessThan(cx);
      expect(cx).toBeLessThan(x2);
    });
  });

  it("funnel stage widths shrink with value and a zero stage still renders", () => {
    const { container } = render(<Funnel stages={stages} />);
    const w = Array.from(container.querySelectorAll("[data-mark='stage']")).map((r) => Number(r.getAttribute("width")));
    expect(w).toHaveLength(3);
    expect(w[0]).toBeGreaterThan(w[1]);
    expect(w[1]).toBeGreaterThan(w[2]);
    expect(w[2]).toBe(0);
    expect(container.textContent).toContain("Built");
  });

  it("tornado sorts bars by swing size", () => {
    const { container } = render(<Tornado bars={bars} />);
    const order = Array.from(container.querySelectorAll("[data-mark='swing']")).map((e) => e.getAttribute("data-label"));
    expect(order).toEqual(["Large", "Mid", "Small"]);
  });

  it("build-out curve draws the band between p10 and p90 and handles one year of data", () => {
    const { container, rerender } = render(<BuildOutCurve {...curve} />);
    expect(container.querySelector("[data-mark='band']")?.getAttribute("d")).toMatch(/^M/);
    rerender(<BuildOutCurve years={[2030]} median={[40]} p10={[20]} p90={[70]} />);
    expect(container.querySelector("[data-mark='median']")).not.toBeNull();
    expect(container.innerHTML).not.toContain("NaN");
  });

  it("empty data renders an explicit no data message", () => {
    for (const el of [
      <DotWhisker rows={[]} />,
      <BuildOutCurve years={[]} median={[]} p10={[]} p90={[]} />,
      <Funnel stages={[]} />,
      <Tornado bars={[]} />,
    ]) {
      const { unmount } = render(el);
      expect(screen.getByText("No data")).toBeInTheDocument();
      unmount();
    }
  });

  it.each(charts)("chart marks have text labels or titles so meaning is not color only (%s)", (_n, make) => {
    const { container } = render(make());
    const marks = container.querySelectorAll("[data-mark]");
    expect(marks.length).toBeGreaterThan(0);
    marks.forEach((m) => expect(m.querySelector("title")).not.toBeNull());
  });
});
