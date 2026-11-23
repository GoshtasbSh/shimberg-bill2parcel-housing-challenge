// Tests for the run's place scope in page copy (app/src/content/scope.ts): a run of one county names that county, a run of all 67
// Florida counties keeps the statewide words, and any other count names the count, so no page says "statewide" or "Florida results"
// for a run that is not statewide. Session V23 made them before the code (lead decision 5, 2026-11-22); test places only.
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { DataSourceProvider } from "../data/context";
import { FixtureSource, SYNTHETIC_RUNS } from "../data/fixtureSource";
import type { DataSource, Place } from "../data/source";
import { scopeName } from "./scope";

const county = (fips: string, name: string): Place => ({ kind: "county", fips, name });
const ONE = [county("12001", "Alachua County")];

describe("scopeName", () => {
  it("names one county, counts a few, and is null (statewide) for all 67 or no place list", () => {
    expect(scopeName(ONE)).toBe("Alachua County");
    expect(scopeName([county("12001", "A"), county("12003", "B")])).toBe("2 counties");
    expect(scopeName(Array.from({ length: 67 }, (_, i) => county(String(12001 + 2 * i), `C${i}`)))).toBeNull();
    expect(scopeName(null)).toBeNull();
    expect(scopeName([])).toBeNull();
  });
});

function withPlaces(places: Place[]): DataSource {
  const src = FixtureSource();
  return {
    ...src,
    shell: async (h, frame) => {
      const r = await src.shell(h, frame);
      return r.status === "ok" ? { ...r, figure: { ...r.figure, places } } : r;
    },
  };
}

function show(path: string, phone = false) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: phone && q.includes("max-width"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  return render(
    <DataSourceProvider source={withPlaces(ONE)}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </DataSourceProvider>,
  );
}

describe("a one-county run never reads as Florida or statewide (V23)", () => {
  it("home: the answer overline, the first card and the results link name Alachua County", async () => {
    show("/");
    expect(await screen.findByText("This run's answer · Alachua County", {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByText("This run's answer · statewide")).toBeNull();
    expect(screen.queryByText("Statewide")).toBeNull();
    expect(screen.getAllByRole("link", { name: "Alachua County results" }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: "Florida results" })).toBeNull();
    vi.unstubAllGlobals();
  });
  it("results: the heading, the breadcrumb and the nav name Alachua County", async () => {
    show(`/fl/hb9999/cafecafe?run_hash=${SYNTHETIC_RUNS.ok}`);
    expect(await screen.findByRole("heading", { level: 1, name: "What changes in Alachua County?" }, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByText("What changes statewide?")).toBeNull();
    const crumb = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumb).getByText("Alachua County")).toBeInTheDocument();
    expect(within(crumb).queryByText("Florida")).toBeNull();
    expect(screen.getAllByRole("link", { name: "Alachua County results" }).length).toBeGreaterThan(0);
    vi.unstubAllGlobals();
  });
  it("why: the breadcrumb starts at Alachua County", async () => {
    show(`/fl/hb9999/cafecafe/why?run_hash=${SYNTHETIC_RUNS.ok}`);
    const crumb = await screen.findByRole("navigation", { name: "Breadcrumb" }, { timeout: 8000 });
    expect(within(crumb).getByText("Alachua County")).toBeInTheDocument();
    expect(within(crumb).queryByText("Florida")).toBeNull();
    vi.unstubAllGlobals();
  });
  it("phone home: the title asks about Alachua County homes", async () => {
    show("/", true);
    expect(await screen.findByRole("heading", { level: 1, name: "What would this bill change for homes in Alachua County?" }, { timeout: 8000 })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
  it("phone county page: the back link goes back to Alachua County, not Florida", async () => {
    show(`/fl/hb9999/cafecafe?run_hash=${SYNTHETIC_RUNS.ok}&geo=county:12001`, true);
    const back = await screen.findByRole("link", { name: /back/i }, { timeout: 8000 });
    expect(back.textContent).toBe("Alachua County");
    vi.unstubAllGlobals();
  });
});
