// Tests for the four charts and their shared frame: table alternative, interval note, geometry and empty states.
// Session 09; numbers here are test data, not product figures.
import { describe, expect, it, vi } from "vitest";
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
  ["tornado", () => <Tornado source="group_sobol" bars={bars} />, ["40", "190", "100"]],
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
      screen.getByText(/80% simulation interval: the middle 80 percent of simulated outcomes, from the 10th to the 90th percentile of simulated futures/),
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
    const { container } = render(<Tornado source="group_sobol" bars={bars} />);
    const order = Array.from(container.querySelectorAll("[data-mark='swing']")).map((e) => e.getAttribute("data-label"));
    expect(order).toEqual(["Large", "Mid", "Small"]);
  });

  it("tornado labels each bar's direction in text, not by colour alone (ARCH-21, WCAG 1.4.1; V30 B3)", () => {
    const flipped = [...bars, { label: "Fee", low: 160, high: 60, base: 100 }];
    const { container } = render(<Tornado source="group_sobol" bars={flipped} />);
    for (const g of Array.from(container.querySelectorAll("[data-mark='swing']"))) {
      const label = g.getAttribute("data-label");
      const b = flipped.find((x) => x.label === label)!;
      const texts = Array.from(g.querySelectorAll("text.val")).map((t) => t.textContent ?? "");
      expect(texts.some((t) => t.includes("low input") && t.includes(String(b.low)))).toBe(true);
      expect(texts.some((t) => t.includes("high input") && t.includes(String(b.high)))).toBe(true);
      expect(g.querySelector("title")?.textContent).toMatch(/low input .* high input/);
    }
    expect(container.textContent).toContain("Base 100");
  });

  it("tornado puts each direction word on the bar end its value sits on, also for a flipped bar (V30 B3)", () => {
    const flipped = [{ label: "Up", low: 60, high: 160, base: 100 }, { label: "Fee", low: 160, high: 60, base: 100 }];
    const { container } = render(<Tornado source="group_sobol" bars={flipped} />);
    for (const b of flipped) {
      const g = container.querySelector(`[data-mark='swing'][data-label='${b.label}']`)!;
      const vals = Array.from(g.querySelectorAll("text.val"));
      const at = (word: string) => Number(vals.find((t) => (t.textContent ?? "").startsWith(word))!.getAttribute("x"));
      // The low-input value sits beside the end drawn at x(low), so it is on the left only when low < high.
      if (b.low < b.high) expect(at("low input")).toBeLessThan(at("high input"));
      else expect(at("low input")).toBeGreaterThan(at("high input"));
    }
  });

  it("tornado with the V26 job still pending shows the pending state and no placeholder numbers (V30 B3)", () => {
    const { container: frame } = render(<Tornado source="pending_v26" bars={bars} />);
    expect(screen.getByText(/Status: not computed/)).toBeInTheDocument();
    expect(screen.getByText(/sensitivity bars will come from the group Sobol job \(V26\)/)).toBeInTheDocument();
    expect(document.querySelector("[data-mark='swing']")).toBeNull();
    for (const n of ["40", "190", "110", "130"]) expect(frame.textContent).not.toContain(n);
    fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
    expect(within(screen.getByRole("table")).queryAllByRole("row")).toHaveLength(1);
  });

  it("tornado fed by the group Sobol job or a labelled fixture draws its bars without the pending note (V30 B3)", () => {
    for (const source of ["group_sobol", "fixture"] as const) {
      const { container, unmount } = render(<Tornado source={source} bars={bars} />);
      expect(container.querySelectorAll("[data-mark='swing']")).toHaveLength(3);
      expect(container.textContent).not.toContain("Status: not computed");
      if (source === "fixture") expect(container.textContent).toContain("illustrative fixture bars");
      unmount();
    }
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
      <Tornado source="group_sobol" bars={[]} />,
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

const spyErrors = () => vi.spyOn(console, "error").mockImplementation(() => {});

describe("charts with hostile input", () => {
  it("dot and whisker draws no broken geometry for a NaN median and still lists the row", () => {
    const { container } = render(<DotWhisker rows={[{ label: "Bad", median: NaN, p10: 1, p90: 5 }, ...dw]} />);
    expect(container.innerHTML).not.toContain("NaN");
    expect(container.textContent).toContain("Bad");
    expect(container.textContent).toContain("No value");
    expect(container.querySelectorAll("[data-mark='median']")).toHaveLength(2);
  });

  it("curve with arrays shorter than years draws no NaN", () => {
    const { container } = render(<BuildOutCurve years={[2027, 2030, 2035]} median={[10, 40]} p10={[5, 20]} p90={[15]} />);
    expect(container.innerHTML).not.toContain("NaN");
    expect(container.innerHTML).not.toContain("undefined");
  });

  it("funnel with a NaN or negative value draws no NaN and no bar for it", () => {
    const { container } = render(<Funnel stages={[{ label: "A", value: 100 }, { label: "B", value: NaN }, { label: "C", value: -4 }]} />);
    expect(container.innerHTML).not.toContain("NaN");
    expect(container.querySelectorAll("[data-mark='stage']")).toHaveLength(1);
    expect(container.textContent).toContain("No value");
  });

  it("tornado with a NaN low draws no NaN and sorts it last", () => {
    const { container } = render(<Tornado source="group_sobol" bars={[{ label: "Bad", low: NaN, high: 5, base: 3 }, ...bars]} />);
    expect(container.innerHTML).not.toContain("NaN");
    const order = Array.from(container.querySelectorAll("[data-mark='swing']")).map((e) => e.getAttribute("data-label"));
    expect(order).toEqual(["Large", "Mid", "Small"]);
    expect(container.textContent).toContain("Bad");
  });

  it("duplicate labels and years raise no React key errors and keep every mark", () => {
    const err = spyErrors();
    const d = render(<DotWhisker rows={[dw[0], dw[0]]} />);
    expect(d.container.querySelectorAll("[data-mark='median']")).toHaveLength(2);
    const t = render(<Tornado source="group_sobol" bars={[bars[0], bars[0]]} />);
    expect(t.container.querySelectorAll("[data-mark='swing']")).toHaveLength(2);
    const f = render(<Funnel stages={[stages[0], stages[0]]} />);
    expect(f.container.querySelectorAll("[data-mark='stage']")).toHaveLength(2);
    const c = render(<BuildOutCurve years={[2030, 2030, 2031]} median={[1, 2, 3]} p10={[0, 1, 2]} p90={[2, 3, 4]} />);
    expect(c.container.querySelectorAll("[data-mark='median']")).toHaveLength(3);
    expect(err).not.toHaveBeenCalled();
    err.mockRestore();
  });

  it("funnel with twelve stages never gives a stage an invalid opacity", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ label: `S${i}`, value: 1000 - i * 50 }));
    const { container } = render(<Funnel stages={many} />);
    container.querySelectorAll("[data-mark='stage']").forEach((r) => {
      const o = r.getAttribute("opacity");
      expect(o === null || Number(o) >= 0.5).toBe(true);
    });
  });

  it("long labels are shortened with the full text in a title", () => {
    const long = "A very long input name that would otherwise run into the plot area";
    const { container } = render(<Tornado source="group_sobol" bars={[{ label: long, low: 1, high: 3, base: 2 }]} />);
    const lab = container.querySelector("text.lab");
    expect((lab?.firstChild?.textContent ?? "").length).toBeLessThan(long.length);
    expect(lab?.querySelector("title")?.textContent).toBe(long);
  });
});

