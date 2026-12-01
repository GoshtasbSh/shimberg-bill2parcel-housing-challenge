// W7 Parcel lookup (/workbench/projects/:id/parcels, A1-7, workbench only): search the latest run's parcels by parcel ID or site address
// (GET /runs/{id}/parcels?q=, no external geocoder, no owner field), open one (GET /runs/{id}/parcels/{co_no}/{parcel_id}) and read its
// card: the A1-7 line first, the lot's store facts and scope, each side's best option with its yearly chance and five-year homes (p10 to
// p90, before the county demand ceiling), What changed here and why (A2-8) and the priced options. Session V28b made it (WP3); figma
// mode draws the frame's texts and decorative parcel grid from the design fixture, live mode the run's own numbers and the lot's sketch.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import type { AddressSuggestion, ParcelHit, ParcelPayload } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { fk } from "../kit/figmaKey";
import { GlyphText } from "../kit/GlyphText";
import { counties } from "../map/flMapData";
import { BASEMAPS, type Basemap, mercBox, tilesFor, zoomFor } from "./basemap";
import { vocabLabel } from "../api/vocab";
import { AddressBox } from "./AddressBox";
import { countyTotal, MapCanvas, PlaceCard, PlaceMapPanel, placeLabel, signed, usePlaceMap } from "./PlaceMap";
import { designTexts, FIGMA, keyer, useApi, useLoad } from "./client";
import { NAV, PARCEL, PARCEL_FIGMA } from "./copy";
import { designRects } from "./fixtureTransport";
import { compileAuth, unreadyReason } from "./keyStore";
import { sideState, useProjectData } from "./ProjectPage";
import { Shell, trayFor } from "./Shell";
import { ErrorBox, ErrorState, Pending } from "./states";
import "./workbench.css";

const FRAME = "w7";
const C = "Main[0]/Content[0]";
const MAP = `${C}/Parcel map[0]`;
const D = `${C}/Parcel drawer[0]`;
const W = `${D}/What changed here and why[0]`;
type Card = NonNullable<ParcelPayload["card"]>;
type Side = Card["sides"][number];
type K = (p?: string) => string | undefined;

const RECT_CLASS = ["", " grey", " on"] as const;
/** Florida DOR county number (11 Alachua to 77 Washington, alphabetical) to county FIPS (odd, alphabetical); Miami-Dade (DOR 23) is
 *  FIPS 086 and the counties after it keep the odd series. */
const fipsOf = (coNo: number): string => `12${String(coNo === 23 ? 86 : 2 * coNo - 21).padStart(3, "0")}`;
const countyName = (fips: string) => counties.find((c) => c.fips === fips)?.name ?? fips;
const pct = (x: number) => `${(100 * x).toFixed(1)}%`;
const homes = (x: number) => x.toFixed(x < 10 ? 1 : 0);
const optionName = (o: string) => o.replace(/_/g, " ");
/** "7 of 10": the share of draws with g >= 0, in tenths (the frame's phrasing). */
const tenths = (share: number) => Math.round(share * 10);

/** The design texts directly under one parent key, in node order (figma mode only; [] live). */
const T = (parent: string) => designTexts(FRAME, parent);

export default function ParcelPage(): React.JSX.Element {
  const { id = "" } = useParams();
  const load = useProjectData(id);
  const k = keyer(FRAME);
  if (load.state !== "ready") {
    return (
      <Shell frame={FRAME} active="parcel" project={null} side={{}} title={NAV.parcel} tray={trayFor(null)}>
        {load.state === "pending" ? <Pending /> : <ErrorState error={load.error} />}
      </Shell>
    );
  }
  const d = load.data;
  const side = sideState(d);
  return (
    <Shell frame={FRAME} active="parcel" project={d.project} side={side} title={NAV.parcel} tray={trayFor(d.jobs)} contentClass="wb-parcels">
      {/* QA 2026-11-23: one h1 per page like every workbench page; the W7 frame draws no title, so it is visually hidden. */}
      <h1 className="sr">{NAV.parcel}</h1>
      {side.latestRun ? (FIGMA ? <Lookup projectId={id} runId={side.latestRun} k={k} /> : <LiveLookup projectId={id} runId={side.latestRun} />) : <p className="wpl-none" role="status">{PARCEL.noRun}</p>}
    </Shell>
  );
}

