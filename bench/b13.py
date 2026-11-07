"""This is the B13 bench of Session V07 (06-DESIGN D-3.7, D-4.4; AMENDMENT-A2 A2-10): it
times the parcel to district point join (median of warm runs, peak RSS), counts atoms
before and after the geo cell key and with the place key, and measures the per-draw
geo-cell output bytes of both A2-10 routes against the D-4.4 256 MB cap.

Run: uv run python -m bench.b13 [--warm 5] [--json out.json]. It reads B2P_DATA_DIR
(the store and data/geo point join files must exist) and the five default scenarios.
"""

from __future__ import annotations

import argparse
import json
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

# D-4.4 sizes: per-draw outputs per geo cell x side, float64, 1,024 draws, 8 sides
# (today once plus the bill scenarios; the D-4.4 figure assumes 8), cap 256 MB.
DRAWS = 1024
SIDES = 8
BYTES = 8
CAP = 256 * 1024**2
# estimate: a statewide overlay piece counts as a cell only above 1 hectare, so
# boundary slivers of independently drawn TIGER layers are not counted.
SLIVER_M2 = 10_000.0


def cell_bytes(cells: int, sides: int = SIDES) -> int:
    """D-4.4 geo-cell outputs: cells x sides x draws x 8 B."""
    return cells * sides * DRAWS * BYTES


def _rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 1024**2 if sys.platform == "darwin" else peak / 1024


def join_wall(data: Path, warm: int) -> dict[str, Any]:
    """Time build_district_lookup: one cold run thrown away, then warm runs."""
    from b2p.districts import build_district_lookup

    build_district_lookup(data)
    walls = []
    report = None
    for _ in range(warm):
        start = time.perf_counter()
        report = build_district_lookup(data)
        walls.append(time.perf_counter() - start)
    if report is None:
        raise ValueError("--warm must be at least 1")
    return {
        "samples_s": walls,
        "median_s": statistics.median(walls),
        "rss_peak_mb": _rss_mb(),
        "report": report.__dict__,
    }


def atom_counts(data: Path) -> dict[str, Any]:
    """Atoms and cells of the Alachua default run without cells, with the geo cell
    and with the geo cell plus place (one deterministic run, three histogram builds)."""
    import numpy as np
    import pyarrow.compute as pc  # type: ignore[import-untyped]
    from b2p.assumptions import load_assumptions
    from b2p.histograms import HistogramSettings, build
    from b2p.pipeline import ASSUMPTIONS, rules_path, run_deterministic_with_parcels
    from b2p.runnames import DEFAULT_SCENARIOS

    s = load_assumptions(ASSUMPTIONS)
    settings = HistogramSettings.from_assumptions(s)
    paths = [str(rules_path(n)) for n in DEFAULT_SCENARIOS]
    with tempfile.TemporaryDirectory() as tmp:
        det, table = run_deterministic_with_parcels([11], paths, Path(tmp), data)
        ids = [
            str(i["id"])
            for i in json.loads((det / "run.json").read_text())["scenarios"]
        ]
        plain = table.drop_columns(["sldl", "sldu"])
        out: dict[str, Any] = {"parcels": table.num_rows, "sides": len(ids) + 1}
        for name, t, key in (("before", plain, False), ("geo_cell", table, False),
                             ("geo_cell_place", table, True)):  # fmt: skip
            start = time.perf_counter()
            h = build(det, ids, settings, data, t, key)
            out[name] = {
                "atoms": int(h.atom_stratum.size),
                "strata": len(h.strata),
                "cells": len(h.cells),
                "build_s": time.perf_counter() - start,
                "units": float(np.sum(h.atom_units)),
                "parcels_in_atoms": int(np.sum(h.atom_parcels)),
            }
        # Geo cells as D-4.4 counts them: county x House x Senate (x place).
        place = pc.fill_null(table["place_geoid"], "")
        keys = {
            "geo_cells": ["county_fips", "sldl", "sldu"],
            "geo_place_cells": ["county_fips", "sldl", "sldu", "place_geoid"],
            "places": ["place_geoid"],
        }
        filled = table.set_column(
            table.column_names.index("place_geoid"), "place_geoid", place
        )
        for name, cols in keys.items():
            out[name] = filled.group_by(cols).aggregate([]).num_rows
    return out