describe("charts follow the accepted prototype", () => {
  it("dot and whisker uses accent-dark, right-aligned labels, value text and grid lines", () => {
    const { container } = render(<DotWhisker rows={dw} />);
    expect(container.querySelector("[data-mark='whisker']")?.getAttribute("stroke")).toBe("var(--accent-dark)");
    expect(container.querySelector("text.lab")?.getAttribute("text-anchor")).toBe("end");
    expect(container.querySelectorAll("text.val").length).toBe(2);
    expect(container.querySelectorAll(".grid line").length).toBeGreaterThan(1);
    expect(container.querySelector("svg")?.innerHTML).not.toMatch(/font-size/);
  });

  it("dot and whisker median circle keeps the accent-dark edge at width 2 with no surface ring", () => {
    const { container } = render(<DotWhisker rows={dw} />);
    const dot = container.querySelector("[data-mark='median']");
    expect(dot?.getAttribute("stroke")).toBe("var(--accent-dark)");
    expect(dot?.getAttribute("stroke-width")).toBe("2");
    expect(dot?.getAttribute("r")).toBe("6");
  });

  it("funnel uses ramp-5 bars, an accent-dark last stage, inside values and a linear scale (ARCH-21; V30 B4)", () => {
    const { container } = render(<Funnel stages={[{ label: "A", value: 1000 }, { label: "B", value: 500 }, { label: "C", value: 100 }]} />);
    const bars = Array.from(container.querySelectorAll("[data-mark='stage']"));
    expect(bars[0].getAttribute("fill")).toBe("var(--ramp-5)");
    expect(bars[2].getAttribute("fill")).toBe("var(--accent-dark)");
    const w = bars.map((b) => Number(b.getAttribute("width")));
    expect(w[1] / w[0]).toBeCloseTo(0.5, 2);
    expect(w[2] / w[0]).toBeCloseTo(0.1, 2);
    expect(container.querySelector("text.val")?.getAttribute("style")).toContain("--accent-on");
    expect(container.textContent).toContain("linear scale");
    expect(container.textContent).not.toContain("log scale");
  });

  it("funnel: a tiny positive stage stays visible, a zero stage draws no width, and no text reads 0 homes (ARCH-21; V30 B4)", () => {
    const { container } = render(<Funnel stages={[{ label: "All parcels", value: 1000000 }, { label: "Eligible", value: 3 }, { label: "Feasible", value: 0 }]} />);
    const w = Array.from(container.querySelectorAll("[data-mark='stage']")).map((r) => Number(r.getAttribute("width")));
    expect(w[1]).toBeGreaterThanOrEqual(2);
    expect(w[2]).toBe(0);
    expect(container.textContent).not.toMatch(/\b0 homes?\b/);
    expect(container.innerHTML).not.toContain("NaN");
  });

  it("tornado draws two halves in ramp-5 and ramp-6 (both >= 3:1 data ink, V30 WP3) around a dashed accent-dark base line", () => {
    const { container } = render(<Tornado source="group_sobol" bars={bars} />);
    const g = container.querySelector("[data-mark='swing']");
    const fills = Array.from(g?.querySelectorAll("rect") ?? []).map((r) => r.getAttribute("fill"));
    expect(fills).toEqual(["var(--ramp-5)", "var(--ramp-6)"]);
    const base = container.querySelector("line[stroke-dasharray]");
    expect(base?.getAttribute("stroke")).toBe("var(--accent-dark)");
    expect(base?.getAttribute("stroke-width")).toBe("1.5");
    expect(container.querySelectorAll("text.val").length).toBeGreaterThan(5);
  });

  it("curve band is a light accent wash with grid lines", () => {
    const { container } = render(<BuildOutCurve {...curve} />);
    const band = container.querySelector("[data-mark='band']");
    expect(band?.getAttribute("fill")).toBe("var(--accent)");
    expect(Number(band?.getAttribute("opacity"))).toBeLessThanOrEqual(0.3);
    expect(container.querySelectorAll(".grid line").length).toBeGreaterThan(1);
  });

  it("frame has a panel with an h3 title and a toggle with a list icon", () => {
    const { container } = render(<Funnel stages={stages} />);
    expect(container.querySelector(".panel h3")?.textContent).toContain("Funnel by stage");
    const btn = screen.getByRole("button", { name: "Show as table" });
    expect(btn.querySelector("svg")).not.toBeNull();
    expect(btn.className).toContain("astable-toggle");
  });
});
