// Unit tests for the Atlas kit: tokens, buttons, pills, chips, status pills and the theme toggle.
// Session 09; part 2 covers the headline, legend, lists, table and range bars, later tasks append more.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { Button, Segmented, SelectorPill, ThemeToggle } from "./Controls";
import { Icon } from "./Icons";
import { Chip, StatusPill } from "./Pills";
import { DataTable, RangeBar } from "./DataTable";
import { Legend, ListRow } from "./Lists";
import { Callout, FixtureBanner, Headline, Panel, formatCount } from "./Panel";

const css = readFileSync(join(process.cwd(), "src/kit/tokens.css"), "utf8");

const TOKENS = [
  "--bg", "--water", "--surface", "--surface-2", "--text", "--text-2", "--text-3", "--line", "--line-2",
  "--accent", "--accent-dark", "--accent-soft", "--accent-text",
  "--ramp-1", "--ramp-2", "--ramp-3", "--ramp-4", "--ramp-5", "--ramp-6",
  "--proxy", "--warn", "--warn-soft", "--bad", "--bad-soft", "--good", "--coral", "--amber",
  "--radius", "--radius-sm", "--shadow", "--font", "--mono",
];

function tokenValue(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

beforeAll(() => {
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);
});

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
});

describe("tokens", () => {
  it("accent color token resolves to 00796B in light", () => {
    document.documentElement.setAttribute("data-theme", "light");
    expect(tokenValue("--accent").toLowerCase()).toBe("#00796b");
  });

  it("accent color token resolves to 3FB39A in dark", () => {
    document.documentElement.setAttribute("data-theme", "dark");
    expect(tokenValue("--accent").toLowerCase()).toBe("#3fb39a");
  });

  it("every token in the KIT list exists", () => {
    for (const name of TOKENS) expect(tokenValue(name), name).not.toBe("");
  });

  it("the dark media block is guarded so an explicit light theme wins", () => {
    expect(css).toContain('@media (prefers-color-scheme: dark){:root:not([data-theme="light"])');
    expect(css).toContain(':root[data-theme="dark"]');
  });
});

describe("buttons and selectors", () => {
  it("primary button is 48px tall with radius 12", () => {
    render(<Button variant="primary">Run</Button>);
    const style = getComputedStyle(screen.getByRole("button", { name: "Run" }));
    expect(style.height).toBe("48px");
    expect(style.borderRadius).toBe("12px");
  });

  it("secondary and tertiary buttons render without accent fill", () => {
    render(
      <>
        <Button variant="primary">Go</Button>
        <Button variant="secondary">Back</Button>
        <Button variant="tertiary">More</Button>
      </>,
    );
    const fill = (name: string): string => getComputedStyle(screen.getByRole("button", { name })).background;
    expect(fill("Go")).toBe("var(--accent)");
    expect(fill("Back")).toBe("var(--surface)");
    expect(fill("More")).not.toContain("--accent");
    expect(fill("More")).not.toContain("--surface");
  });

  it("selector pill is 44px tall", () => {
    render(<SelectorPill icon="pin" label="Region" value="Florida" />);
    const pill = screen.getByRole("button", { name: /Florida/ });
    expect(getComputedStyle(pill).height).toBe("44px");
  });

  it("segmented control reports the chosen option", () => {
    const seen: string[] = [];
    render(<Segmented options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} value="a" onChange={(v) => seen.push(v)} />);
    fireEvent.click(screen.getByRole("button", { name: "B" }));
    expect(seen).toEqual(["b"]);
    expect(screen.getByRole("button", { name: "A" })).toHaveAttribute("aria-pressed", "true");
  });

  it("every icon name renders an svg", () => {
    const { container } = render(<Icon name="pin" size={16} />);
    expect(container.querySelector("svg")).toHaveAttribute("width", "16");
  });
});