def statewide_cells(data: Path) -> dict[str, Any]:
    """estimate: statewide geo cells from the TIGER polygons alone (no parcels): the
    pieces of county x House x Senate, and of that x place (places-census, 411 Florida
    incorporated places) plus each cell's unincorporated rest, above SLIVER_M2."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]
    import shapely  # type: ignore[import-untyped]
    from b2p import districts, states
    from b2p.geo import project

    pack = states.active()
    paths = districts.files(data)

    def read(path: Path, code: str) -> tuple[list[str], list[Any]]:
        t = pq.read_table(path, columns=[code, "geometry"])
        shapes = shapely.make_valid(
            shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False))
        )
        return t[code].to_pylist(), project(list(shapes), "EPSG:4269", pack.metric_crs)

    start = time.perf_counter()
    county = read(paths["county"], "GEOID")
    house = read(paths["sldl"], "SLDLST")
    senate = read(paths["sldu"], "SLDUST")
    places_path = next((data / "places-census").rglob("*.parquet"))
    place = read(places_path, "place_geoid")

    def overlay(
        a: tuple[list[Any], list[Any]], b: tuple[list[str], list[Any]]
    ) -> tuple[list[Any], list[Any]]:
        tree = shapely.STRtree(b[1])
        keys, shapes = [], []
        for k, g in zip(a[0], a[1], strict=True):
            for j in tree.query(g, predicate="intersects"):
                piece = shapely.intersection(g, b[1][j])
                if shapely.area(piece) > SLIVER_M2:
                    keys.append((*((k,) if isinstance(k, str) else k), b[0][j]))
                    shapes.append(piece)
        return keys, shapes

    cells = overlay(overlay(county, house), senate)
    with_place = overlay(cells, place)
    tree = shapely.STRtree(place[1])
    rest = 0
    for g in cells[1]:
        near = tree.query(g, predicate="intersects")
        left = (
            shapely.difference(g, shapely.union_all([place[1][j] for j in near]))
            if near.size
            else g
        )
        rest += int(shapely.area(left) > SLIVER_M2)
    return {
        "geo_cells": len(cells[0]),
        "geo_place_pieces": len(with_place[0]),
        "unincorporated_pieces": rest,
        "geo_place_cells": len(with_place[0]) + rest,
        "sliver_m2": SLIVER_M2,
        "seconds": time.perf_counter() - start,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.b13")
    parser.add_argument("--warm", type=int, default=5)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--skip", default="", help="comma list: join,atoms,statewide")
    args = parser.parse_args(argv)
    from b2p.download import data_dir

    data = data_dir()
    skip = set(args.skip.split(","))
    out: dict[str, Any] = {}
    if "join" not in skip:
        out["join"] = join_wall(data, args.warm)
    if "atoms" not in skip:
        out["alachua"] = atom_counts(data)
        a = out["alachua"]
        out["bytes_alachua"] = {
            "route_a_place_in_key": cell_bytes(a["geo_place_cells"]),
            "route_b_geo_cells": cell_bytes(a["geo_cells"]),
            "cap": CAP,
        }
    if "statewide" not in skip:
        w = statewide_cells(data)
        out["statewide_estimate"] = w | {
            "route_a_bytes": cell_bytes(w["geo_place_cells"]),
            "route_b_bytes": cell_bytes(w["geo_cells"]),
            "formula": "cells x 8 sides x 1,024 draws x 8 B",
        }
    text = json.dumps(out, indent=2, sort_keys=True, default=str)
    print(text)
    if args.json:
        from b2p.io import atomic_write

        atomic_write(args.json, text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
