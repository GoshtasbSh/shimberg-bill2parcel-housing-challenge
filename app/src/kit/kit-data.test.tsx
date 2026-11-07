// Unit tests for the headline, callout, banner, legend, list rows, data table and range bars.
// Session 09; split from kit.test.tsx to keep both test files short.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import { DataTable, RangeBar } from "./DataTable";
import { Legend, List, ListRow } from "./Lists";
import { Callout, FixtureBanner, Headline, Panel, formatCount } from "./Panel";

const css = readFileSync(join(process.cwd(), "src/kit/tokens.css"), "utf8");

beforeAll(() => {
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);
});

const headlineProps = {
  label: "Statewide impact",
  context: "Florida · ADU by right · 5 years",
  caption: "Extra homes authorized over 5 years",
  p10: 22000,
  p90: 61000,
  comparison: "Compared with current rules.",
};

function bigText(container: HTMLElement): string {
  return container.querySelector(".big")?.textContent ?? "";
}

describe("headline", () => {
  it("headline formats 31000 as +31,000 with a thousands separator", () => {
    const { container } = render(<Headline {...headlineProps} value={31000} />);
    expect(bigText(container)).toBe("+31,000");
  });

  it("headline shows the 80% simulation interval line and Compared with current rules", () => {
    render(<Headline {...headlineProps} value={31000} />);
    expect(screen.getByText(/80% simulation interval: 22,000–61,000/)).toBeInTheDocument();
    expect(screen.getByText("Compared with current rules.")).toBeInTheDocument();
    expect(screen.getByText("Statewide impact")).toBeInTheDocument();
  });

  it("zero renders as 0 not +0", () => {
    const { container } = render(<Headline {...headlineProps} value={0} p10={0} p90={0} />);
    expect(bigText(container)).toBe("0");
    expect(formatCount(0)).toBe("0");
  });

  it("null renders as No estimate never zero", () => {
    const { container } = render(<Headline {...headlineProps} value={null} p10={null} p90={null} />);
    expect(bigText(container)).toBe("No estimate");
    expect(container.textContent).not.toMatch(/NaN|\b0\b/);
    expect(formatCount(null)).toBe("No estimate");
    expect(formatCount(Number.NaN)).toBe("No estimate");
  });

  it("negative values keep a minus sign", () => {
    const { container } = render(<Headline {...headlineProps} value={-1200} />);
    expect(bigText(container)).toBe("-1,200");
    expect(formatCount(-1200)).toBe("-1,200");
  });

  it("huge values keep separators", () => {
    const { container } = render(<Headline {...headlineProps} value={1234567890} />);
    expect(bigText(container)).toBe("+1,234,567,890");
  });
});

