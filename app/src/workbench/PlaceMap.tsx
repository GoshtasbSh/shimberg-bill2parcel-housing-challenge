// The run's place map in the workbench (team lead 2026-11-25: the results showed a grey Florida outline, so where a bill adds homes could
// not be seen; Figma R1a and R2a): each city of the run's county and the unincorporated land coloured by its median change on the theme's
// diverging scale, over the same street or aerial basemap as the parcel sketch. The pieces (MapCanvas, PlaceRank, PlaceCard) build the
// map-first Results and Parcel lookup layouts; PlaceMapView puts them together with a table. Outlines are path numbers from GET
// /runs/{id}/places/map; the numbers come from the run's place rollup only. The lead made it.
import { useMemo, useState } from "react";
import { vocabLabel } from "../api/vocab";
import type { PlaceMap } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { BASEMAPS, type Basemap, tilesFor, zoomFor } from "./basemap";
import { useApi, useLoad } from "./client";

export type PlaceMapData = PlaceMap;
export type Shape = PlaceMap["shapes"][number];

/** Two significant figures from 100 up, grouped (the results pages' "about" numbers; local so this lazy page does not pull the public
 *  results data module into the first route). */
function about(n: number): string {
  const a = Math.abs(n);
  if (a < 100) return Math.round(n).toLocaleString("en-US");
  const p = 10 ** (Math.floor(Math.log10(a)) - 1);
  return (Math.round(n / p) * p).toLocaleString("en-US");
}
/** A change with its sign; one that rounds to zero is "0", never "−0" or "+0". */
export const signed = (n: number): string => {
  const r = Math.abs(n) < 0.5 ? 0 : n;
  return r > 0 ? `+${about(r)}` : r < 0 ? `−${about(-r)}` : "0";
};
const band = (s: Shape): string => `${signed(s.p10 ?? 0)} to ${signed(s.p90 ?? 0)}`;
const CHANGE = vocabLabel("terms", "change_in_homes");
const Change = CHANGE[0].toUpperCase() + CHANGE.slice(1);

/** The diverging class of a median against the largest absolute median on the map: zero under half a home, else thirds of the range. */
export function changeClass(median: number, max: number): string {
  if (Math.abs(median) < 0.5 || max <= 0) return "zero";
  const r = Math.abs(median) / max;
  const step = r > 2 / 3 ? 3 : r > 1 / 3 ? 2 : 1;
  return `${median > 0 ? "gain" : "loss"}-${step}`;
}

export const placeLabel = (s: Shape, county: string): string =>
  s.kind === "place" ? (s.name ?? s.id.replace("place:", "Place ")) : s.kind === "rest" ? `Unincorporated ${county}` : `${county} County total`;
const areasOf = (map: PlaceMapData) => map.shapes.filter((s) => s.kind !== "county");
const maxOf = (map: PlaceMapData) => Math.max(0, ...areasOf(map).map((s) => Math.abs(s.median ?? 0)));
export const countyTotal = (map: PlaceMapData): Shape | null => map.shapes.find((s) => s.kind === "county") ?? null;

/** The place map of a run's scenario (a 404 for a run without a place rollup leaves it in the error state). */
export function usePlaceMap(projectId: string, runId: string, scenario: string) {
  const api = useApi();
  return useLoad(() => api.placeMap(projectId, runId, scenario), [api, projectId, runId, scenario]);
}

/** The map itself: basemap tiles, the place outlines (click to pick), the county line, the legend and the basemap switch; `controls`
 *  sit top left (a layer switch) and `children` float top right (the picked place's card). */
