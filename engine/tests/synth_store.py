"""This module writes the clearly synthetic data folder for the DuckDB store tests.

Fifty parcels in two counties, two side by side municipalities, two polygons without
NAL rows and one NAL row without a polygon. Session 02 made it; nothing is committed.
Session 05 added build_sample and write_illustrative_assumptions, and a main so make
reproduce-sample can build the store: python engine/tests/synth_store.py <folder>
[<illustrative assumptions file>]. Its final fix gives county 12 a ceiling row in the
sample, so a two-county run works with the demand ceiling on. Session V13 moves
the hard-cost cut to the two BPS scales (synth_parcels writes the BPS rows).
"""

import sys
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import shapely
import yaml

# Two synthetic municipalities side by side, in lon, lat degrees (EPSG:4269).
CITY_A = ("1200001", "Synthetic City A", (-82.40, 29.60, -82.30, 29.70))
CITY_B = ("1200002", "Synthetic City B", (-82.30, 29.60, -82.20, 29.70))
NO_NAL = {(11, "SYN-11005"), (12, "SYN-12003")}  # polygons without attributes
ORPHAN = (11, "42")  # an attribute row without a polygon; "42" is not "00042"


def parcel_point(co_no: int, i: int) -> tuple[float, float]:
    """County 11: 20 in A, 15 in B, 4 outside, the last on A's west edge.

    Every county 12 parcel lies outside both cities.
    """
    if co_no == 12:
        return -82.0 + 0.01 * i, 30.5
    if i < 20:
        return -82.39 + 0.004 * i, 29.65
    if i < 35:
        return -82.29 + 0.004 * (i - 20), 29.65
    if i < 39:
        return -82.60 + 0.01 * (i - 35), 29.65
    return -82.40, 29.65


def parcel_id(co_no: int, i: int) -> str:
    odd = {0: "00042", 1: "0000000001", 2: "12E3"} if co_no == 11 else {0: "00042"}
    return odd.get(i, f"SYN-{co_no}{i:03d}")


def parcels() -> list[tuple[int, int, str]]:
    """Return (co_no, i, parcel_id): 40 parcels in county 11 and 10 in county 12."""
    return [
        (co, i, parcel_id(co, i)) for co, n in ((11, 40), (12, 10)) for i in range(n)
    ]


def write_part(data: Path, layer_id: str, co_no: int, columns: dict[str, Any]) -> None:
    part = data / layer_id / f"co_no={co_no:02d}" / "part.parquet"
    part.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(columns), part)


def write_polygon_part(
    data: Path, co_no: int, rows: list[tuple[str, float, float]]
) -> None:
    """Write one county's parcel polygons from (parcel_id, lon, lat) rows."""
    shape = shapely.to_wkb(shapely.box(560_000, 640_000, 560_020, 640_030))
    write_part(
        data,
        "parcels-fgio",
        co_no,
        {
            "co_no": pa.array([co_no] * len(rows), pa.int16()),
            "parcel_id": pa.array([r[0] for r in rows], pa.string()),
            "lot_area_m2": pa.array([600.0 + i for i in range(len(rows))]),
            "lon": pa.array([r[1] for r in rows], pa.float64()),
            "lat": pa.array([r[2] for r in rows], pa.float64()),
            "geometry": pa.array([shape] * len(rows), pa.binary()),
        },
    )


def write_polygons(data: Path) -> None:
    """Write the 50 synthetic parcels; lot area is 600 m2 plus the row number."""
    for co_no in (11, 12):
        rows = [(p, *parcel_point(co, i)) for co, i, p in parcels() if co == co_no]
        write_polygon_part(data, co_no, rows)


def nal_columns(co_no: int, ids: list[str]) -> dict[str, Any]:
    """Return NAL layer columns; just value is 1000 * co_no plus the row number."""
    n = range(len(ids))
    text = pa.string()
    return {
        "co_no": pa.array([co_no] * len(ids), pa.int16()),
        "parcel_id": pa.array(ids, text),
        "asmnt_yr": pa.array([2026] * len(ids), pa.int64()),
        "roll": pa.array(["preliminary"] * len(ids), text),
        "dor_uc": pa.array(["001"] * len(ids), text),
        "jv": pa.array([1000 * co_no + i for i in n], pa.int64()),
        "lnd_val": pa.array([500 + i for i in n], pa.int64()),
        "lnd_sqfoot": pa.array([6000 + i for i in n], pa.int64()),
        "tot_lvg_area": pa.array([1200 + i for i in n], pa.int64()),
        "act_yr_blt": pa.array([1990] * len(ids), pa.int64()),
        "eff_yr_blt": pa.array([1995] * len(ids), pa.int64()),
        "no_res_unts": pa.array([1] * len(ids), pa.int64()),
        "no_buldng": pa.array([1] * len(ids), pa.int64()),
        "homestead": pa.array([i % 2 == 0 for i in n], pa.bool_()),
        "tax_auth_cd": pa.array(["0100"] * len(ids), text),
        "state_par_id": pa.array([f"C{co_no}-SYN-{i:04d}" for i in n], text),
        "phy_addr1": pa.array([f"{i} SYNTHETIC ST" for i in n], text),
        "phy_city": pa.array(["SYNTHETIC CITY A"] * len(ids), text),
        "phy_zipcd": pa.array(["09999"] * len(ids), text),
    }


