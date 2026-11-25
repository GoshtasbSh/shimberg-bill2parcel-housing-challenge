// Tests for the theme choice (team lead 2026-11-25: "I never can see any light"; the workbench only followed the system setting). The
// choice is Light, Dark or System, remembered in this browser, and applied to the root before the page draws.
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { applyStoredTheme, setThemeChoice, themeChoice } from "./theme";
import { ThemeSwitch } from "./ThemeSwitch";

afterEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

describe("theme choice", () => {
  it("defaults to System, which leaves the root to the system setting", () => {
    expect(themeChoice()).toBe("system");
    applyStoredTheme();
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("Light and Dark are set on the root and remembered", () => {
    setThemeChoice("light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    document.documentElement.removeAttribute("data-theme");
    applyStoredTheme();
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    setThemeChoice("system");
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("the switch offers Light, Dark and System and shows the current one", () => {
    render(<ThemeSwitch />);
    fireEvent.click(screen.getByRole("button", { name: "Light" }));
    expect(screen.getByRole("button", { name: "Light" }).getAttribute("aria-pressed")).toBe("true");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    fireEvent.click(screen.getByRole("button", { name: "Dark" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});
