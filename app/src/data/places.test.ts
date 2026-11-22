// Tests for the place rollup unit (A2-10 UI, V30 carryover after V23): the app reads b2p.places.place_unit output through the same
// run_hash check as every unit, and refuses a unit whose bands are not numbers in order. Session V30 made them; test data only.
import { describe, expect, it, vi } from "vitest";
import answers from "../gate/fixtures/answers.valid.synthetic.json";
import { createSource, type RawUnit, type UnitLoader, type UnitRequest } from "./source";

const H = answers.run_hash;
const band = (median: number, p10: number, p90: number) => ({ median, p10, p90 });
export const PLACES = {
  run_hash: H,
  unit: "places",
  counties: [
    {
      county_fips: "12001",
      scenario: "bill1",
      places: [{ place: "1200001", name: "Alpha (synthetic)", ...band(40, 10, 90) }],
      unincorporated: band(12, 3, 30),
      new_plat: band(2, 2, 2),
      county: band(55, 16, 120),
      matches_county: true,
    },
  ],
};

function loader(data: unknown): UnitLoader {
  return { load: vi.fn(async (_h: string, _r: UnitRequest): Promise<RawUnit> => ({ found: true, data, fixture: true, superseded_by: null })), laterField: () => undefined, latestKnown: () => null };
}

describe("places unit", () => {
  it("reads a well formed unit", async () => {
    const r = await createSource(loader(PLACES)).places(H);
    expect(r.status).toBe("ok");
    if (r.status === "ok") expect(r.figure.counties[0].places[0].name).toBe("Alpha (synthetic)");
  });

  it("refuses another run's unit, a band out of order and a missing field", async () => {
    const src = (d: unknown) => createSource(loader(d)).places(H);
    expect((await src({ ...PLACES, run_hash: "b".repeat(64) })).status).toBe("refused");
    const bad = structuredClone(PLACES);
    bad.counties[0].county = band(10, 20, 30);
    expect((await src(bad)).status).toBe("refused");
    const gone = structuredClone(PLACES) as Record<string, unknown> & { counties: Record<string, unknown>[] };
    delete gone.counties[0].new_plat;
    expect((await src(gone)).status).toBe("refused");
    expect((await src(undefined)).status).toBe("refused");
    // Checker 2026-11-22: the unit names itself, and a place appears once per county and scenario.
    expect((await src({ ...PLACES, unit: "ledger" })).status).toBe("refused");
    const twice = structuredClone(PLACES);
    twice.counties[0].places.push({ ...twice.counties[0].places[0] });
    expect((await src(twice)).status).toBe("refused");
  });
});
