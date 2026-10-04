// Unit tests for the gallery page: every kit part is present, both themes show, one primary button per screen, numbers are labeled illustrative.
// Session 09; the gallery renders on the desktop path in jsdom unless a test fakes a phone viewport.
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Gallery from "./Gallery";

function fakePhone(): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width"),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Gallery", () => {
  it("gallery renders every kit component", () => {
    const { container } = render(<Gallery />);
    const parts = [
      "header",
      "aside[aria-label='Project summary']",
      ".btn.primary",
      ".btn.secondary",
      ".btn.tertiary",
      ".pill",
      ".seg",
      ".chip",
      ".st",
      ".panel",
      ".impact",
      ".callout",
      ".legend",
      ".list .row",
      ".tablewrap table",
      ".rb",
      "svg.flmap",
      "[data-testid='g-topbar']",
      "[data-testid='g-impact-card']",
      "[data-testid='g-legend']",
      "[data-testid='g-county-list']",
      "[data-testid='g-runs-header']",
      "[data-testid='g-rail']",
    ];
    for (const selector of parts) expect(container.querySelector(selector), selector).not.toBeNull();
    for (const title of ["Build-out over time", "Median with 80% interval", "Funnel by stage", "Sensitivity"]) {
      expect(container.textContent, title).toContain(title);
    }
  });

  it("gallery shows the phone sheet and bottom nav instead of the rail on a phone", () => {
    fakePhone();
    const { container } = render(<Gallery />);
    expect(container.querySelector("[data-testid='g-phone-chrome'] nav")).not.toBeNull();
    expect(container.querySelector("[data-testid='sheet']")).not.toBeNull();
    expect(container.querySelector("[data-testid='g-rail']")).toBeNull();
  });

  it("gallery has both a light and a dark section", () => {
    const { container } = render(<Gallery />);
    expect(container.querySelector("[data-demo-theme='light']")).not.toBeNull();
    expect(container.querySelector("[data-demo-theme='dark']")).not.toBeNull();
  });

  it("exactly one primary button appears per gallery screen section", () => {
    const { container } = render(<Gallery />);
    const screens = container.querySelectorAll("[data-gallery-screen]");
    expect(screens.length).toBeGreaterThanOrEqual(3);
    for (const screen of screens) expect(screen.querySelectorAll(".btn.primary")).toHaveLength(1);
    expect(container.querySelectorAll(".btn.primary")).toHaveLength(screens.length);
  });

  it("all illustrative numbers carry the illustrative label", () => {
    const { container } = render(<Gallery />);
    const withNumbers = container.querySelectorAll("[data-fixture]");
    expect(withNumbers.length).toBeGreaterThanOrEqual(5);
    for (const section of withNumbers) expect(section.textContent ?? "").toMatch(/illustrative/i);
  });
});