describe("panel, callout and fixture banner", () => {
  it("floating panels carry the floating class and plain panels do not", () => {
    const { container } = render(
      <>
        <Panel floating>a</Panel>
        <Panel>b</Panel>
      </>,
    );
    const panels = container.querySelectorAll(".panel");
    expect(panels[0]).toHaveClass("floating");
    expect(panels[1]).not.toHaveClass("floating");
  });

  it("callout shows its title as text so tone is never color only", () => {
    render(<Callout tone="warn" title="Proxy zoning">Sixty counties use a proxy.</Callout>);
    expect(screen.getByText("Proxy zoning")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveClass("warn");
  });

  it("fixture banner is absent when fixture is false", () => {
    const { container, rerender } = render(<FixtureBanner fixture={false} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<FixtureBanner fixture />);
    expect(screen.getByRole("status")).toHaveTextContent(/illustrative/i);
  });

  it("fixture banner is a 28px flex strip on surface-2 with 12px text-2 copy and a bold lead", () => {
    render(<FixtureBanner fixture />);
    const s = getComputedStyle(screen.getByRole("status"));
    expect(s.display).toBe("flex");
    expect(s.height).toBe("28px");
    expect(s.fontSize).toBe("12px");
    expect(s.backgroundColor).not.toBe("");
    expect(s.textAlign).not.toBe("center");
    const lead = screen.getByRole("status").querySelector("b") as HTMLElement;
    expect(lead.textContent).toMatch(/^Illustrative/);
    expect(getComputedStyle(lead).fontWeight).toBe("600");
  });

  it("headline interval text has no em dash and uses an en dash range", () => {
    const { container } = render(<Headline {...headlineProps} value={31000} />);
    expect(container.textContent).not.toMatch(/\u2014/);
    expect(container.textContent).toMatch(/\d\u2013\d/);
  });

  it("list, table and range bar rules are scoped so a bare row or table is untouched", () => {
    const selectors = Array.from(document.styleSheets).flatMap((s) => Array.from(s.cssRules)).map((r) => (r as CSSStyleRule).selectorText ?? "");
    const bare = selectors.flatMap((x) => x.split(",")).map((x) => x.trim()).filter((x) => /^(\.row|table|th|td)\b/.test(x));
    expect(bare).toEqual([]);
    const { container } = render(<div className="row">top bar</div>);
    expect(getComputedStyle(container.firstElementChild as Element).minHeight).not.toBe("48px");
    const { container: c2 } = render(<RangeBar min={0} p10={1} median={2} p90={3} max={4} />);
    expect(getComputedStyle(c2.querySelector(".rb") as Element).maxWidth).not.toBe("100%");
  });
});

describe("legend and list rows", () => {
  const classes = [{ color: "var(--ramp-6)", label: "5,000 or more" }, { color: "var(--ramp-2)", label: "Fewer than 50" }];

  it("legend shows the hatched proxy swatch with the proxy county count", () => {
    const { container } = render(<Legend title="Extra homes by county" classes={classes} proxyCount={60} />);
    expect(container.querySelector(".sw2.hatch")).not.toBeNull();
    expect(screen.getByText("Proxy zoning (60 counties)")).toBeInTheDocument();
    expect(screen.getByText("5,000 or more")).toBeInTheDocument();
  });

  it("legend shows both the hatch and the no estimate fill when both are set", () => {
    const { container } = render(<Legend title="t" classes={classes} proxyCount={60} noEstimate />);
    expect(container.querySelector(".sw2.hatch")).not.toBeNull();
    expect(container.querySelector(".sw2.none")).not.toBeNull();
    expect(screen.getByText("No estimate")).toBeInTheDocument();
  });

  it("legend omits the hatch when there are no proxy counties", () => {
    const { container } = render(<Legend title="t" classes={classes} />);
    expect(container.querySelector(".sw2.hatch")).toBeNull();
  });

  it("list row is 48px with a dot, label, tabular value and chevron", () => {
    const { container } = render(<List><ListRow color="var(--ramp-5)" label="Orange" value={3100} onSelect={() => {}} /></List>);
    const row = screen.getByRole("button", { name: /Orange/ });
    expect(getComputedStyle(row).minHeight).toBe("48px");
    expect(container.querySelector(".dot")).not.toBeNull();
    expect(row).toHaveTextContent("+3,100");
    expect(getComputedStyle(container.querySelector(".v") as Element).fontVariantNumeric).toBe("tabular-nums");
    expect(container.querySelector("svg")).not.toBeNull();
  });

  it("list row calls onSelect and shows 0 and No estimate correctly", () => {
    const seen: string[] = [];
    render(
      <List>
        <ListRow color="red" label="Zero" value={0} onSelect={() => seen.push("z")} />
        <ListRow color="red" label="Empty" value={null} />
      </List>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Zero/ }));
    expect(seen).toEqual(["z"]);
    expect(screen.getByText("Empty").parentElement).toHaveTextContent("No estimate");
    expect(screen.getByText("Zero").parentElement).not.toHaveTextContent("+0");
  });

  // F1 WP2: superseded by RUNBOOK-v3 section 5.0 1.4.12 (no clipped text under text spacing): long labels wrap, never clip (TEAM NOTE).
  it("long labels wrap instead of clipping", () => {
    render(<List><ListRow color="red" label={"Very long county name ".repeat(12)} value={1} onSelect={() => {}} /></List>);
    const label = document.querySelector(".lbl") as HTMLElement;
    const style = getComputedStyle(label);
    expect(style.overflowWrap).toBe("anywhere");
    expect(style.overflow).not.toBe("hidden");
    expect(style.whiteSpace).not.toBe("nowrap");
  });
});

describe("table and range bars", () => {
  const columns = [{ key: "county", label: "County" }, { key: "homes", label: "Extra homes", numeric: true }];

  it("table header is uppercase 12px and rows are 44px", () => {
    const { container } = render(
      <DataTable caption="Counties" columns={columns} rows={[{ county: "Orange", homes: 3100 }, { county: "Lee", homes: null }]} />,
    );
    const th = container.querySelector("th") as HTMLElement;
    expect(getComputedStyle(th).textTransform).toBe("uppercase");
    expect(getComputedStyle(th).fontSize).toBe("12px");
    expect(getComputedStyle(container.querySelector("td") as HTMLElement).height).toBe("44px");
    expect(screen.getByText("3,100")).toHaveClass("num");
    expect(screen.getByText("No estimate")).toBeInTheDocument();
  });

  it("table keeps a caption for screen readers", () => {
    render(<DataTable caption="Counties" columns={columns} rows={[]} />);
    expect(screen.getByRole("table", { name: "Counties" })).toBeInTheDocument();
  });

  // F1 WP2: the range bar is the Figma SVG (rect x/width in %), so positions are read from the rect attributes.
  const leftOf = (el: Element | null): number => parseFloat((el as Element).getAttribute("x") ?? "NaN");

  it("range bar median tick sits between p10 and p90", () => {
    const { container } = render(<RangeBar min={0} p10={22000} median={38000} p90={61000} max={100000} />);
    const tick = leftOf(container.querySelector(".rb-med"));
    const fill = container.querySelector(".rb-bar") as Element;
    const lo = leftOf(fill);
    const hi = lo + parseFloat(fill.getAttribute("width") ?? "NaN");
    expect(tick).toBeGreaterThan(lo);
    expect(tick).toBeLessThan(hi);
  });

  it("range bar clamps values outside min and max", () => {
    const { container } = render(<RangeBar min={0} p10={-50} median={500} p90={900} max={100} />);
    const fill = container.querySelector(".rb-bar") as Element;
    expect(leftOf(fill)).toBe(0);
    expect(parseFloat(fill.getAttribute("width") ?? "NaN")).toBe(100);
    expect(leftOf(container.querySelector(".rb-med"))).toBe(100);
  });

  it("range bar with equal min and max never produces NaN", () => {
    const { container } = render(<RangeBar min={5} p10={5} median={5} p90={5} max={5} />);
    expect(container.innerHTML).not.toContain("NaN");
  });
});
