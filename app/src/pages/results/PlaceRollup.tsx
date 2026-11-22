// The county page's cities and towns table (A2-10 UI, V30 carryover after V23) in the Session F3 results folder: each place's median
// change and 8-in-10 range from the place rollup unit, then unincorporated land, the new-subdivision line and the county total, with
// the check that the rows add up to the county per simulated future. Session V30 made it; numbers come from the unit only.
import { RESULTS_COUNTY } from "../../content/results";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { useUnit } from "../../data/PageState";
import type { PlaceBand, PlacesUnit } from "../../data/places";
import { about } from "./data";

const signed = (n: number): string => (n > 0 ? `+${about(n)}` : about(n));
const range = (b: PlaceBand): string => `${signed(b.p10)} to ${signed(b.p90)}`;

export function PlaceRollup({ unit, fips, scenario, countyName }: { unit: PlacesUnit | null; fips: string; scenario: string; countyName: string }): React.JSX.Element {
  const c = unit?.counties.find((x) => x.county_fips === fips && x.scenario === scenario);
  if (!c) return <p className="t-body-small cy-sec" data-page-state="empty">{RESULTS_COUNTY.placesNotComputed()}</p>;
  // Rows are keyed by place id (two places may share a name); the three county lines take fixed keys no GEOID can take.
  const rows: Array<{ id: string; label: string; band: PlaceBand; total?: boolean }> = [
    ...c.places.map((p) => ({ id: `place:${p.place}`, label: p.name ?? RESULTS_COUNTY.placesUnnamed(p.place), band: p })),
    { id: "unincorporated", label: RESULTS_COUNTY.placesUnincorporated(countyName), band: c.unincorporated },
    { id: "new_plat", label: RESULTS_COUNTY.placesNewPlats, band: c.new_plat },
    { id: "county", label: RESULTS_COUNTY.placesCounty, band: c.county, total: true },
  ];
  return (
    <section className="cy-places" aria-labelledby="cy-places-h">
      <h2 id="cy-places-h" className="t-heading-h3">{RESULTS_COUNTY.placesTitle(countyName)}</h2>
      <table className="chart-table">
        <caption>{`${RESULTS_COUNTY.placesTitle(countyName)}: ${RESULTS_COUNTY.placesCaption}`}</caption>
        <thead>
          <tr>
            <th scope="col">{RESULTS_COUNTY.placesColPlace}</th>
            <th scope="col" className="num">{RESULTS_COUNTY.placesColChange}</th>
            <th scope="col" className="num">{RESULTS_COUNTY.placesColRange}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <th scope="row">{r.total ? <strong>{r.label}</strong> : r.label}</th>
              <td className="num">{signed(r.band.median)}</td>
              <td className="num">{range(r.band)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {c.matches_county === true ? <p className="t-body-small cy-sec">{RESULTS_COUNTY.placesAddUp}</p> : null}
      {c.matches_county === false ? <p className="t-body-small cy-sec" role="note">{RESULTS_COUNTY.placesNoAddUp}</p> : null}
    </section>
  );
}

/** The table for one county and scenario, loading the run's place unit on its own: a missing or refused unit shows not computed and
 *  never blocks the county page. */
export function CountyPlaces({ fips, scenario, countyName }: { fips: string; scenario: string; countyName: string }): React.JSX.Element {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const r = useUnit(() => src.places(run_hash), [src, run_hash]);
  const unit = r.status === "ok" || r.status === "superseded" ? r.figure : null;
  return r.status === "pending" ? <></> : <PlaceRollup unit={unit} fips={fips} scenario={scenario} countyName={countyName} />;
}
