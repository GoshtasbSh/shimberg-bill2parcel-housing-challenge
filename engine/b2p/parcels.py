"""This module joins the Session 03 layers to parcels and holds the parcels view SQL.

build_parcel_joins writes one row per parcel with its flood zone, nearest stop, zoning
class (verified, else proxy) and ACSC area; parcels_sql adds rents, limits, millage,
impact fees and the demand ceiling by county. Session 03 made it from store.py's view.
"""

import importlib.util
import shutil
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from pyproj import Transformer

from b2p import store
from b2p.download import safe_child

JOINS = "store/parcel_joins"
ONE_MILE_M = 1609.344  # 5,280 international feet of 0.3048 m
# The Session 03 plan rule, not a FEMA ranking: SFHA first, then this zone order.
FLOOD_ORDER = ("V", "VE", "A", "AE", "AH", "AO", "AR", "A99", "X", "D")
SPATIAL = ("flood-nfhl", "transit-gtfs", "zoning-verified", "zoning-proxy")
_METERS = Transformer.from_crs(4326, 6439, always_xy=True)  # NAD83(2011) FL Albers
_NO_POINT = "no parcel point"
_NO_ZONING = "no verified class at the point and no zoning-proxy data"
_TYPES = {"co_no": pa.int16(), "sfha": pa.bool_(), "in_acsc": pa.bool_()}
_TYPES |= {"transit_dist_m": pa.float64(), "transit_within_1mi": pa.bool_()}
_TYPES |= {"zoning_confidence": pa.float64()}
Columns = dict[str, list[Any]]


def _part(data: Path, layer_id: str, co_no: int) -> pa.Table | None:
    path = data / layer_id / f"co_no={co_no:02d}" / "part.parquet"
    return pq.read_table(path) if path.is_file() else None


def _shapes(table: pa.Table) -> np.ndarray:
    """Return the table's WKB shapes with invalid ones repaired by make_valid."""
    shapes = shapely.from_wkb(table["geometry"].to_numpy(zero_copy_only=False))
    bad = ~shapely.is_missing(shapes) & ~shapely.is_valid(shapes)
    shapes[bad] = shapely.make_valid(shapes[bad])
    return np.asarray(shapes)


def _pick(values: list[Any], rows: np.ndarray) -> list[Any]:
    """Return values[row] per row, None where row is -1."""
    return list(np.array([*values, None], dtype=object)[rows])


def _best(points: np.ndarray, shapes: np.ndarray, keys: list[Any]) -> np.ndarray:
    """Return per point the covering shape that sorts first by keys, else -1.

    keys go least significant first (np.lexsort); the row number breaks the last tie.
    A point on an edge is inside (covered_by), so shared edges follow the keys too.
    """
    n = len(shapes)
    order = np.lexsort([np.arange(n), *keys])
    rank = np.empty(n, dtype=int)
    rank[order] = np.arange(n)
    point_no, shape_no = shapely.STRtree(shapes).query(points, predicate="covered_by")
    best = np.full(len(points), n)
    np.minimum.at(best, point_no, rank[shape_no])
    return np.where(best < n, order[np.minimum(best, max(n - 1, 0))], -1)


def _flood(points: np.ndarray, table: pa.Table | None) -> Columns:
    """Flood zone by point; NULL with a reason when no point, no data or no polygon."""
    has, none = ~shapely.is_missing(points), [None] * len(points)
    if table is None:
        why = ["no flood-nfhl data for this county" if h else _NO_POINT for h in has]
        return {"flood_zone": none, "sfha": none, "flood_reason": why}
    zone = table["fld_zone"].to_pylist()
    sfha = [v == "T" for v in table["sfha_tf"].to_pylist()]
    order = [FLOOD_ORDER.index(z) if z in FLOOD_ORDER else 99 for z in zone]
    best = _best(points, _shapes(table), [order, np.logical_not(sfha)])
    outside = np.where(has, "outside every flood zone polygon", _NO_POINT)
    reason = _pick(list(outside), np.where(best >= 0, -1, np.arange(len(has))))
    return {"flood_zone": _pick(zone, best), "sfha": _pick(sfha, best)} | {
        "flood_reason": reason
    }


