"""This file builds the run's place map for the workbench results and parcel lookup:
each city of the run's counties and the unincorporated land left over, as Web Mercator
outlines with the place rollup's median change and 8 in 10 range.

The lead made it on 2026-11-25 (team lead: the results showed a grey Florida outline,
so where a bill adds homes could not be seen). Outlines come from the store's counties
and places tables (Census TIGER/Line, places-census layer); numbers come from the run's
place rollup unit only. The app colours them from the theme and lays them on the same
basemap as the parcel sketch, placed by map_box (west, south, east, north).
"""

from __future__ import annotations

import threading
from typing import Annotated, Any, Literal

import duckdb
import numpy as np
import pyproj
import shapely  # type: ignore[import-untyped]
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, settings_of
from b2p_api.runs import PlacesUnit, get_places

router = APIRouter(
    tags=["runs"],
    responses={
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    },
)
SettingsDep = Annotated[Settings, Depends(settings_of)]

SIMPLIFY_M = 30.0  # outline tolerance in Web Mercator metres (a city map, not a survey)
PAD = 0.03  # share of the box added on each side, so outlines do not touch the edge
_LOCK = threading.Lock()  # pyproj transformers are not thread safe
_TO_MERC = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)


class PlaceShape(BaseModel):
    """One outline: a city (place), the unincorporated rest of a county, or the county
    line. d is SVG path data in the map's view box (numbers and M, L, Z only)."""

    id: str
    kind: Literal["place", "rest", "county"]
    name: str | None
    d: str
    area: float
    median: float | None = None
    p10: float | None = None
    p90: float | None = None


class PlaceMap(BaseModel):
    """The outlines of the run's counties for one scenario, in a view box of Web
    Mercator metres with y flipped (x, -y), and the lon/lat box of that view."""

    scenario: str
    view_box: list[float] = Field(min_length=4, max_length=4)
    map_box: list[float] = Field(min_length=4, max_length=4)
    shapes: list[PlaceShape]


def _merc(geom: Any) -> Any:
    def fwd(xy: np.ndarray) -> np.ndarray:
        with _LOCK:
            x, y = _TO_MERC.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, fwd)


def _rings(geom: Any) -> list[Any]:
    polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    out = []
    for p in polys:
        if p.geom_type != "Polygon" or p.is_empty:
            continue
        out.append(p.exterior)
        out.extend(p.interiors)
    return out


def _path(geom: Any) -> str:
    parts = []
    for ring in _rings(geom):
        pts = np.asarray(ring.coords)[:-1]
        if len(pts) < 3:
            continue
        xy = [f"{x:.1f} {-y:.1f}" for x, y in pts]
        parts.append("M" + xy[0] + "L" + " ".join(xy[1:]) + "Z")
    return "".join(parts)


# One fixed query per table (no names built into SQL): key column, then geometry.
_QUERIES: dict[str, str] = {
    "counties": "select county_fips, geometry from counties where county_fips = any(?)",
    "places": "select place_geoid, geometry from places where place_geoid = any(?)",
}


def _geoms(
    con: duckdb.DuckDBPyConnection, table: Literal["counties", "places"], ids: list[str]
) -> dict[str, Any]:
    if not ids:
        return {}
    rows = con.execute(_QUERIES[table], [ids]).fetchall()
    return {
        str(k): shapely.make_valid(shapely.from_wkb(bytes(g))) for k, g in rows if g
    }


def place_map(
    con: duckdb.DuckDBPyConnection, unit: PlacesUnit, scenario: str
) -> PlaceMap:
    """The place map of one scenario of the unit; LookupError when the unit holds no
    county of that scenario."""
    counties = [c for c in unit.counties if c.scenario == scenario]
    if not counties:
        raise LookupError(scenario)
    cgeo = _geoms(con, "counties", [c.county_fips for c in counties])
    pgeo = _geoms(con, "places", [p.place for c in counties for p in c.places])
    shapes: list[PlaceShape] = []
    lonlat = []
    for c in counties:
        county = cgeo.get(c.county_fips)
        if county is None:
            continue
        lonlat.append(county)
        cm = _merc(county).simplify(SIMPLIFY_M)
        inside = []
        for p in c.places:
            g = pgeo.get(p.place)
            if g is None:
                continue
            pm = _merc(g).simplify(SIMPLIFY_M).intersection(cm)
            if pm.is_empty:
                continue
            inside.append(pm)
            shapes.append(
                PlaceShape(
                    id=f"place:{p.place}", kind="place", name=p.name, d=_path(pm),
                    area=float(pm.area), median=p.median, p10=p.p10, p90=p.p90,
                )
            )  # fmt: skip
        rest = cm.difference(shapely.union_all(inside)) if inside else cm
        u = c.unincorporated
        shapes.append(
            PlaceShape(
                id=f"rest:{c.county_fips}", kind="rest", name=None, d=_path(rest),
                area=float(rest.area), median=u.median, p10=u.p10, p90=u.p90,
            )
        )  # fmt: skip
        whole = c.county
        shapes.append(
            PlaceShape(
                id=f"county:{c.county_fips}", kind="county", name=None, d=_path(cm),
                area=float(cm.area), median=whole.median, p10=whole.p10, p90=whole.p90,
            )
        )  # fmt: skip
    if not lonlat:
        raise LookupError(scenario)
    w, s, e, n = shapely.total_bounds(lonlat)
    dx, dy = (e - w) * PAD, (n - s) * PAD
    box = [float(w - dx), float(s - dy), float(e + dx), float(n + dy)]
    with _LOCK:
        (x0, x1), (y0, y1) = _TO_MERC.transform([box[0], box[2]], [box[1], box[3]])
    view = [
        round(float(x0), 1),
        round(float(-y1), 1),
        round(float(x1 - x0), 1),
        round(float(y1 - y0), 1),
    ]
    return PlaceMap(scenario=scenario, view_box=view, map_box=box, shapes=shapes)


@router.get("/projects/{project_id}/runs/{run_id}/places/map")
def get_place_map(
    project_id: str,
    run_id: str,
    s: SettingsDep,
    scenario: Annotated[str, Query(min_length=1, max_length=200)],
) -> PlaceMap:
    """The run's place map for one scenario: 404 no_places for a run without a place
    rollup, 404 no_scenario for a scenario the rollup does not hold."""
    unit = get_places(project_id, run_id, s)
    try:
        return place_map(store.store_cursor(s), unit, scenario)
    except LookupError:
        raise Refusal(
            404, "no_scenario", "This run's place rollup has no such scenario."
        ) from None
