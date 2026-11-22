// Tests for the county page's cities and towns table (A2-10 UI) in the Session F3 results folder: places by change, then unincorporated
// land, new subdivisions and the county total with the add-up check; not computed without the unit. Session V30 made them; test data only.
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { PlaceRollup } from "./PlaceRollup";
import { PLACES } from "../../data/places.test";

describe("PlaceRollup", () => {
  it("lists each place with its change and 8-in-10 range, then the unincorporated, new-plat and county rows, and the add-up check", () => {
    render(<PlaceRollup unit={PLACES} fips="12001" scenario="bill1" countyName="Example County A (synthetic)" />);
    const table = screen.getByRole("table", { name: /cities and towns/i });
    const rows = within(table).getAllByRole("row").slice(1).map((r) => r.textContent ?? "");
    expect(rows[0]).toContain("Alpha (synthetic)");
    expect(rows[0]).toContain("+40");
    expect(rows[0]).toContain("+10 to +90");
    expect(rows[1]).toContain("Unincorporated Example County A (synthetic)");
    expect(rows[2]).toMatch(/new subdivisions/i);
    expect(rows[3]).toMatch(/county total/i);
    expect(screen.getByText(/add up to the county in every simulated future/i)).toBeInTheDocument();
  });

  it("says not computed when the run has no place unit or no row for this county and scenario", () => {
    const { rerender } = render(<PlaceRollup unit={null} fips="12001" scenario="bill1" countyName="X" />);
    expect(screen.getByText(/cities and towns: not computed/i)).toBeInTheDocument();
    rerender(<PlaceRollup unit={PLACES} fips="12003" scenario="bill1" countyName="X" />);
    expect(screen.getByText(/cities and towns: not computed/i)).toBeInTheDocument();
  });

  it("warns when the rows do not add up to the county", () => {
    const off = structuredClone(PLACES);
    off.counties[0].matches_county = false;
    render(<PlaceRollup unit={off} fips="12001" scenario="bill1" countyName="X" />);
    expect(screen.getByRole("note")).toHaveTextContent(/do not add up/i);
  });
});

describe("PlaceRollup keys", () => {
  it("two places with the same name are two rows, keyed by place id", () => {
    const same = structuredClone(PLACES);
    same.counties[0].places.push({ ...same.counties[0].places[0], place: "1200002" });
    render(<PlaceRollup unit={same} fips="12001" scenario="bill1" countyName="X" />);
    const rows = within(screen.getByRole("table", { name: /cities and towns/i })).getAllByRole("row");
    expect(rows.filter((r) => r.textContent?.includes("Alpha (synthetic)"))).toHaveLength(2);
  });
});

describe("the default synthetic run's place unit", () => {
  it("loads from the fixture and renders for its county and bill scenario", async () => {
    const { FixtureSource } = await import("../../data/fixtureSource");
    const bill = (await import("../../fixtures/synthetic/public/bill.json")).default as { latest_run_of_bill: string };
    const r = await FixtureSource().places(bill.latest_run_of_bill);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") return;
    const c = r.figure.counties[0];
    render(<PlaceRollup unit={r.figure} fips={c.county_fips} scenario={c.scenario} countyName="Example County A (synthetic)" />);
    expect(screen.getByRole("table", { name: /cities and towns/i })).toBeInTheDocument();
  });
});

describe("CountyPlaces", () => {
  it("loads the run's place unit from the data source; a refused unit shows not computed and never blocks the page", async () => {
    const { MemoryRouter } = await import("react-router");
    const { DataSourceProvider } = await import("../../data/context");
    const { CountyPlaces } = await import("./PlaceRollup");
    const { FixtureSource } = await import("../../data/fixtureSource");
    const base = FixtureSource();
    const H = PLACES.run_hash;
    const mount = (places: typeof base.places) =>
      render(
        <DataSourceProvider source={{ ...base, places }}>
          <MemoryRouter initialEntries={[`/x?run_hash=${H}`]}>
            <CountyPlaces fips="12001" scenario="bill1" countyName="Example County A (synthetic)" />
          </MemoryRouter>
        </DataSourceProvider>,
      );
    const ok = mount(async () => ({ status: "ok", ok: true, figure: PLACES, fixture: true }));
    expect(await screen.findByRole("table", { name: /cities and towns/i })).toBeInTheDocument();
    ok.unmount();
    mount(async (h) => ({ status: "refused", refused: true, schema_version: null, run_hash: h }));
    expect(await screen.findByText(/cities and towns: not computed/i)).toBeInTheDocument();
  });
});