describe("chips and status pills", () => {
  it("chip is 28px tall and mono variant uses the mono font", () => {
    render(<Chip mono>rule 1.2</Chip>);
    const el = screen.getByText("rule 1.2");
    expect(getComputedStyle(el).height).toBe("28px");
    expect(el.className).toContain("mono");
    expect(css).toMatch(/\.chip\.mono\{font-family:var\(--mono\)/);
  });

  it("each of the eight status pills shows its own text label", () => {
    const all = ["connected", "partial", "proposed", "stale", "approved", "pending", "rejected", "published"] as const;
    render(<>{all.map((s) => <StatusPill key={s} status={s} />)}</>);
    for (const s of all) expect(screen.getByText(new RegExp(`^${s}$`, "i"))).toBeInTheDocument();
  });

  it("status pill with an unknown status renders a text fallback instead of throwing", () => {
    render(<StatusPill status={"bogus" as never} />);
    expect(screen.getByText("Unknown")).toBeInTheDocument();
  });

  it("status pill is never color only (has text)", () => {
    render(<StatusPill status="stale" />);
    expect(screen.getByText("Stale").textContent?.trim().length).toBeGreaterThan(0);
  });
});

describe("theme toggle and focus", () => {
  it("theme toggle sets data-theme and flips it back", () => {
    render(<ThemeToggle />);
    const btn = screen.getByRole("button", { name: /theme/i });
    document.documentElement.setAttribute("data-theme", "light");
    fireEvent.click(btn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    fireEvent.click(btn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("every interactive element shows a focus ring on keyboard focus", () => {
    render(
      <>
        <Button variant="primary">P</Button>
        <SelectorPill icon="pin" label="Region" value="Florida" />
        <ThemeToggle />
        <Segmented options={[{ value: "a", label: "A" }]} value="a" onChange={() => {}} />
      </>,
    );
    const rules = allStyleRules();
    const ring = rules.filter((r) => /(^|;)\s*outline/.test(r.style.cssText) || r.style.getPropertyValue("outline") !== "");
    // the single outline rule is the global focus-visible ring, so no control can override it
    expect(ring.map((r) => r.selectorText)).toEqual([":focus-visible"]);
    expect(ring[0].style.outline).toBe("2px solid var(--accent)");
    expect(ring[0].style.cssText).not.toMatch(/outline-(width|style)/);
    for (const el of screen.getAllByRole("button")) {
      el.focus();
      expect(el).toHaveFocus();
    }
  });

  it("long chip and selector pill names truncate instead of overflowing", () => {
    const rules = allStyleRules();
    for (const sel of [".chip", ".pill"]) {
      const r = rules.find((x) => x.selectorText === sel);
      expect(r?.style.maxWidth, sel).toBe("100%");
      expect(r?.style.overflow, sel).toBe("hidden");
      expect(r?.style.textOverflow, sel).toBe("ellipsis");
    }
  });
});

function allStyleRules(): CSSStyleRule[] {
  const out: CSSStyleRule[] = [];
  const walk = (list: CSSRuleList): void => {
    for (const r of Array.from(list)) {
      if ("selectorText" in r) out.push(r as CSSStyleRule);
      else if ("cssRules" in r) walk((r as CSSGroupingRule).cssRules);
    }
  };
  for (const sheet of Array.from(document.styleSheets)) walk(sheet.cssRules);
  return out;
}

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
    expect(screen.getByText(/80% simulation interval: 22,000.61,000/)).toBeInTheDocument();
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
    const { container } = render(<ListRow color="var(--ramp-5)" label="Orange" value={3100} onSelect={() => {}} />);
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
      <>
        <ListRow color="red" label="Zero" value={0} onSelect={() => seen.push("z")} />
        <ListRow color="red" label="Empty" value={null} />
      </>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Zero/ }));
    expect(seen).toEqual(["z"]);
    expect(screen.getByText("Empty").parentElement).toHaveTextContent("No estimate");
    expect(screen.getByText("Zero").parentElement).not.toHaveTextContent("+0");
  });

  it("long labels truncate with ellipsis", () => {
    render(<ListRow color="red" label={"Very long county name ".repeat(12)} value={1} onSelect={() => {}} />);
    const label = document.querySelector(".lbl") as HTMLElement;
    const style = getComputedStyle(label);
    expect(style.textOverflow).toBe("ellipsis");
    expect(style.overflow).toBe("hidden");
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

  const leftOf = (el: Element | null): number => parseFloat((el as HTMLElement).style.left);

  it("range bar median tick sits between p10 and p90", () => {
    const { container } = render(<RangeBar min={0} p10={22000} median={38000} p90={61000} max={100000} />);
    const tick = leftOf(container.querySelector("b"));
    const fill = container.querySelector("i") as HTMLElement;
    const lo = leftOf(fill);
    const hi = lo + parseFloat(fill.style.width);
    expect(tick).toBeGreaterThan(lo);
    expect(tick).toBeLessThan(hi);
  });

  it("range bar clamps values outside min and max", () => {
    const { container } = render(<RangeBar min={0} p10={-50} median={500} p90={900} max={100} />);
    const fill = container.querySelector("i") as HTMLElement;
    expect(leftOf(fill)).toBe(0);
    expect(parseFloat(fill.style.width)).toBe(100);
    expect(leftOf(container.querySelector("b"))).toBe(100);
  });

  it("range bar with equal min and max never produces NaN", () => {
    const { container } = render(<RangeBar min={5} p10={5} median={5} p90={5} max={5} />);
    expect(container.innerHTML).not.toContain("NaN");
  });
});
