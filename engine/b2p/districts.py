"""This module joins each parcel's representative point to its state House and Senate
district (06-DESIGN D-3.7, B13) and writes store/parcel_districts/co_no=NN/part.parquet
with co_no, parcel_id, sldl and sldu; the geo cell is county x sldl x sldu (D-4.4).
Session V07 made it after the place lookup in b2p.store, which it mirrors.

Join rules. The point is the V06 parcels-fgio lon, lat (centroid of the unioned shape
when inside, else its point on surface), never moved. A point on a boundary counts as
inside (covers); a point inside two districts of one chamber (a shared edge) takes the
lowest GEOID, so each parcel has exactly one district per chamber. A point outside
every district, or a parcel without a point, gets NULL and is counted, never dropped.
The point's TIGER county is checked against the parcel's county and mismatches counted.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from b2p import states
from b2p.download import safe_child

if TYPE_CHECKING:
    import numpy as np
    import pyarrow as pa  # type: ignore[import-untyped]

LOOKUP = "store/parcel_districts"
REPORT = "report.json"  # the counts of the build, next to the partitions
# Lookup column -> point join layer key of the state pack.
CHAMBERS: dict[str, str] = {"sldl": "house", "sldu": "senate"}


@dataclass
class DistrictReport:
    """Counts of one district lookup build (b2p data build-store prints them)."""

    parcels: int = 0  # distinct parcel ids written
    no_point: int = 0  # parcels without a finite point (NULL districts)
    ties: dict[str, int] = field(default_factory=dict)  # points in two districts
    outside: dict[str, int] = field(default_factory=dict)  # points in no district
    districts: dict[str, int] = field(default_factory=dict)  # districts with parcels
    county_mismatch: int = 0  # point's TIGER county differs from the parcel's county
    county_outside: int = 0  # point lies in no TIGER county
    cells: int = 0  # distinct (county, sldl, sldu) geo cells with parcels
    seconds: float = 0.0  # wall of the join and the writes

    def lines(self) -> list[str]:
        out = [f"district parcels: {self.parcels:,} (no point: {self.no_point:,})"]
        for col in CHAMBERS:
            out.append(
                f"district {col}: {self.districts.get(col, 0)} districts, "
                f"{self.ties.get(col, 0):,} boundary ties (lowest GEOID), "
                f"{self.outside.get(col, 0):,} outside every district (NULL)"
            )
        out.append(
            f"district county check: {self.county_mismatch:,} mismatches, "
            f"{self.county_outside:,} outside every county"
        )
        out.append(f"geo cells: {self.cells:,}; join wall {self.seconds:.3f} s")
        return out


def files(data: Path, pack: states.StatePack | None = None) -> dict[str, Path]:
    """Return the point join files the lookup reads: sldl, sldu and county."""
    p = pack or states.active()
    root = data / "geo" / p.id
    keys = {**CHAMBERS, "county": "counties"}
    return {col: root / states.join_file(p, key) for col, key in keys.items()}


def ready(data: Path) -> bool:
    """Return whether every point join file of the active pack is in data/geo."""
    return all(path.is_file() for path in files(data).values())


def _shapes(path: Path, code: str) -> tuple[np.ndarray, np.ndarray]:
    """Return the shapes sorted by GEOID (invalid ones repaired) and their codes."""
    import numpy as np
    import pyarrow.parquet as pq  # type: ignore[import-untyped]
    import shapely  # type: ignore[import-untyped]

    columns = ["GEOID", "geometry"] if code == "GEOID" else ["GEOID", code, "geometry"]
    table = pq.read_table(path, columns=columns).sort_by("GEOID")
    shapes = shapely.from_wkb(table["geometry"].to_numpy(zero_copy_only=False))
    bad = ~shapely.is_valid(shapes)
    shapes[bad] = shapely.make_valid(shapes[bad])
    return shapes, np.array(table[code].to_pylist(), dtype=object)


def _first(
    tree: Any, shapes: np.ndarray, codes: np.ndarray, n: int
) -> tuple[np.ndarray, int, int]:
    """Return per point the code of the lowest-GEOID shape covering it (None when no
    shape does), the points covered by two or more shapes and those covered by none."""
    import numpy as np

    shape_no, point_no = tree.query(shapes, predicate="covers")
    best = np.full(n, len(codes))
    np.minimum.at(best, point_no, shape_no)
    hits = np.bincount(point_no, minlength=n)
    found = best < len(codes)
    out = np.full(n, None, dtype=object)
    out[found] = codes[best[found]]
    return out, int((hits > 1).sum()), int((~found).sum())


def _first_rows(ids: pa.ChunkedArray) -> np.ndarray:
    """Return the row numbers of the first row of each parcel id, nulls left out (the
    place lookup's rule, so both lookups hold the same parcels)."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc  # type: ignore[import-untyped]

    rows = pa.table({"parcel_id": ids, "i": np.arange(len(ids))})
    first = rows.group_by("parcel_id", use_threads=False).aggregate([("i", "min")])
    first = first.filter(pc.is_valid(first["parcel_id"]))
    return np.sort(first["i_min"].to_numpy())


def _join(
    table: pa.Table,
    layers: dict[str, tuple[np.ndarray, np.ndarray]],
    fips: str,
    report: DistrictReport,
) -> pa.Table:
    """Return co_no, parcel_id, sldl, sldu for one county, one row per parcel id."""
    import numpy as np
    import pyarrow as pa
    import shapely

    keep = _first_rows(table["parcel_id"])
    lon = table["lon"].to_numpy(zero_copy_only=False)[keep].astype(float)
    lat = table["lat"].to_numpy(zero_copy_only=False)[keep].astype(float)
    has = np.isfinite(lon) & np.isfinite(lat)
    n = int(has.sum())
    tree = shapely.STRtree(shapely.points(lon[has], lat[has]))
    cols: dict[str, np.ndarray] = {}
    for col in (*CHAMBERS, "county"):
        found, ties, outside = _first(tree, *layers[col], n)
        full = np.full(len(keep), None, dtype=object)
        full[has] = found
        cols[col] = full
        if col in CHAMBERS:
            report.ties[col] = report.ties.get(col, 0) + ties
            report.outside[col] = report.outside.get(col, 0) + outside
        else:
            report.county_outside += outside
            report.county_mismatch += int(
                sum(c is not None and c != fips for c in found)
            )
    report.parcels += len(keep)
    report.no_point += len(keep) - n
    return pa.table(
        {
            "co_no": table["co_no"].take(keep).cast(pa.int16()),
            "parcel_id": table["parcel_id"].take(keep).cast(pa.string()),
            **{c: pa.array(cols[c], pa.string()) for c in CHAMBERS},
        }
    )


def build_district_lookup(data: Path) -> DistrictReport:
    """Write store/parcel_districts/co_no=NN/part.parquet from parcel points and the
    data/geo district files; the whole lookup goes to a temp folder first, then is
    swapped in. Raise ValueError when parcels or a point join file are missing."""
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    from b2p.datalock import layer_dir
    from b2p.store import (
        COUNTY_FIPS,
        LAYER_VIEWS,
        partitions,
        scratch_folder,
        swap_in,
    )

    start = time.perf_counter()
    polygons = partitions(layer_dir(LAYER_VIEWS["parcel_polygons"], data))
    paths = files(data)
    missing = [str(p) for p in paths.values() if not p.is_file()]
    if not polygons or missing:
        raise ValueError(
            "the district lookup needs parcels-fgio and the point join files "
            "(b2p geo build --point-join house,senate); missing: "
            f"{missing or 'parcels'}"
        )
    layers = {
        "sldl": _shapes(paths["sldl"], "SLDLST"),
        "sldu": _shapes(paths["sldu"], "SLDUST"),
        "county": _shapes(paths["county"], "GEOID"),
    }
    report = DistrictReport()
    new = scratch_folder(data, "parcel-districts-")
    seen: dict[str, set[str]] = {c: set() for c in CHAMBERS}
    cells: set[tuple[int, str | None, str | None]] = set()
    try:
        for path in polygons:
            columns = ["co_no", "parcel_id", "lon", "lat"]
            source = pq.read_table(path, columns=columns)
            co_no = int(path.parent.name.split("=")[1])
            out = _join(source, layers, COUNTY_FIPS[co_no], report)
            for col in CHAMBERS:
                seen[col] |= {v for v in pc.unique(out[col]).to_pylist() if v}
            pairs = out.group_by(["sldl", "sldu"]).aggregate([]).to_pylist()
            cells |= {(co_no, r["sldl"], r["sldu"]) for r in pairs}
            part = new / path.parent.name / "part.parquet"
            part.parent.mkdir()
            pq.write_table(out, part, compression="zstd")
        report.districts = {c: len(v) for c, v in seen.items()}
        report.cells = len(cells)
        report.seconds = time.perf_counter() - start
        (new / REPORT).write_text(
            json.dumps(asdict(report), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        swap_in(new, safe_child(data, LOOKUP))
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return report


def last_report(data: Path) -> DistrictReport | None:
    """Return the counts the last lookup build wrote next to it, or None."""
    path = data / LOOKUP / REPORT
    if not path.is_file():
        return None
    return DistrictReport(**json.loads(path.read_text(encoding="utf-8")))
