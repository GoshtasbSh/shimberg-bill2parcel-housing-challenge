// The parcel lookup's basemap (lead walk 2026-11-23): which Web Mercator tiles cover the sketch's lon/lat box and where each sits, in
// percent of that box, so the real parcel outlines (drawn by the API in Web Mercator) lie on the map at their true place. Two public
// sources: OpenStreetMap streets (ODbL, attribution shown) and USGS The National Map orthoimagery (public domain, cached to zoom 16 in
// Alachua, so deeper zooms stretch zoom-16 tiles). Pure functions; the page draws the tiles.

export type Basemap = { id: "streets" | "aerial"; url: (z: number, x: number, y: number) => string; maxZoom: number; credit: string; creditUrl: string };

export const BASEMAPS: Record<Basemap["id"], Basemap> = {
  streets: {
    id: "streets",
    url: (z, x, y) => `https://tile.openstreetmap.org/${z}/${x}/${y}.png`,
    maxZoom: 19,
    credit: "© OpenStreetMap contributors",
    creditUrl: "https://www.openstreetmap.org/copyright",
  },
  aerial: {
    id: "aerial",
    url: (z, x, y) => `https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/${z}/${y}/${x}`,
    maxZoom: 16,
    credit: "USGS The National Map: Orthoimagery (public domain)",
    creditUrl: "https://www.usgs.gov/programs/national-geospatial-program/national-map",
  },
};

const R = 6378137;
const HALF = Math.PI * R; // half the Web Mercator world width, metres
export const mercX = (lon: number): number => (R * lon * Math.PI) / 180;
export const mercY = (lat: number): number => R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));

/** The box in Web Mercator metres: x0, y0 (south), x1, y1 (north). */
export function mercBox(box: readonly number[]): [number, number, number, number] {
  const [w, s, e, n] = box;
  return [mercX(w), mercY(s), mercX(e), mercY(n)];
}

/** The zoom whose 256 px tiles show the box about `px` pixels wide, between 3 and 21. */
export function zoomFor(box: readonly number[], px: number): number {
  const [x0, , x1] = mercBox(box);
  const z = Math.floor(Math.log2((px * 2 * HALF) / (256 * Math.max(x1 - x0, 1e-6))));
  return Math.min(21, Math.max(3, z));
}

export type Tile = { src: string; left: number; top: number; width: number; height: number; key: string };

/** The tiles of `map` covering the box at zoom z (fetched at most at the map's maxZoom), placed in percent of the box. */
export function tilesFor(box: readonly number[], z: number, map: Basemap, cap = 120): Tile[] {
  const [x0, y0, x1, y1] = mercBox(box);
  const tz = Math.min(z, map.maxZoom);
  const n = 2 ** tz;
  const span = (2 * HALF) / n;
  const w = x1 - x0;
  const h = y1 - y0;
  const i0 = Math.floor((x0 + HALF) / span);
  const i1 = Math.floor((x1 + HALF) / span);
  const j0 = Math.floor((HALF - y1) / span);
  const j1 = Math.floor((HALF - y0) / span);
  const out: Tile[] = [];
  for (let j = j0; j <= j1; j++) {
    for (let i = i0; i <= i1; i++) {
      if (out.length >= cap || i < 0 || j < 0 || i >= n || j >= n) continue;
      const left = ((i * span - HALF - x0) / w) * 100;
      const top = ((y1 - (HALF - j * span)) / h) * 100;
      out.push({ src: map.url(tz, i, j), left, top, width: (span / w) * 100, height: (span / h) * 100, key: `${map.id}/${tz}/${i}/${j}` });
    }
  }
  return out;
}
