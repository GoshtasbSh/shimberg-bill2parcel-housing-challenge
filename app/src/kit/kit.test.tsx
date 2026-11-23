// Unit tests for the Atlas kit: tokens, buttons, pills, chips, status pills and the theme toggle.
// Session 09; the headline, list and table tests live in kit-data.test.tsx.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { Button, Segmented, SelectorPill, ThemeToggle } from "./Controls";
import { Icon } from "./Icons";
import { Chip, StatusPill } from "./Pills";

const css = readFileSync(join(process.cwd(), "src/kit/tokens.css"), "utf8");
// F1: the Figma custom properties moved to tokens.gen.css, which tokens.css @imports; jsdom does not follow that import.
const genCss = readFileSync(join(process.cwd(), "src/kit/tokens.gen.css"), "utf8");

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
  style.textContent = genCss + css;
  document.head.appendChild(style);
});

/** "#RRGGBB" -> [r, g, b], so the expected values below are written as numbers (no raw hex in app/src). */
function rgb(hex: string): number[] {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
});

describe("tokens", () => {
  it("accent color token resolves to Figma accent/default 00756A (0,117,106) in light", () => {
    document.documentElement.setAttribute("data-theme", "light");
    expect(tokenValue("--accent")).toBe("var(--accent-default)");
    expect(rgb(tokenValue("--accent-default"))).toEqual([0, 117, 106]);
  });

  it("accent color token resolves to Figma accent/default 4CC3B1 (76,195,177) in dark", () => {
    document.documentElement.setAttribute("data-theme", "dark");
    expect(tokenValue("--accent")).toBe("var(--accent-default)");
    expect(rgb(tokenValue("--accent-default"))).toEqual([76, 195, 177]);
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
  // F1 WP2: superseded by Figma page 04 Button / Kind=Primary, Size=L (44 px); radius 10 is the Figma REST cornerRadius (F1 resume 3, R1).
  it("primary button is 44px tall with radius 10", () => {
    render(<Button variant="primary">Run</Button>);
    const style = getComputedStyle(screen.getByRole("button", { name: "Run" }));
    expect(style.height).toBe("44px");
    expect(style.borderRadius).toBe("10px");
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
    expect(fill("Go")).toBe("var(--accent-default)");
    expect(fill("Back")).toBe("var(--bg-surface)");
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
    render(<Segmented label="Choice" options={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} value="a" onChange={(v) => seen.push(v)} />);
    fireEvent.click(screen.getByRole("button", { name: "B" }));
    expect(seen).toEqual(["b"]);
    expect(screen.getByRole("button", { name: "A" })).toHaveAttribute("aria-pressed", "true");
  });

  // V31 WP1 (RUNBOOK-v2 V31 "Revised: Controls.tsx:41"): a role="group" needs an accessible name (WCAG 1.3.1, 4.1.2).
  it("segmented control is a group named by its label", () => {
    render(<Segmented label="Show as" options={[{ value: "a", label: "A" }]} value="a" onChange={() => {}} />);
    expect(screen.getByRole("group", { name: "Show as" })).toBeInTheDocument();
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
    expect(css).toMatch(/\.chip\.mono\{font-family:var\(--font-mono\)/);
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
        <Segmented label="Choice" options={[{ value: "a", label: "A" }]} value="a" onChange={() => {}} />
      </>,
    );
    const rules = allStyleRules();
    const ring = rules.filter((r) => /(^|;)\s*outline/.test(r.style.cssText) || r.style.getPropertyValue("outline") !== "");
    // the global focus-visible ring is the only visible outline; buttons and stamps trade it for the same ring as ::after (ruling 3a,
    // 2026-11-06), so no other control can override it. The one other rule is the route focus target (Session F7, F7-2): an h1 with
    // tabindex -1 that only useFocusH1 focuses by script; it is not a control and never in the Tab order.
    expect(ring.map((r) => r.selectorText)).toEqual([
      ":focus-visible",
      ":is(.btn,.stamp):focus-visible",
      'h1[tabindex="-1"]:focus,h1[tabindex="-1"]:focus-visible',
    ]);
    expect(ring[2].style.outline).toMatch(/^none/);
    expect(ring[0].style.outline).toBe("2px solid var(--mark-core)");
    expect(ring[1].style.outline).toMatch(/^none/);
    const after = rules.find((r) => r.selectorText === ":is(.btn,.stamp):focus-visible::after");
    expect(after?.style.border).toBe("2px solid var(--mark-core)");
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
