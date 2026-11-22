// Tests for the phone top bar's section menu (WCAG 1.4.10 at 320 px): a disclosure button that is hidden until keyboard focus, whose
// panel holds the D1 top bar's sections and theme button under the same roles and names. Session F2r (WP-B) made it, tests first.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { SHELL } from "../content/shell";
import { PhoneTopBar, toggleTheme } from "../kit/PublicBars";

const nav = [
  { id: "questions", label: SHELL.nav.questions, href: "/", current: true },
  { id: "d2", label: SHELL.nav.results, href: "/fl/hb/r?view=map" },
  { id: "d5", label: SHELL.nav.rules, href: "/fl/hb/r/rules" },
  null,
  { id: "d7", label: SHELL.nav.reproduce, href: "/fl/hb/r/reproduce" },
];
const menu = { label: SHELL.menuLabel, navLabel: SHELL.mainNav, nav, theme: { label: SHELL.themeLabel, onToggle: toggleTheme } };

afterEach(() => document.documentElement.removeAttribute("data-theme"));

describe("PhoneTopBar section menu", () => {
  it("renders no menu without the prop (old output kept)", () => {
    const { container } = render(<PhoneTopBar />);
    expect(container.querySelector(".ps-pmenu")).toBeNull();
  });

  it("is a named native button with aria-expanded false and no panel while closed", () => {
    render(<PhoneTopBar menu={menu} />);
    const btn = screen.getByRole("button", { name: SHELL.menuLabel });
    expect(btn.tagName).toBe("BUTTON");
    expect(btn.getAttribute("type")).toBe("button");
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(btn.getAttribute("aria-controls")).toBeTruthy();
    expect(screen.queryByRole("link", { name: SHELL.nav.results })).toBeNull();
    expect(screen.queryByRole("button", { name: SHELL.themeLabel })).toBeNull();
  });

  it("opens to the desktop section links and theme button with the 1280 px names, in order after the button", () => {
    const { container } = render(<PhoneTopBar menu={menu} />);
    const btn = screen.getByRole("button", { name: SHELL.menuLabel });
    act(() => btn.click());
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    const panel = document.getElementById(btn.getAttribute("aria-controls") as string) as HTMLElement;
    expect(panel).not.toBeNull();
    expect(panel.getAttribute("aria-label")).toBe(SHELL.mainNav);
    const links = [...panel.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("href")]);
    expect(links).toEqual([[SHELL.nav.questions, "/"], [SHELL.nav.results, "/fl/hb/r?view=map"], [SHELL.nav.rules, "/fl/hb/r/rules"], [SHELL.nav.reproduce, "/fl/hb/r/reproduce"]]);
    expect(panel.querySelector("a")?.getAttribute("aria-current")).toBe("page");
    const theme = screen.getByRole("button", { name: SHELL.themeLabel });
    expect(theme.getAttribute("aria-pressed")).toBe("false");
    // Tab order: the panel follows the button in the DOM, so the items come next.
    const focusables = [...container.querySelectorAll("a,button")];
    expect(focusables.indexOf(btn)).toBeLessThan(focusables.indexOf(panel.querySelector("a") as Element));
  });

  it("theme button flips the theme and its pressed state", () => {
    render(<PhoneTopBar menu={menu} />);
    act(() => screen.getByRole("button", { name: SHELL.menuLabel }).click());
    const theme = screen.getByRole("button", { name: SHELL.themeLabel });
    act(() => theme.click());
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(theme.getAttribute("aria-pressed")).toBe("true");
  });

  it("Escape closes the panel and returns focus to the button, from an item or the button", () => {
    render(<PhoneTopBar menu={menu} />);
    const btn = screen.getByRole("button", { name: SHELL.menuLabel });
    act(() => btn.click());
    const link = screen.getByRole("link", { name: SHELL.nav.rules });
    link.focus();
    fireEvent.keyDown(link, { key: "Escape" });
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(btn);
    expect(screen.queryByRole("link", { name: SHELL.nav.rules })).toBeNull();
    act(() => btn.click());
    fireEvent.keyDown(btn, { key: "Escape" });
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(btn);
  });

  it("the button toggles closed again", () => {
    render(<PhoneTopBar menu={menu} />);
    const btn = screen.getByRole("button", { name: SHELL.menuLabel });
    act(() => btn.click());
    act(() => btn.click());
    expect(btn.getAttribute("aria-expanded")).toBe("false");
  });
});
