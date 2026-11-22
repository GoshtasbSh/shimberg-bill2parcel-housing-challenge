// Unit tests of the county page (Session F3, WP2): BN-3 ("What we could not check" follows the Figure's cannot_say field: plant a
// change in the fixture and the page changes, no template text), the DifferenceFigure numbers from the Figure, the geo parse, the
// not-computed card for a county the run lacks, the why sheet close and reopen, and the statewide why view (M4) from the M3 marker.
// Round 1 review added: the today-card stamp follows the Figure's stamp, a negative median reads "fewer", and closing the sheet
// returns focus to the why chip.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import App from "../../App";
import { DataSourceProvider } from "../../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../../data/fixtureSource";
import type { DataSource } from "../../data/source";
import { geoFips } from "./County";

const OK = SYNTHETIC_RUNS.ok;

/** The synthetic FixtureSource with the county Figures' cannot_say replaced (the planted fixture change). */
function planted(lines: [string, ...string[]]): DataSource {
  const base = FixtureSource();
  return {
    ...base,
    county: async (h, fips) => {
      const r = await base.county(h, fips);
      if (r.status !== "ok") return r;
      return { ...r, figure: { ...r.figure, figures: r.figure.figures.map((f) => ({ ...f, cannot_say: lines })) } };
    },
  };
}

function open(path: string, source: DataSource = FixtureSource()): HTMLElement {
  return render(
    <DataSourceProvider source={source}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </DataSourceProvider>,
  ).container;
}

const COUNTY = `/fl/hb9999/9999?geo=county:12001&run_hash=${OK}`;

/** The synthetic FixtureSource with every county Figure changed by `edit`; withToday also adds a today-level copy (round 1 plants). */
function edited(edit: (f: Record<string, unknown>) => Record<string, unknown>, withToday = false): DataSource {
  const base = FixtureSource();
  return {
    ...base,
    county: async (h, fips) => {
      const r = await base.county(h, fips);
      if (r.status !== "ok") return r;
      const figures = r.figure.figures.flatMap((f) => [f, ...(withToday && f.side === null ? [{ ...f, side: "today" as const }] : [])]);
      return { ...r, figure: { ...r.figure, figures: figures.map((f) => edit({ ...f }) as unknown as typeof f) } };
    },
  };
}

describe("D3 round 1 review fixes (production build)", () => {
  it("the today card stamp follows the Figure's stamp (a passed backtest never reads not passed)", async () => {
    const c = open(COUNTY, edited((f) => ({ ...f, stamp: "backtest_passed" }), true));
    const card = await waitFor(() => {
      const t = c.querySelector(".cy-today");
      expect(t).not.toBeNull();
      return t as HTMLElement;
    });
    expect(card.textContent).toContain("Baseline: backtest passed (6 origins)");
    expect(card.textContent).not.toContain("not passed");
  });

  it("a negative median reads fewer homes, never a minus sign before more", async () => {
    const c = open(COUNTY, edited((f) => (f.side === null ? { ...f, median: -1712, p10: -2400, p90: -900 } : f)));
    await waitFor(() => expect(c.textContent).toContain("1,700 fewer homes"));
    expect(c.textContent).not.toMatch(/-[\d,]+ more homes/);
  });

  it("closing the why sheet returns focus to the why chip", async () => {
    const c = open(COUNTY);
    await waitFor(() => expect(c.querySelector("[data-cannot-say]")).not.toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Close why this number" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Why this number" })));
  });
});

describe("county page geo", () => {
  it("reads county:<5 digits> only", () => {
    expect(geoFips("county:12001")).toBe("12001");
    expect(geoFips("county:1200")).toBeNull();
    expect(geoFips("district:1")).toBeNull();
    expect(geoFips(null)).toBeNull();
  });
});

describe("D3 county page (production build)", () => {
  it("BN-3: What we could not check renders the Figure's cannot_say lines, and a planted change shows on the page", async () => {
    const c = open(COUNTY, planted(["Planted line one (test).", "Planted line two (test)."]));
    const box = await waitFor(() => {
      const b = c.querySelector("[data-cannot-say]");
      expect(b).not.toBeNull();
      return b as HTMLElement;
    });
    const lines = Array.from(box.querySelectorAll("p")).map((p) => p.textContent);
    expect(lines).toEqual(["Planted line one (test).", "Planted line two (test)."]);
    expect(box.textContent).not.toMatch(/k of n|R-xx|Synthetic numbers/);
  });

  it("renders the unplanted fixture's own cannot_say line (no template text)", async () => {
    const c = open(COUNTY);
    const box = await waitFor(() => {
      const b = c.querySelector("[data-cannot-say]");
      expect(b).not.toBeNull();
      return b as HTMLElement;
    });
    expect(Array.from(box.querySelectorAll("p")).map((p) => p.textContent)).toEqual(["Synthetic numbers for tests only (synthetic)."]);
  });

  it("shows the county name, its tier chip and the difference sentence from the Figure numbers", async () => {
    open(COUNTY);
    expect(await screen.findByRole("heading", { level: 1, name: "Example County A (synthetic)" })).toBeTruthy();
    expect(screen.getByText("About 1,700 more homes permitted over five years; in 8 of 10 futures between 810 and 3,000.")).toBeTruthy();
    // Session V28 (BN-5) built Download county CSV (csv.test.tsx checks the file); Report a correction stays unbuilt.
    expect(screen.getByRole("button", { name: "Download county CSV" })).toBeTruthy();
    expect(screen.queryByText("Report a correction")).toBeNull();
  });

  it("closes and reopens the why sheet from its close button and the figure's why control", async () => {
    const c = open(COUNTY);
    await waitFor(() => expect(c.querySelector("[data-cannot-say]")).not.toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Close why this number" }));
    expect(c.querySelector("[data-cannot-say]")).toBeNull();
    const why = screen.getByRole("button", { name: "Why this number" });
    expect(why.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(why);
    expect(c.querySelector("[data-cannot-say]")).not.toBeNull();
  });

  it("WCAG 2.5.3: the why chip's accessible name contains its visible label, open and closed (lead ruling F3)", async () => {
    const c = open(COUNTY);
    await waitFor(() => expect(c.querySelector("[data-cannot-say]")).not.toBeNull());
    const shown = c.querySelector(".df-why") as HTMLElement;
    expect(shown.textContent?.trim()).toBe("Showing: why this number");
    expect(screen.getByRole("button", { name: "Showing: why this number" })).toBe(shown);
    fireEvent.click(shown);
    expect(screen.getByRole("button", { name: "Why this number" }).textContent?.trim()).toBe("Why this number");
  });

  it("a county the run does not hold shows the not-computed card and no number", async () => {
    const c = open(`/fl/hb9999/9999?geo=county:12099&run_hash=${OK}`);
    await waitFor(() => expect(c.querySelector('[data-page-state="empty"]')).not.toBeNull());
    expect(c.querySelector("[data-cannot-say]")).toBeNull();
    expect(within(c.querySelector("main") as HTMLElement).queryByText(/\d,\d{3}/)).toBeNull();
  });
});
