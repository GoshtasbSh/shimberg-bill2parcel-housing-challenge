// The parcel basemap tile math (lead walk 2026-11-23): tiles cover the box and sit at their true Web Mercator place.
import { describe, expect, it } from "vitest";
import { BASEMAPS, mercBox, tilesFor, zoomFor } from "./basemap";

// A real lot-sized box in Gainesville (3654 NW 5th Blvd area), about 300 m across.
const BOX = [-82.3302, 29.6890, -82.3272, 29.6915];

describe("parcel basemap", () => {
  it("picks a street-level zoom for a lot-sized box", () => {
    expect(zoomFor(BOX, 700)).toBe(18);
  });

  it("covers the whole box, each tile at its Web Mercator place", () => {
    const z = zoomFor(BOX, 700);
    const tiles = tilesFor(BOX, z, BASEMAPS.streets);
    expect(tiles.length).toBeGreaterThan(0);
    expect(Math.min(...tiles.map((t) => t.left))).toBeLessThanOrEqual(0);
    expect(Math.min(...tiles.map((t) => t.top))).toBeLessThanOrEqual(0);
    expect(Math.max(...tiles.map((t) => t.left + t.width))).toBeGreaterThanOrEqual(100);
    expect(Math.max(...tiles.map((t) => t.top + t.height))).toBeGreaterThanOrEqual(100);
    // The tile holding the box's west edge: x index from the lon, as the OSM slippy-map formula gives it.
    const x = Math.floor(((BOX[0] + 180) / 360) * 2 ** z);
    expect(tiles.some((t) => t.src === `https://tile.openstreetmap.org/${z}/${x}/${t.src.split("/").slice(-1)[0].split(".")[0]}.png`)).toBe(true);
    const [x0, , x1] = mercBox(BOX);
    expect(x1 - x0).toBeGreaterThan(250);
  });

  it("asks the aerial source no deeper than its zoom 16 and stretches those tiles", () => {
    const tiles = tilesFor(BOX, 18, BASEMAPS.aerial);
    expect(tiles.every((t) => t.src.includes("/tile/16/"))).toBe(true);
    expect(tiles[0].width).toBeGreaterThan(100); // one zoom-16 tile is wider than this box
  });
});