function Lookup({ projectId, runId, k }: { projectId: string; runId: string; k: K }): React.JSX.Element {
  const api = useApi();
  const run = useLoad(() => api.getRun(projectId, runId), [api, projectId, runId]);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<ParcelHit[] | null>(null);
  const [picked, setPicked] = useState<ParcelHit | null>(FIGMA ? null : null);
  const [error, setError] = useState<unknown>(null);
  const searchId = useId();
  const Search = FIGMA_ICONS.search;
  const scenarios = run.state === "ready" ? run.data.manifest.scenarios : [];
  const scenario = scenarios[0] ?? "";
  const figmaHit = useLoad(async () => (FIGMA ? (await api.findParcels(projectId, runId, "design"))[0] ?? null : null), [api, projectId, runId]);
  const chosen = FIGMA ? (figmaHit.state === "ready" ? figmaHit.data : null) : picked;
  // V31 (WCAG 2.4.3): opening a result moves focus into the drawer (its heading); Close returns it to the result that opened it, else
  // to the search box. The result list stays, so that button is still there to return to.
  const opener = useRef<HTMLButtonElement | null>(null);
  const input = useRef<HTMLInputElement | null>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (picked) {
      wasOpen.current = true;
      return;
    }
    if (!wasOpen.current) return;
    wasOpen.current = false;
    (opener.current?.isConnected ? opener.current : input.current)?.focus();
  }, [picked]);

  const find = async (raw: string): Promise<void> => {
    setError(null);
    const text = raw.trim();
    if (text.length < 2) return setHits([]);
    try {
      setHits(await api.findParcels(projectId, runId, text));
    } catch (err) {
      setError(err);
    }
  };
  const search = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    await find(q);
  };
  // Team lead 2026-11-25: the results map's "Find parcels in <city>" opens this page with ?q=<city>, and the search runs at once.
  const [params] = useSearchParams();
  const asked = FIGMA ? null : params.get("q");
  useEffect(() => {
    if (!asked) return;
    setQ(asked);
    void find(asked);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per asked text
  }, [asked]);
  const findCity = (city: string): void => {
    setQ(city);
    setPicked(null);
    void find(city);
    input.current?.focus();
  };
  const searchItem = FIGMA ? T(`${MAP}/Frame[1]`)[0] : undefined;
  return (
    <>
      <div className="wpl-map" {...fk(k(MAP))}>
        <div className="wpl-grid" aria-hidden="true" {...fk(k(`${MAP}/Frame[0]`))}>
          {FIGMA
            ? designRects(FRAME).map(([x, y, w, h, cls, key]) => (
                <span key={key} className={`wpl-rect${RECT_CLASS[cls] ?? ""}`} style={{ left: x, top: y, width: w, height: h }} {...fk(k(key))} />
              ))
            : null}
        </div>
        {/* lead walk 2026-11-23: the live map sits beside the decorative grid, not in it (the grid is aria-hidden and 820 px wide) */}
        {!FIGMA && chosen && picked ? <Sketch projectId={projectId} runId={runId} hit={picked} scenario={scenario} /> : null}
        {/* Team lead 2026-11-25: before a parcel is chosen the page shows where the run's change lands, city by city, not a blank map */}
        {!FIGMA && !picked && runId && scenario ? (
          <div className="wpl-overview">
            <p className="wpl-tip">Search a parcel ID or a site address above, for example "1005 NW 13TH ST". Until then, here is where this run's change lands.</p>
            <PlaceMapPanel projectId={projectId} runId={runId} scenario={scenario} county="Alachua" onFind={findCity} />
          </div>
        ) : null}
        <form className="wpl-search" role="search" onSubmit={(e) => void search(e)} {...fk(k(`${MAP}/Frame[1]`))}>
          <label htmlFor={searchId} className="sr">{PARCEL.searchLabel}</label>
          <Search size={16} {...fk(k(`${MAP}/Frame[1]/Icon/search[0]`))} />
          {FIGMA ? (
            <span className="wpl-q" {...fk(k(searchItem?.key))}>{searchItem?.value}</span>
          ) : (
            <input ref={input} id={searchId} className="wpl-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={PARCEL.searchHint} autoComplete="off" spellCheck={false} />
          )}
        </form>
        {!FIGMA && (hits || error) ? (
          <div className="wpl-hits">
            {error ? <ErrorBox error={error} compact /> : null}
            {hits && hits.length === 0 ? (
              <p role="status">
                {PARCEL.noHits} The search reads the county property appraiser's site addresses (street number and name, or a city). University
                housing and other state land often has no site address there: try the parcel ID or a nearby street.
              </p>
            ) : null}
            {hits && hits.length ? (
              <ul aria-label={PARCEL.hits}>
                {hits.map((h) => (
                  <li key={`${h.co_no}/${h.parcel_id}`}>
                    <button type="button" className="wpl-hit" aria-current={picked === h ? "true" : undefined} onClick={(e) => { opener.current = e.currentTarget; setPicked(h); }}>
                      <span className="wpl-hid">{h.parcel_id}</span>
                      <span className="wpl-addr">{[h.address, h.city].filter(Boolean).join(", ") || countyName(h.county_fips)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
      {FIGMA ? <FigmaDrawer k={k} /> : chosen ? <LiveDrawer projectId={projectId} runId={runId} hit={chosen} scenario={scenario} onClose={() => setPicked(null)} /> : (
        <aside className="wpl-drawer wpl-empty" aria-label={NAV.parcel}><p>{PARCEL.pick}</p><Note /></aside>
      )}
    </>
  );
}

/** Team lead 2026-11-25 (Figma R2a to R2c): the live lookup. A search panel on the left (the type-ahead over the run's parcels and any US
 *  address, the places to start from, a city's parcels, then the open parcel's card) and a full-height map on the right: the run's city
 *  map until a parcel is open, then that parcel's sketch. A geocoded address is matched to the parcel at its point (GET .../parcels/at);
 *  an address outside the run's counties says which county it is in. */
function LiveLookup({ projectId, runId }: { projectId: string; runId: string }): React.JSX.Element {
  const api = useApi();
  const run = useLoad(() => api.getRun(projectId, runId), [api, projectId, runId]);
  const scenario = run.state === "ready" ? run.data.manifest.scenarios[0] ?? "" : "";
  const runCounties = run.state === "ready" ? (run.data.manifest.counties ?? []).map(fipsOf) : [];
  const pm = usePlaceMap(projectId, runId, scenario);
  const ready = scenario && pm.state === "ready" && pm.data.shapes.length ? pm.data : null;
  const [picked, setPicked] = useState<ParcelHit | null>(null);
  const [place, setPlace] = useState<string | null>(null);
  const [city, setCity] = useState<{ name: string; hits: ParcelHit[] | null } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [locating, setLocating] = useState(false);
  const input = useRef<HTMLInputElement | null>(null);
  const opener = useRef<string | null>(null); // the listed parcel that opened the card (the list re-renders while the card is open)
  const wasOpen = useRef(false);
  const suggest = useCallback((q: string) => api.suggestParcels(projectId, runId, q), [api, projectId, runId]);
  useEffect(() => {
    if (picked) {
      wasOpen.current = true;
      return;
    }
    if (!wasOpen.current) return;
    wasOpen.current = false;
    const from = opener.current ? document.querySelector<HTMLButtonElement>(`[data-hit="${CSS.escape(opener.current)}"]`) : null;
    (from ?? input.current)?.focus();
  }, [picked]);
  const open = (h: ParcelHit, from: string | null = null): void => {
    opener.current = from;
    setError(null);
    setPicked(h);
  };
  const onPick = async (s: AddressSuggestion): Promise<void> => {
    setError(null);
    if (s.parcel_id && s.co_no !== null) {
      return open({ parcel_id: s.parcel_id, co_no: s.co_no, county_fips: s.county_fips ?? "", address: s.label, city: null, zip: null });
    }
    if (s.lat === null || s.lon === null) return;
    setLocating(true);
    try {
      open(await api.parcelAt(projectId, runId, s.lat, s.lon));
    } catch (e) {
      setPicked(null);
      setError(e);
    } finally {
      setLocating(false);
    }
  };
  const findCity = async (name: string): Promise<void> => {
    setPicked(null);
    setError(null);
    setCity({ name, hits: null });
    try {
      const hits = await api.findParcels(projectId, runId, name);
      setCity({ name, hits });
    } catch (e) {
      setCity(null);
      setError(e);
    }
  };
  // The results map's "Find parcels here" opens this page with ?q=<city>; the city's parcels list at once.
  const [params] = useSearchParams();
  const asked = params.get("q");
  useEffect(() => {
    if (asked) void findCity(asked);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per asked text
  }, [asked]);
  const shape = ready?.shapes.find((x) => x.id === place) ?? null;
  const cities = ready ? ready.shapes.filter((x) => x.kind === "place" && x.name).sort((a, b) => (b.median ?? 0) - (a.median ?? 0)) : [];
  return (
    <div className="lk">
      <section className="lk-side" aria-label="Search">
        <div className="lk-top">
          <p className="lk-kicker">Parcel lookup</p>
          <p className="lk-lede">Type any US address, a parcel ID or a city. Suggestions appear as you type; pick one to open its parcel.</p>
          <AddressBox suggest={suggest} onPick={(s) => void onPick(s)} runCounties={runCounties} inputRef={input} label={PARCEL.searchLabel} />
          {locating ? <p className="lk-status" role="status">Finding the parcel at this address…</p> : null}
          {error ? <ErrorBox error={error} compact /> : null}
        </div>
        {picked ? (
          <LiveDrawer projectId={projectId} runId={runId} hit={picked} scenario={scenario} onClose={() => setPicked(null)} />
        ) : city ? (
          <div className="lk-list">
            <div className="lk-listhead">
              <h2 className="rr-h2">Parcels in {city.name}</h2>
              <button type="button" className="btn ghost s" onClick={() => setCity(null)}>Back to places</button>
            </div>
            {city.hits === null ? <Pending /> : city.hits.length === 0 ? (
              <p role="status">{PARCEL.noHits} The search reads the county property appraiser's site addresses; university housing and other state land often has none there, so try the address in the box above.</p>
            ) : (
              <ul className="lk-hits" aria-label={PARCEL.hits}>
                {city.hits.map((h) => (
                  <li key={`${h.co_no}/${h.parcel_id}`}>
                    <button type="button" className="lk-hit" data-hit={`${h.co_no}/${h.parcel_id}`} onClick={() => open(h, `${h.co_no}/${h.parcel_id}`)}>
                      <span className="lk-haddr">{[h.address, h.city].filter(Boolean).join(", ") || countyName(h.county_fips)}</span>
                      <span className="lk-hid mono">{h.parcel_id}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <div className="lk-list">
            <h2 className="rr-h2">Or start from a place <span>{vocabLabel("terms", "change_in_homes")}, 5 years</span></h2>
            {cities.length ? (
              <ul className="lk-places">
                {cities.map((c) => (
                  <li key={c.id}>
                    <button type="button" className="lk-place" onClick={() => { setPlace(c.id); void findCity(c.name ?? ""); }}>
                      <span>{placeLabel(c, "Alachua")}</span>
                      <span className="pr-num">{signed(c.median ?? 0)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="wb-fnote">{PARCEL.pick}</p>}
            <Note />
          </div>
        )}
      </section>
      <section className="lk-map" aria-label="Map">
        {picked ? (
          <Sketch projectId={projectId} runId={runId} hit={picked} scenario={scenario} />
        ) : ready ? (
          <MapCanvas map={ready} county="Alachua" picked={place} onPick={setPlace}>
            {shape ? <PlaceCard shape={shape} county="Alachua" total={countyTotal(ready)} onClose={() => setPlace(null)} onFind={(name) => void findCity(name)} /> : null}
          </MapCanvas>
        ) : null}
      </section>
    </div>
  );
}

/** The lot and its neighbours from the parcel polygons (the API's SVG, built from numbers only, in Web Mercator), shown as an image
 * so no markup of it runs in the page, over a real basemap placed by the sketch's lon/lat box (lead walk 2026-11-23). Without a box
 * (an older API) or with no network, the outlines show alone on the map background. */
function Sketch({ projectId, runId, hit, scenario }: { projectId: string; runId: string; hit: ParcelHit; scenario: string }): React.JSX.Element | null {
  const api = useApi();
  const [which, setWhich] = useState<Basemap["id"]>("streets");
  const p = useLoad(() => api.inspectParcel(projectId, runId, hit.co_no, hit.parcel_id, scenario), [api, projectId, runId, hit.co_no, hit.parcel_id, scenario]);
  if (p.state !== "ready" || !p.data.svg) return null;
  const img = <img className="wpl-sketch-svg" alt={PARCEL.sketch(hit.parcel_id)} src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(p.data.svg)}`} />;
  const box = p.data.map_box;
  if (!box || box.length !== 4) return <div className="wpl-sketch">{img}</div>;
  const [x0, y0, x1, y1] = mercBox(box);
  const w = x1 - x0;
  const h = y1 - y0;
  const scale = Math.min(960 / w, 820 / h);
  const map = BASEMAPS[which];
  const tiles = tilesFor(box, zoomFor(box, w * scale), map);
  return (
    <div className="wpl-sketch">
      <div className="wpl-basemap" style={{ width: `min(100%, ${Math.round(w * scale)}px)`, aspectRatio: `${w} / ${h}` }}>
        {tiles.map((t) => (
          <img key={t.key} className="wpl-tile" alt="" src={t.src} draggable={false} style={{ left: `${t.left}%`, top: `${t.top}%`, width: `${t.width}%`, height: `${t.height}%` }} onError={(e) => { e.currentTarget.style.visibility = "hidden"; }} />
        ))}
        {img}
      </div>
      <div className="wpl-basebar">
        <span role="group" aria-label={PARCEL.basemap}>
          {(Object.keys(BASEMAPS) as Basemap["id"][]).map((id) => (
            <button key={id} type="button" className="wpl-basebtn" aria-pressed={which === id} onClick={() => setWhich(id)}>{PARCEL.basemapName[id]}</button>
          ))}
        </span>
        <a className="wpl-credit" href={map.creditUrl} target="_blank" rel="noreferrer">{map.credit}</a>
      </div>
    </div>
  );
}

function Note({ k }: { k?: K }): React.JSX.Element {
  const Info = FIGMA_ICONS.info;
  return (
    <div className="wpl-note" {...fk(k?.(`${D}/Frame[6]`))}>
      <Info size={14} {...fk(k?.(`${D}/Frame[6]/Icon/info[0]`))} />
      <p {...fk(k?.(`${D}/Frame[6]/${PARCEL.workbenchOnly}[0]`))}>{PARCEL.workbenchOnly}</p>
    </div>
  );
}

/** Figma mode: the frame's drawer; copy from PARCEL_FIGMA, data texts from the design fixture under their own keys. */
function FigmaDrawer({ k }: { k: K }): React.JSX.Element {
  const Pin = FIGMA_ICONS.pin;
  const X = FIGMA_ICONS.x;
  const Alert = FIGMA_ICONS.alert;
  const Trace = FIGMA_ICONS.trace;
  const F = PARCEL_FIGMA;
  const data = (parent: string, i = 0) => T(parent)[i] ?? { key: `${parent}/?`, value: "" };
  // A text with a mapped glyph (→, ▸) is an inline flex row, so the 1em icon never makes its line taller than the text's.
  const txt = (key: string, value: string, className?: string) => (
    <span className={[className, /[→▸]/.test(value) ? "wpl-gl" : null].filter(Boolean).join(" ") || undefined} {...fk(k(key))}><GlyphText text={value} /></span>
  );
  const title = data(`${D}/Frame[0]`);
  const row = (i: number, dt: { key: string; value: string } | string, dd: { key: string; value: string } | string) => {
    const rk = `${D}/Frame[2]/Frame[${i}]`;
    const a = typeof dt === "string" ? { key: `${rk}/${dt}[0]`, value: dt } : dt;
    const b = typeof dd === "string" ? { key: `${rk}/${dd}[0]`, value: dd } : dd;
    return (
      <div className="wpl-frow" key={i} {...fk(k(rk))}>
        <dt {...fk(k(a.key))}>{a.value}</dt>
        <dd {...fk(k(b.key))}>{b.value}</dd>
      </div>
    );
  };
  const best = (i: 3 | 4) => {
    const rk = `${D}/Frame[${i}]`;
    const label = i === 3 ? { key: `${rk}/${F.today}[0]`, value: F.today } : data(rk);
    const [main, sub] = i === 3
      ? [{ key: `${rk}/Frame[0]/${F.nothing}[0]`, value: F.nothing }, { key: `${rk}/Frame[0]/${F.gBelow}[0]`, value: F.gBelow }]
      : [data(`${rk}/Frame[0]`, 0), data(`${rk}/Frame[0]`, 1)];
    return (
      <div className={`wpl-best${i === 4 ? " bill" : ""}`} {...fk(k(rk))}>
        {txt(label.key, label.value, "wpl-blabel")}
        <span className="wpl-bval" {...fk(k(`${rk}/Frame[0]`))}>
          {txt(main.key, main.value, "wpl-bmain")}
          {txt(sub.key, sub.value, "wpl-bsub")}
        </span>
      </div>
    );
  };
  const change = (i: 1 | 2) => {
    const ck = `${W}/Frame[${i}]`;
    const name = i === 1 ? F.c1 : F.c2;
    const before = i === 1 ? F.t1 : F.t2;
    const kind = i === 1 ? F.cite : F.proxy;
    const after = i === 1 ? { key: `${ck}/Frame[1]/${F.b1}[0]`, value: F.b1 } : data(`${ck}/Frame[1]`);
    const rule = data(ck);
    return (
      <li className="wpl-chg" {...fk(k(ck))}>
        <div className="wpl-chead" {...fk(k(`${ck}/Frame[0]`))}>
          {txt(`${ck}/Frame[0]/${name}[0]`, name, "wpl-cname")}
          <span className="wb-fill" aria-hidden="true" {...fk(k(`${ck}/Frame[0]/Frame[0]`))} />
          <span className="wpl-dir" {...fk(k(`${ck}/Frame[0]/Frame[1]`))}>{txt(`${ck}/Frame[0]/Frame[1]/${F.relaxing}[0]`, F.relaxing)}</span>
        </div>
        <div className="wpl-cvals" {...fk(k(`${ck}/Frame[1]`))}>
          {txt(`${ck}/Frame[1]/${before}[0]`, before)}
          <span className={`wpl-kind${i === 2 ? " proxy" : ""}`} data-study-answer={i === 2 ? "T6:proxy" : undefined} {...fk(k(`${ck}/Frame[1]/Frame[0]`))}>{txt(`${ck}/Frame[1]/Frame[0]/${kind}[0]`, kind)}</span>
          {txt(after.key, after.value, "wpl-after")}
        </div>
        {txt(rule.key, rule.value, "wpl-rule")}
      </li>
    );
  };
  const drivers = data(`${D}/Frame[5]`);
  return (
    <aside className="wpl-drawer" aria-label={title.value} {...fk(k(D))}>
      <div className="wpl-head" {...fk(k(`${D}/Frame[0]`))}>
        <Pin size={18} {...fk(k(`${D}/Frame[0]/Icon/pin[0]`))} />
        <h2 className="wpl-title" {...fk(k(title.key))}>{title.value}</h2>
        <span className="wb-fill" aria-hidden="true" {...fk(k(`${D}/Frame[0]/Frame[0]`))} />
        <X size={18} {...fk(k(`${D}/Frame[0]/Icon/x[0]`))} />
      </div>
      <p className="wpl-line" {...fk(k(`${D}/Frame[1]`))}>
        <Alert size={16} {...fk(k(`${D}/Frame[1]/Icon/alert[0]`))} />
        <span {...fk(k(`${D}/Frame[1]/${F.a17}[0]`))}>{F.a17}</span>
      </p>
      <dl className="wpl-facts" {...fk(k(`${D}/Frame[2]`))}>
        {row(0, F.county, data(`${D}/Frame[2]/Frame[0]`))}
        {row(1, F.zoning, data(`${D}/Frame[2]/Frame[1]`))}
        {row(2, F.lot, data(`${D}/Frame[2]/Frame[2]`))}
        {row(3, data(`${D}/Frame[2]/Frame[3]`), F.scopeYes)}
      </dl>
      <p className="wpl-over" {...fk(k(`${D}/${F.over}[0]`))}>{F.over}</p>
      {best(3)}
      {best(4)}
      <section className="wpl-why" aria-label={F.why} {...fk(k(W))}>
        <h3 className="wpl-whyh" {...fk(k(`${W}/Frame[0]`))}><span {...fk(k(`${W}/Frame[0]/${F.why}[0]`))}>{F.why}</span></h3>
        <ul>{change(1)}{change(2)}</ul>
      </section>
      <span className="wpl-drivers" {...fk(k(`${D}/Frame[5]`))}>
        <Trace size={16} {...fk(k(`${D}/Frame[5]/Icon/trace[0]`))} />
        {txt(drivers.key, drivers.value)}
      </span>
      <Note k={k} />
    </aside>
  );
}

function bestText(s: Side | undefined): { main: string; sub: string } {
  if (!s || !s.best) return { main: PARCEL.nothing, sub: PARCEL.gBelow };
  const o = s.options.find((x) => x.option === s.best);
  if (!o) return { main: PARCEL.nothing, sub: PARCEL.gBelow };
  return { main: PARCEL.option(optionName(o.option), o.units), sub: PARCEL.gPositive(tenths(o.g_positive_share)) };
}

function LiveDrawer({ projectId, runId, hit, scenario, onClose }: { projectId: string; runId: string; hit: ParcelHit; scenario: string; onClose: () => void }): React.JSX.Element {
  const api = useApi();
  const p = useLoad(() => api.inspectParcel(projectId, runId, hit.co_no, hit.parcel_id, scenario), [api, projectId, runId, hit.co_no, hit.parcel_id, scenario]);
  const Pin = FIGMA_ICONS.pin;
  const X = FIGMA_ICONS.x;
  const Alert = FIGMA_ICONS.alert;
  const title = PARCEL.title(hit.parcel_id);
  const heading = useRef<HTMLHeadingElement | null>(null);
  useEffect(() => heading.current?.focus(), [hit.co_no, hit.parcel_id]);
  let body: React.ReactNode;
  if (p.state === "pending") body = <Pending />;
  else if (p.state === "error") body = <ErrorBox error={p.error} />;
  else if (!p.data.card) body = <p role="status">{p.data.card_note ? PARCEL.cardRefused(p.data.card_note) : PARCEL.noCard}</p>;
  else body = <CardBody card={p.data.card} scenario={p.data.scenario} />;
  return (
    <aside className="wpl-drawer" aria-label={title}>
      <div className="wpl-head">
        <Pin size={18} />
        <h2 className="wpl-title" ref={heading} tabIndex={-1}>{title}</h2>
        <span className="wb-fill" aria-hidden="true" />
        <button type="button" className="wpl-close" onClick={onClose} aria-label={PARCEL.close}><X size={18} /></button>
      </div>
      <p className="wpl-line">
        <Alert size={16} />
        <span>{p.state === "ready" && p.data.card ? p.data.card.line : PARCEL.a17}</span>
      </p>
      {body}
      {p.state === "ready" && p.data.card ? <SummaryBox projectId={projectId} runId={runId} hit={hit} scenario={scenario} /> : null}
      <Note />
    </aside>
  );
}

/** V28b (Q2): a model-written summary on request, by the provider held on Settings (its key only in the request header). */
function SummaryBox({ projectId, runId, hit, scenario }: { projectId: string; runId: string; hit: ParcelHit; scenario: string }): React.JSX.Element {
  const api = useApi();
  const [state, setState] = useState<{ text: string; by: string | null } | { error: unknown } | { off: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const write = async (): Promise<void> => {
    const unready = unreadyReason();
    if (unready !== null) return setState({ off: `${unready} Pick one in Settings.` });
    const auth = compileAuth();
    if (auth === null) return setState({ off: PARCEL.aiOff });
    setBusy(true);
    try {
      const got = await api.inspectParcel(projectId, runId, hit.co_no, hit.parcel_id, scenario, auth);
      const s = got.summary;
      setState(s && s.status === "ok" && s.text ? { text: s.text, by: s.written_by ?? null } : { off: s?.reason ?? PARCEL.noSummary });
    } catch (e) {
      setState({ error: e });
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="wpl-summary" aria-label={PARCEL.summary}>
      <button type="button" className="btn secondary m" onClick={() => void write()} disabled={busy}>{PARCEL.writeSummary}</button>
      {state && "text" in state ? (
        <div role="status">
          <p className="wpl-stext">{state.text}</p>
          <p className="wpl-slabel">{PARCEL.modelWritten(state.by)}</p>
        </div>
      ) : state && "off" in state ? <p role="status">{state.off}</p> : state && "error" in state ? <ErrorBox error={state.error} compact /> : null}
    </section>
  );
}

function CardBody({ card, scenario }: { card: Card; scenario: string }): React.JSX.Element {
  const today = card.sides.find((s) => s.side === "today" && s.scenario === "today");
  const bill = card.sides.find((s) => s.side === "bill" && s.scenario === scenario) ?? card.sides.find((s) => s.side === "bill");
  const ch = card.changes.find((c) => c.scenario === (bill?.scenario ?? scenario));
  const place = card.place;
  const facts = card.facts.filter((f) => f.scenario === (bill?.scenario ?? scenario) && f.side === "bill");
  const rows: Array<[string, string]> = [
    [PARCEL.county, place ? countyName(place.county_fips) : ""],
    [PARCEL.zoning, place ? PARCEL.zoningText(place.zoning_class, place.zoning_code, place.zoning_source) : PARCEL.notFound],
    [PARCEL.lot, place ? PARCEL.lotText(place.acres, place.use_code) : PARCEL.notFound],
    [PARCEL.inScope(bill?.scenario ?? scenario), ch ? (ch.in_scope ? PARCEL.yes : PARCEL.no) : PARCEL.notFound],
  ];
  const sideRow = (label: string, s: Side | undefined, cls: string) => {
    const b = bestText(s);
    return (
      <div className={`wpl-best${cls}`}>
        <span className="wpl-blabel">{label}</span>
        <span className="wpl-bval">
          <span className="wpl-bmain">{b.main}</span>
          <span className="wpl-bsub">{b.sub}</span>
          {s ? <span className="wpl-bsub">{PARCEL.chance(pct(s.yearly_chance.median), pct(s.yearly_chance.p10), pct(s.yearly_chance.p90))}</span> : null}
          {s ? <span className="wpl-bsub">{PARCEL.homes5(homes(s.homes_5y.median), homes(s.homes_5y.p10), homes(s.homes_5y.p90))}</span> : null}
        </span>
      </div>
    );
  };
  return (
    <>
      <dl className="wpl-facts">
        {rows.map(([a, b]) => (
          <div className="wpl-frow" key={a}><dt>{a}</dt><dd>{b}</dd></div>
        ))}
      </dl>
      <p className="wpl-over">{PARCEL.bestOver}</p>
      {sideRow(PARCEL.today, today, "")}
      {sideRow(PARCEL.under(bill?.scenario ?? scenario), bill, " bill")}
      <p className="wpl-label">{card.label}</p>
      {bill?.demand_limited_label ? <p className="wpl-label" role="note">{bill.demand_limited_label}</p> : null}
      <section className="wpl-why" aria-label={PARCEL.why}>
        <h3 className="wpl-whyh"><span>{PARCEL.why}</span></h3>
        {ch && ch.changes.length ? (
          <ul>
            {ch.changes.map((c) => (
              <li className="wpl-chg" key={c.field}>
                <div className="wpl-chead"><span className="wpl-cname">{c.field.replace(/_/g, " ")}</span></div>
                <div className="wpl-cvals">
                  <span>{PARCEL.todayVal(c.today)}</span>
                  {c.today_kind ? <span className={`wpl-kind${c.today_kind === PARCEL.proxy ? " proxy" : ""}`} title={c.today_source ?? undefined}><span>{c.today_kind}</span></span> : null}
                  <span className="wpl-after"><GlyphText text={PARCEL.billVal(c.bill)} /></span>
                </div>
                {c.rules.map((r) => (
                  <details className="wpl-rule" key={r.rule_id}>
                    <summary>{PARCEL.rule(r.rule_id, r.clause)}</summary>
                    {r.quote ? <q>{r.quote}</q> : <span>{PARCEL.noQuote}</span>}
                  </details>
                ))}
              </li>
            ))}
          </ul>
        ) : <p className="wpl-nochg">{PARCEL.noChange}</p>}
      </section>
      {facts.length ? (
        <table className="wpl-priced">
          <caption>{PARCEL.priced}</caption>
          <thead><tr><th scope="col">{PARCEL.option0}</th><th scope="col">{PARCEL.value}</th><th scope="col">{PARCEL.costs}</th><th scope="col">{PARCEL.margin}</th></tr></thead>
          <tbody>
            {facts.map((f) => (
              <tr key={f.option}>
                <th scope="row">{optionName(f.option)}{f.proxy ? ` (${PARCEL.proxy})` : ""}</th>
                <td>{PARCEL.usd(f.value)}</td>
                <td>{PARCEL.usd(f.cost_total)}</td>
                <td>{PARCEL.usd(f.residual)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </>
  );
}