def write_attributes(data: Path) -> None:
    for co_no in (11, 12):
        ids = [p for co, _, p in parcels() if co == co_no and (co, p) not in NO_NAL]
        ids += [ORPHAN[1]] if co_no == ORPHAN[0] else []
        write_part(data, "nal-dor", co_no, nal_columns(co_no, ids))


def write_places(data: Path, places: list[tuple[str, str, tuple[float, ...]]]) -> None:
    folder = data / "places-census"
    folder.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "place_geoid": [p[0] for p in places],
            "name": [p[1] for p in places],
            "geometry": pa.array(
                [shapely.to_wkb(shapely.box(*p[2])) for p in places], pa.binary()
            ),
        }
    )
    pq.write_table(table, folder / "places-census.parquet")


def write_counties(data: Path) -> None:
    folder = data / "counties-census"
    folder.mkdir(parents=True, exist_ok=True)
    box = shapely.to_wkb(shapely.box(-83.0, 29.0, -82.0, 30.0))
    table = pa.table(
        {
            "county_fips": ["12001", "12003"],
            "name": ["Synthetic County A", "Synthetic County B"],
            "geometry": pa.array([box, box], pa.binary()),
        }
    )
    pq.write_table(table, folder / "counties-census.parquet")


# Illustrative only (ruling R3): at the fl-2026q3 defaults no synthetic parcel is
# feasible, so tests that need non-zero ranges lower the hard cost. At 100 USD per sqft
# the fees benchmark makes about 31 synthetic county 11 parcels feasible, none today.
# V13: unit options take the BPS value per unit, so the cut is the two hard-cost scales
# at 0.5 (s moved with its uniform bounds, which must hold the value).
ILLUSTRATIVE_CHANGES: dict[str, Any] = {
    "hard_cost_per_sqft": 100,
    "hard_cost_scale_1_to_4_units": 0.5,
    "hard_cost_scale_5_plus_units": {
        "value": 0.5,
        "distribution": {"kind": "uniform", "low": 0.5, "high": 0.7},
    },
}

# Synthetic demand ceilings (units per year) of the sample's two counties: Alachua's
# Session 03 synthetic row and an invented one for county 12 (FIPS 12003).
SAMPLE_CEILINGS: dict[str, float] = {"12001": 1389.2, "12003": 250.0}


def write_sales(data: Path) -> None:
    """Synthetic DOR SDF rows (V14b golden, the V14a test_valuation_path rows):
    qualified sales of 12 county 11 parcels in 1991, a year after the synthetic
    act_yr_blt 1990, so they are recent builds. Illustrative, never real."""
    ids = [p for co, _, p in parcels() if co == 11][:12]
    n = len(ids)
    write_part(
        data,
        "sdf-dor",
        11,
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "parcel_id": pa.array(ids, pa.string()),
            "asmnt_yr": pa.array([2026] * n, pa.int64()),
            "dor_uc": pa.array(["001"] * n, pa.string()),
            "vi_cd": pa.array(["I"] * n, pa.string()),
            "sale_id_cd": pa.array([f"{i:04d}" for i in range(n)], pa.string()),
            "qual_cd": pa.array(["01"] * n, pa.string()),
            "sale_yr": pa.array([1991] * n, pa.int64()),
            "sale_mo": pa.array([6] * n, pa.int64()),
            "sale_prc": pa.array([300_000 + 1_000 * i for i in range(n)], pa.int64()),
            "multi_par_sal": pa.array([None] * n, pa.string()),
            "roll": pa.array(["final"] * n, pa.string()),
        },
    )


def build_sample(data: Path, sales: bool = False) -> Path:
    """Write every synthetic layer into data, build the DuckDB store and return data;
    sales (V14b) adds the synthetic SDF rows (write_sales), so the townhouse takes
    the for-sale path."""
    from b2p.store import build_store
    from synth_parcels import write_new_layers, write_statewide  # import this module

    write_polygons(data)
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    write_statewide(
        data,
        "bebr-projections",
        {
            "county_fips": list(SAMPLE_CEILINGS),
            "ceiling_units_per_year": list(SAMPLE_CEILINGS.values()),
        },
    )
    if sales:
        write_sales(data)
    build_store(data)
    return data


def write_illustrative_assumptions(
    path: Path, changes: dict[str, Any] | None = None
) -> Path:
    """Write a copy of fl-2026q3.yaml with ILLUSTRATIVE_CHANGES (or changes) applied;
    a change that is a mapping replaces those fields of the entry (V13)."""
    source = Path(__file__).resolve().parents[2] / "assumptions" / "fl-2026q3.yaml"
    content = yaml.safe_load(source.read_text(encoding="utf-8"))
    wanted = ILLUSTRATIVE_CHANGES if changes is None else changes
    for item in content["assumptions"]:
        if item["key"] in wanted:
            change = wanted[item["key"]]
            if isinstance(change, dict):
                item.update(change)
            else:
                item["value"] = change
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(
            "usage: python engine/tests/synth_store.py <new data folder> "
            "[<illustrative assumptions file>]"
        )
    print(build_sample(Path(sys.argv[1])))
    if len(sys.argv) == 3:
        print(write_illustrative_assumptions(Path(sys.argv[2])))