def _transit(lon: np.ndarray, lat: np.ndarray, stops: pa.Table | None) -> Columns:
    """Nearest stop distance in EPSG:6439 meters; NULL beyond one mile."""
    has, none = np.isfinite(lon) & np.isfinite(lat), [None] * len(lon)
    if stops is None:
        return {"transit_dist_m": none, "transit_within_1mi": none}
    sx, sy = _METERS.transform(stops["lon"].to_numpy(), stops["lat"].to_numpy())
    px, py = _METERS.transform(lon[has], lat[has])
    (point_no, _), dist = shapely.STRtree(shapely.points(sx, sy)).query_nearest(
        shapely.points(px, py), max_distance=ONE_MILE_M, return_distance=True
    )
    near = np.full(len(lon), np.inf)
    np.minimum.at(near, np.flatnonzero(has)[point_no], dist)
    within = [
        bool(d <= ONE_MILE_M) if h else None for d, h in zip(near, has, strict=True)
    ]
    dist_m = [float(d) if w else None for d, w in zip(near, within, strict=True)]
    return {"transit_dist_m": dist_m, "transit_within_1mi": within}


def _verified(points: np.ndarray, table: pa.Table | None) -> Columns:
    """Class and code of the covering zoning polygon: classed only, smallest area,
    lowest id."""
    if table is None:
        return {"zclass": [None] * len(points), "zone_code": [None] * len(points)}
    table = table.filter(pc.is_valid(table["zclass"]))
    shapes = _shapes(table)
    meters = shapely.transform(
        shapes, lambda xy: np.column_stack(_METERS.transform(*xy.T))
    )
    best = _best(points, shapes, [table["objectid"].to_numpy(), shapely.area(meters)])
    return {k: _pick(table[k].to_pylist(), best) for k in ("zclass", "zone_code")}