export function MapCanvas({ map, county, picked, onPick, basemap = true, controls, children }: { map: PlaceMapData; county: string; picked: string | null; onPick: (id: string) => void; basemap?: boolean; controls?: React.ReactNode; children?: React.ReactNode }): React.JSX.Element {
  const [which, setWhich] = useState<Basemap["id"]>("streets");
  const areas = areasOf(map);
  const outline = map.shapes.filter((s) => s.kind === "county");
  const max = maxOf(map);
  const [vx, vy, vw, vh] = map.view_box;
  const tiles = basemap ? tilesFor(map.map_box, zoomFor(map.map_box, 760), BASEMAPS[which]) : [];
  return (
    <div className="mc" aria-label={`Map of ${county} by place`}>
      <div className="mc-frame" style={{ aspectRatio: `${vw} / ${vh}` }}>
        {tiles.map((t) => (
          <img key={t.key} className="wpl-tile" alt="" src={t.src} draggable={false} style={{ left: `${t.left}%`, top: `${t.top}%`, width: `${t.width}%`, height: `${t.height}%` }} onError={(e) => { e.currentTarget.style.visibility = "hidden"; }} />
        ))}
        <svg className="pm-svg" viewBox={`${vx} ${vy} ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
          {areas.map((s) => (
            <path
              key={s.id}
              data-id={s.id}
              data-kind={s.kind}
              className={`pm-area ${changeClass(s.median ?? 0, max)}${picked === s.id ? " picked" : ""}`}
              d={s.d}
              fillRule="evenodd"
              vectorEffect="non-scaling-stroke"
              onClick={() => onPick(s.id)}
            >
              <title>{`${placeLabel(s, county)}: ${signed(s.median ?? 0)} homes (${band(s)})`}</title>
            </path>
          ))}
          {outline.map((s) => <path key={s.id} data-kind="county" className="pm-county" d={s.d} fill="none" vectorEffect="non-scaling-stroke" />)}
        </svg>
      </div>
      {controls ? <div className="mc-tl">{controls}</div> : null}
      {basemap ? (
        <div className="mc-tr seg" role="group" aria-label="Basemap">
          {(Object.keys(BASEMAPS) as Basemap["id"][]).map((id) => (
            <button key={id} type="button" aria-pressed={which === id} onClick={() => setWhich(id)}>{id === "streets" ? "Streets" : "Aerial"}</button>
          ))}
        </div>
      ) : null}
      {children ? <div className="mc-card">{children}</div> : null}
      <div className="mc-legend">
        <span className="mc-legend-title">{Change} vs today, 5 years</span>
        <span className="pm-scale" aria-hidden="true">
          {["loss-3", "loss-2", "loss-1", "zero", "gain-1", "gain-2", "gain-3"].map((c) => <span key={c} className={`pm-sw ${c}`} />)}
        </span>
        <span className="mc-legend-ends"><span>fewer</span><span>largest {about(max)}</span><span>more</span></span>
      </div>
      {basemap ? <a className="mc-credit" href={BASEMAPS[which].creditUrl} target="_blank" rel="noreferrer">{BASEMAPS[which].credit}</a> : null}
    </div>
  );
}

/** Every place and the unincorporated land, largest change first, each a button that picks it (the map's list twin). */
export function PlaceRank({ map, county, picked, onPick }: { map: PlaceMapData; county: string; picked: string | null; onPick: (id: string) => void }): React.JSX.Element {
  const max = maxOf(map);
  const rows = useMemo(() => [...areasOf(map)].sort((a, b) => (b.median ?? 0) - (a.median ?? 0)), [map]);
  return (
    <ul className="pr" aria-label={`Places of ${county} by ${CHANGE}`}>
      {rows.map((s) => {
        const m = s.median ?? 0;
        const cls = changeClass(m, max);
        const w = max > 0 ? Math.max(2, Math.round((Math.abs(m) / max) * 100)) : 0;
        return (
          <li key={s.id}>
            <button type="button" className={`pr-row${picked === s.id ? " on" : ""}`} aria-pressed={picked === s.id} onClick={() => onPick(s.id)}>
              <span className={`pm-sw sq ${cls}`} aria-hidden="true" />
              <span className="pr-name">{placeLabel(s, county)}</span>
              <span className={`pr-bar${m < 0 ? " neg" : ""}`} aria-hidden="true"><span className={`pm-sw ${cls}`} style={{ width: `${w}%` }} /></span>
              <span className="pr-num">{signed(m)}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** The picked place's numbers, what they mean, and (for a city) a parcel search. */
export function PlaceCard({ shape, county, total, onFind, onClose, onRules }: { shape: Shape; county: string; total: Shape | null; onFind?: (city: string) => void; onClose: () => void; onRules?: () => void }): React.JSX.Element {
  const X = FIGMA_ICONS.x;
  const m = shape.median ?? 0;
  const share = total?.median && shape.kind !== "county" ? Math.round((Math.abs(m) / Math.abs(total.median)) * 100) : null;
  const name = placeLabel(shape, county);
  return (
    <section className="pc" role="dialog" aria-label={name}>
      <div className="pc-head">
        <h3>{name}</h3>
        <button type="button" className="pc-x" aria-label="Close" onClick={onClose}><X size={16} /></button>
      </div>
      <p className={`pc-big${m < -0.5 ? " neg" : m > 0.5 ? " pos" : ""}`}>{signed(m)} homes</p>
      <p className="pc-sub">over 5 years (median) · 8 in 10 futures: {band(shape)}</p>
      {share !== null ? <p className="pc-sub">{share}% of the county's change{m !== 0 && (m < 0) !== ((total?.median ?? 0) < 0) ? ", in the other direction" : ""}</p> : null}
      <p className="pc-read">
        {m > 0.5
          ? "The bill makes more homes buildable here than today's rules do."
          : m < -0.5
            ? "Fewer than today: under the bill's rules some options here are less buildable than under today's. Check the rules that touch this place in Review."
            : "No change: the bill's rules do not change what is buildable here."}
      </p>
      <div className="pc-acts">
        {shape.kind === "place" && shape.name && onFind ? <button type="button" className="btn secondary m" onClick={() => onFind(shape.name ?? "")}>Find parcels here</button> : null}
        {onRules ? <button type="button" className="btn ghost m" onClick={onRules}>Rules behind it</button> : null}
      </div>
    </section>
  );
}

/** The map with its card, a details line and a table (the tests' composite; the pages compose the pieces themselves). */
export function PlaceMapView({ map, county, onPick, onFind, basemap = true }: { map: PlaceMapData; county: string; onPick?: (id: string) => void; onFind?: (city: string) => void; basemap?: boolean }): React.JSX.Element {
  const [picked, setPicked] = useState<string | null>(null);
  const pick = (id: string): void => {
    setPicked(id);
    onPick?.(id);
  };
  const shape = map.shapes.find((s) => s.id === picked) ?? null;
  const total = countyTotal(map);
  const rows = [...areasOf(map)].sort((a, b) => (b.median ?? 0) - (a.median ?? 0)).concat(map.shapes.filter((s) => s.kind === "county"));
  const share = shape && shape.kind !== "county" && total?.median ? Math.round((Math.abs(shape.median ?? 0) / Math.abs(total.median)) * 100) : null;
  return (
    <section className="wb-card pm" aria-label={`Homes by city: ${county}`}>
      <h2 className="pm-title">Where the change lands: {county} by city</h2>
      <p className="pm-what">Colour: how many more (teal) or fewer (brown) homes the bill makes buildable in each place over 5 years, compared with today.</p>
      <figure className="pm-fig" aria-label={`Where the change lands: ${county} by city`}>
        <MapCanvas map={map} county={county} picked={picked} onPick={pick} basemap={basemap} />
      </figure>
      <aside className="pm-detail" role="region" aria-label="Place details" aria-live="polite">
        {shape ? (
          <>
            <h3>{placeLabel(shape, county)}</h3>
            <p className="pm-big">{signed(shape.median ?? 0)} homes</p>
            <p className="pm-sub">over 5 years (median) · 8 in 10 futures {band(shape)}</p>
            {share !== null ? <p className="pm-sub">{share}% of the county's change</p> : null}
            {shape.kind === "place" && shape.name && onFind ? (
              <button type="button" className="btn secondary m" onClick={() => onFind(shape.name ?? "")}>Find parcels in {shape.name}</button>
            ) : null}
          </>
        ) : (
          <p className="pm-read">Click a city or the unincorporated land on the map, or a name in the table, to see its numbers.</p>
        )}
      </aside>
      <table className="chart-table pm-table">
        <caption>Homes added or lost by city over 5 years: median and 8 in 10 futures (new subdivisions are counted in the county total only)</caption>
        <thead>
          <tr><th scope="col">Place</th><th scope="col">Median</th><th scope="col">8 in 10 futures</th></tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id} className={picked === s.id ? "picked" : undefined}>
              <th scope="row">
                {s.kind === "county" ? <strong>{placeLabel(s, county)}</strong> : <button type="button" className="pm-pick" onClick={() => pick(s.id)} aria-pressed={picked === s.id}>{placeLabel(s, county)}</button>}
              </th>
              <td>{signed(s.median ?? 0)}</td>
              <td>{band(s)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** The place map of a run's scenario, loaded from the API; nothing when the run has no place rollup (a 1.x run). */
export function PlaceMapPanel({ projectId, runId, scenario, county, onPick, onFind }: { projectId: string; runId: string; scenario: string; county: string; onPick?: (id: string) => void; onFind?: (city: string) => void }): React.JSX.Element | null {
  const m = usePlaceMap(projectId, runId, scenario);
  if (m.state !== "ready" || !m.data.shapes.length) return null;
  return <PlaceMapView map={m.data} county={county} onPick={onPick} onFind={onFind} />;
}