def _rule(layer_id: str = "zoning-proxy") -> Any:
    """Load layers/<layer_id>/fetch.py: zoning-proxy holds load_lookup and
    proxy_class, zoning-verified holds code_confidence."""
    from b2p.registry import layers_dir

    script = layers_dir() / layer_id / "fetch.py"
    name = "b2p_rule_" + layer_id.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, script)
    if spec is None or spec.loader is None or not script.is_file():
        raise ValueError(f"layers/{layer_id}/fetch.py holds a zoning rule; not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _proxy(points: np.ndarray, uses: list[Any], table: pa.Table | None) -> Columns:
    """Proxy class, basis and confidence per parcel by the zoning-proxy rule."""
    keys = ("zclass", "basis", "confidence")
    if table is None:
        return {k: [None] * len(points) for k in keys}
    rule = _rule()
    lookup = rule.load_lookup()
    ids, codes = table["objectid"].to_pylist(), table["flu_l2"].to_pylist()
    flu: list[list[tuple[int, str]]] = [[] for _ in points]
    hits = shapely.STRtree(_shapes(table)).query(points, predicate="covered_by")
    for p, s in zip(*hits, strict=True):
        flu[p].append((ids[s], codes[s]))
    got = [rule.proxy_class(u, f, lookup) for u, f in zip(uses, flu, strict=True)]
    return {k: [g[k] for g in got] for k in keys}


def _zoning(found: Columns, proxy: Columns) -> Columns:
    """Verified class when there is one, else the proxy class with its confidence.

    A verified class has the confidence of its code (1.0 or NULL with a reason)."""
    verified = found["zclass"]
    rule = _rule("zoning-verified").code_confidence() if any(verified) else {}
    coded = [
        rule.get(c, (None, "zone code not in classes.yaml")) for c in found["zone_code"]
    ]
    source = [
        "verified" if v else ("proxy" if c else None)
        for v, c in zip(verified, proxy["zclass"], strict=True)
    ]
    conf = [
        c if s == "proxy" else (k[0] if s == "verified" else None)
        for c, s, k in zip(proxy["confidence"], source, coded, strict=True)
    ]
    why = [
        k[1] if s == "verified" else (None if s else _NO_ZONING)
        for s, k in zip(source, coded, strict=True)
    ]
    return {
        "zoning_verified_class": verified,
        "zoning_proxy_class": proxy["zclass"],
        "zoning_proxy_basis": proxy["basis"],
        "zoning_class": [
            v or c for v, c in zip(verified, proxy["zclass"], strict=True)
        ],
        "zoning_source": source,
        "zoning_confidence": conf,
        "zoning_reason": why,
    }


def _acsc(points: np.ndarray, data: Path) -> Columns:
    """In-area flag and name; among areas sharing a point the first name wins."""
    files = store._layer_files(data, "acsc-boundaries")
    if not files:
        return {"in_acsc": [None] * len(points), "acsc_name": [None] * len(points)}
    has = ~shapely.is_missing(points)
    table = pq.read_table(files[0], columns=["name", "geometry"])
    names = table["name"].to_pylist()
    best = _best(points, _shapes(table), [np.array(names, dtype=str)])
    found = [bool(b >= 0) if h else None for b, h in zip(best, has, strict=True)]
    return {"in_acsc": found, "acsc_name": _pick(names, best)}


def _use_codes(data: Path, co_no: int, ids: list[str]) -> list[Any]:
    """Return each parcel's NAL use code, picked as the parcels view picks it."""
    path = data / "nal-dor" / f"co_no={co_no:02d}" / "part.parquet"
    if not path.is_file():
        return [None] * len(ids)
    con = duckdb.connect()
    try:
        sql = ATTRIBUTES.format(source=store._source([path]))
        found = {str(r[1]): r[2] for r in con.sql(sql).fetchall()}
    finally:
        con.close()
    return [found.get(i) for i in ids]


def _county(data: Path, path: Path, co_no: int) -> pa.Table:
    """Return one county's joins, one row per parcel id (its first polygon row)."""
    table = pq.read_table(path, columns=["parcel_id", "lon", "lat"])
    keep = store._first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    ids = table["parcel_id"].take(keep).cast(pa.string()).to_pylist()
    has = np.isfinite(lon) & np.isfinite(lat)
    points = np.full(len(keep), None, dtype=object)
    points[has] = shapely.points(lon[has], lat[has])
    stops = None  # every county's stops, so a county line does not hide a stop
    if _part(data, "transit-gtfs", co_no) is not None:
        files = store.partitions(data / "transit-gtfs")
        stops = pa.concat_tables(
            pq.read_table(f, columns=["lon", "lat"]) for f in files
        )
    flu = _part(data, "zoning-proxy", co_no)
    uses = _use_codes(data, co_no, ids) if flu is not None else []
    proxy = _proxy(points, uses, flu)
    verified = _verified(points, _part(data, "zoning-verified", co_no))
    cols: Columns = {"co_no": [co_no] * len(ids), "parcel_id": ids}
    cols |= _flood(points, _part(data, "flood-nfhl", co_no))
    cols |= _transit(lon, lat, stops) | _zoning(verified, proxy) | _acsc(points, data)
    return pa.table(
        {k: pa.array(v, _TYPES.get(k, pa.string())) for k, v in cols.items()}
    )


def build_parcel_joins(data: Path) -> dict[str, int]:
    """Write store/parcel_joins/co_no=NN/part.parquet, swapped in whole; count rows."""
    polygons = store.partitions(data / store.LAYER_VIEWS["parcel_polygons"])
    if not polygons:
        raise ValueError("the parcel joins need parcels-fgio data")
    new = store.scratch_folder(data, "parcel-joins-")
    counts = dict.fromkeys(("parcels", "flood_zone", "verified", "proxy"), 0)
    try:
        for path in polygons:
            table = _county(data, path, int(path.parent.name.removeprefix("co_no=")))
            (new / path.parent.name).mkdir()
            pq.write_table(table, new / path.parent.name / "part.parquet")
            source = table["zoning_source"].to_pylist()
            counts["parcels"] += table.num_rows
            counts["flood_zone"] += table.num_rows - table["flood_zone"].null_count
            counts["verified"] += source.count("verified")
            counts["proxy"] += source.count("proxy")
        store.swap_in(new, safe_child(data, JOINS))
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return counts


def _share(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compared, matched and share (None when nothing is compared) for class pairs."""
    matches = sum(v == p for v, p in pairs)
    share = matches / len(pairs) if pairs else None
    return {"compared": len(pairs), "matches": matches, "share": share}


def _two_family_note(pairs: list[tuple[str, str]]) -> str | None:
    """Why verified two_family parcels never match, or None when there are none."""
    n = sum(v == "two_family" for v, _ in pairs)
    if not n:
        return None
    return (
        f"{n:,} parcel{'' if n == 1 else 's'} verified two_family never match: the "
        "proxy never predicts two_family because the DOR use codes have no duplex "
        "code (2026 NAL/SDF/NAP Users Guide, Field 8; duplexes fall under 008 "
        "Multi-family - fewer than 10 units)"
    )


def proxy_accuracy(data: Path, co_no: int) -> dict[str, Any]:
    """Share of parcels with both classes where proxy equals verified, with counts.

    excluding_other repeats the share over parcels whose verified class is not other.
    """
    path = data / JOINS / f"co_no={co_no:02d}" / "part.parquet"
    if not path.is_file():
        raise ValueError(
            f"no parcel joins for county {co_no}; run b2p data build-store"
        )
    rows = pq.read_table(path, columns=["zoning_verified_class", "zoning_proxy_class"])
    pairs = [(v, p) for v, p in zip(*rows.to_pydict().values(), strict=True) if v and p]
    confusion: dict[str, dict[str, int]] = {}
    for v, p in pairs:
        confusion.setdefault(v, {})[p] = confusion.get(v, {}).get(p, 0) + 1
    kept = [(v, p) for v, p in pairs if v != "other"]
    return (
        {"co_no": co_no}
        | _share(pairs)
        | {"excluding_other": _share(kept), "two_family_note": _two_family_note(pairs)}
        | {"confusion": confusion}
    )


# One attribute row per parcel, so a duplicate NAL id cannot add parcels to the view;
# the order makes the pick the same on every build.
ATTRIBUTES = (
    "SELECT co_no, parcel_id, dor_uc, jv, lnd_val, tot_lvg_area, act_yr_blt, "
    "homestead, phy_zipcd, tax_auth_cd FROM {source} QUALIFY row_number() OVER "
    "(PARTITION BY co_no, parcel_id ORDER BY asmnt_yr DESC, dor_uc, jv, lnd_val, "
    "tot_lvg_area, act_yr_blt, homestead, phy_zipcd, tax_auth_cd) = 1"
)
# Typed empty stand-ins for absent views, so every column exists with NULLs.
_EMPTY = {
    "parcel_attributes": "co_no SMALLINT, asmnt_yr BIGINT, jv BIGINT, lnd_val BIGINT, "
    "tot_lvg_area BIGINT, act_yr_blt BIGINT, homestead BOOLEAN, parcel_id, dor_uc, "
    "phy_zipcd, tax_auth_cd",
    "parcel_place": "co_no SMALLINT, parcel_id, place_geoid",
    "rents": "kind, county_fips, zip, hud_area_code, fmr_0 INTEGER, fmr_1 INTEGER, "
    "fmr_2 INTEGER, fmr_3 INTEGER, fmr_4 INTEGER",
    "income_limits": "county_fips, category_pct SMALLINT, hera_special BOOLEAN, "
    "income_p4 INTEGER, rent_0br INTEGER, rent_1br INTEGER, rent_2br INTEGER, "
    "rent_3br INTEGER, rent_4br INTEGER",
    "millage": "kind, co_no SMALLINT, tax_year SMALLINT, tax_auth_cd, "
    "total_millage DOUBLE",
    "impact_fees": "county_fips, place_geoid, applies_in, category, jurisdiction, "
    "housing_type, status, basis, amount DOUBLE",
    "bebr_projections": "county_fips, ceiling_units_per_year DOUBLE",
    "parcel_joins": "co_no SMALLINT, parcel_id, flood_zone, sfha BOOLEAN, "
    "flood_reason, transit_dist_m DOUBLE, transit_within_1mi BOOLEAN, zoning_class, "
    "zoning_source, zoning_confidence DOUBLE, zoning_reason, in_acsc BOOLEAN, "
    "acsc_name",
}
_VIEW = Path(__file__).with_name("parcels_view.sql")


def _empty(view: str) -> str:
    """Return a CTE named view with the typed columns of _EMPTY and no rows."""
    cols = [c.split() for c in _EMPTY[view].split(", ")]
    typed = (f"NULL::{c[1] if len(c) > 1 else 'VARCHAR'} AS {c[0]}" for c in cols)
    return f"{view} AS (SELECT {', '.join(typed)} WHERE false),"


def parcels_sql(views: set[str]) -> str:
    """Return CREATE VIEW parcels over the polygons, one row per polygon row.

    An absent layer view is replaced by a typed empty stand-in, so its columns are NULL
    and the row count never depends on which layers are present. A place code is empty
    for a point outside every place and NULL with no point, no id or no places layer.
    """
    place = "CASE WHEN p.lon IS NULL OR p.lat IS NULL OR p.parcel_id IS NULL THEN NULL "
    place += "ELSE coalesce(pp.place_geoid, '') END"
    return _VIEW.read_text(encoding="utf-8").format(
        empty=" ".join(_empty(v) for v in _EMPTY if v not in views),
        place=place if "parcel_place" in views else "NULL::VARCHAR",
        sqft=repr(store.SQFT_PER_M2),
        fips=", ".join(f"({n}, '{code}')" for n, code in store.COUNTY_FIPS.items()),
        attributes=ATTRIBUTES.format(source="parcel_attributes"),
    )
