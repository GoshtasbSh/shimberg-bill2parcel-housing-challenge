"""This module writes clearly synthetic Session 03 layers next to the store test sample.

Rents, limits, millage, fees, projections, flood zones, stops, zoning and ACSC areas are
shaped like the real layer files but hold made-up values. Session 03 made it. Session
V13 adds construction-cost-bps rows: SAMPLE_BPS_PER_UNIT per unit in every county, class
and year, so a unit option's BPS hard cost equals the old 200 USD per sqft x 1,000 sqft
and the synthetic results stay as they were.
"""

from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from synth_store import nal_columns, parcels, write_part

NO_POINT = (13, "SYN-NOPOINT")  # a polygon row whose point is missing
# Synthetic rents-acs values (fixtures, never real): county 11 and county 12.
COUNTY_A_RENTS = [1000, 1001, 1002, 1003, 1004]
COUNTY_B_RENTS = [800, 801, 802, None, 804]
COUNTY_B_REASON = "B25031_E005 (3 bedrooms) -666666666: estimate could not be computed"
PREMIUM_A = 0.2
PREMIUM_B_REASON = "no premium: B25111_E002 -666666666: estimate could not be computed"


def zip_of(i: int) -> str | None:
    """County 11 ZIP by row: 32601 has a Small Area row, 32699 has none, 10 is blank."""
    if i == 10:
        return ""
    if i == 11:
        return None
    if i == 12:
        return "32699"
    return "32601" if i < 20 else "09999"


def write_statewide(data: Path, layer_id: str, columns: dict[str, Any]) -> None:
    folder = data / layer_id
    folder.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(columns), folder / f"{layer_id}.parquet")


def box_wkb(*bounds: float) -> bytes:
    return bytes(shapely.to_wkb(shapely.box(*bounds)))


def write_nal_with_zips(data: Path) -> None:
    """Rewrite county 11 NAL rows with varied ZIPs; county 12 keeps 09999."""
    ids = [p for co, _, p in parcels() if co == 11 and p != "SYN-11005"]
    columns = nal_columns(11, ids)
    rows = {p: i for co, i, p in parcels() if co == 11}
    columns["phy_zipcd"] = pa.array([zip_of(rows[p]) for p in ids], pa.string())
    columns["tax_auth_cd"] = pa.array(
        ["0100" if rows[p] < 20 else "0999" for p in ids], pa.string()
    )
    write_part(data, "nal-dor", 11, columns)


def write_rents(data: Path) -> None:
    """Write rents-acs rows: county 11 (12001) complete, county 12 (12003) with a
    suppressed 3-bedroom cell and a suppressed built-2020-or-later median."""
    rows = [
        (11, "12001", COUNTY_A_RENTS, None, PREMIUM_A, None),
        (12, "12003", COUNTY_B_RENTS, COUNTY_B_REASON, None, PREMIUM_B_REASON),
    ]
    for co_no, fips, rents, reason, premium, why in rows:
        columns: dict[str, Any] = {
            "co_no": pa.array([co_no], pa.int16()),
            "county_fips": [fips],
            "geo_id": [f"0500000US{fips}"],
            "vintage": ["2020-2024"],
        }
        for n in range(5):
            columns[f"rent_{n}br"] = pa.array([rents[n]], pa.int32())
        columns["rent_source"] = ["acs_b25031"]
        columns["rent_reason"] = pa.array([reason], pa.string())
        columns["premium_new_build"] = pa.array([premium], pa.float64())
        columns["premium_reason"] = pa.array([why], pa.string())
        write_part(data, "rents-acs", co_no, columns)


def write_limits(data: Path) -> None:
    rows = [(80, False, 50_000, 1_500), (120, False, 75_000, 2_000)]
    rows += [(80, True, 49_000, 1_400)]  # HERA Special, lower: only the filter skips it
    columns: dict[str, Any] = {
        "county": ["Synthetic County A"] * 3,
        "county_fips": ["12001"] * 3,
        "category_pct": pa.array([r[0] for r in rows], pa.int16()),
        "hera_special": [r[1] for r in rows],
    }
    for p in range(1, 9):
        columns[f"income_p{p}"] = pa.array([r[2] + p for r in rows], pa.int32())
    for b in range(6):
        columns[f"rent_{b}br"] = pa.array([r[3] + b for r in rows], pa.int32())
    write_statewide(data, "income-limits-fhfc", columns)


def write_millage(data: Path) -> None:
    rows = [("county", 11, None, 20.0), ("county", 12, None, 18.0)]
    rows += [("tacd", 11, "0100", 22.5)]
    write_statewide(
        data,
        "millage-dor",
        {
            "kind": [r[0] for r in rows],
            "co_no": pa.array([r[1] for r in rows], pa.int16()),
            "tax_year": pa.array([2025] * 3, pa.int16()),
            "tax_auth_cd": pa.array([r[2] for r in rows], pa.string()),
            "total_millage": [r[3] for r in rows],
        },
    )


def write_fees(data: Path) -> None:
    """County 11: countywide school 1,000 and unincorporated parks 500 per unit.

    City A levies none (0, quoted); city B's mobility fee is not found (NULL).
    """
    rows = [
        ("countywide", None, "school", "found", 1000.0, "per_unit"),
        ("unincorporated", None, "parks", "found", 500.0, "per_unit"),
        ("city", "1200001", "all_city_impact_fees", "none_levied", 0.0, "per_unit"),
        ("city", "1200002", "mobility", "not_found", None, None),
    ]
    write_part(
        data,
        "impact-fees",
        11,
        {
            "co_no": pa.array([11] * 4, pa.int16()),
            "county_fips": ["12001"] * 4,
            "jurisdiction": [f"Synthetic {r[2]} body" for r in rows],
            "place_geoid": pa.array([r[1] for r in rows], pa.string()),
            "applies_in": [r[0] for r in rows],
            "category": [r[2] for r in rows],
            "housing_type": ["sf"] * 4,
            "status": [r[3] for r in rows],
            "amount": pa.array([r[4] for r in rows], pa.float64()),
            "basis": pa.array([r[5] for r in rows], pa.string()),
        },
    )


def write_bebr(data: Path) -> None:
    write_statewide(
        data,
        "bebr-projections",
        {"county_fips": ["12001"], "ceiling_units_per_year": [1389.2]},
    )


def write_flood(data: Path) -> None:
    """X over city A; AE (SFHA) over its west strip, so west parcels sit in both.

    Inside the AE strip, A covers row 1 and VE covers row 2. Both come after AE in the
    file, so only the stated zone order (V, VE, A, AE, ...) can pick them over AE.
    In city B, D and then X (neither SFHA) cover row 21 only, so the order picks X.
    """
    rows = [
        ("X", "F", (-82.40, 29.60, -82.30, 29.70)),
        ("AE", "T", (-82.40, 29.60, -82.375, 29.70)),
        ("VE", "T", (-82.384, 29.60, -82.380, 29.70)),
        ("A", "T", (-82.388, 29.60, -82.384, 29.70)),
        ("D", "F", (-82.288, 29.60, -82.284, 29.70)),
        ("X", "F", (-82.288, 29.60, -82.284, 29.70)),
    ]
    write_part(
        data,
        "flood-nfhl",
        11,
        {
            "fld_zone": [r[0] for r in rows],
            "sfha_tf": [r[1] for r in rows],
            "geometry": pa.array([box_wkb(*r[2]) for r in rows], pa.binary()),
        },
    )


def write_stops(data: Path) -> None:
    """One stop about 1.1 km north of the first county 11 parcel (0.01 degree north)."""
    write_part(
        data,
        "transit-gtfs",
        11,
        {"stop_id": ["S1"], "lat": [29.66], "lon": [-82.39]},
    )


# objectid, real Alachua zone code and its class in classes.yaml, bounds. 0109COMM is
# classed from the Waldo plan file, not an adopting code; 0100P (other) covers row 22.
ZONING = [
    (1, "0100R-1A", "single_family", (-82.40, 29.60, -82.30, 29.70)),
    (2, "0109COMM", "commercial", (-82.39, 29.60, -82.38, 29.70)),
    (3, None, None, (-82.30, 29.60, -82.20, 29.70)),
    (5, "0100BW", "industrial", (-82.45, 29.60, -82.40, 29.70)),
    (6, "0100P", "other", (-82.2835, 29.60, -82.2805, 29.70)),
]


def write_zoning(data: Path) -> None:
    write_part(
        data,
        "zoning-verified",
        11,
        {
            "objectid": pa.array([z[0] for z in ZONING], pa.int64()),
            "zone_code": pa.array([z[1] for z in ZONING], pa.string()),
            "zclass": pa.array([z[2] for z in ZONING], pa.string()),
            "geometry": pa.array([box_wkb(*z[3]) for z in ZONING], pa.binary()),
        },
    )


def write_flu(data: Path) -> None:
    """County 11 is all low density (RL); county 12's polygon misses every parcel."""
    for co_no, bounds in ((11, (-83.0, 29.0, -82.0, 30.0)), (12, (-81.0, 25, -80, 26))):
        write_part(
            data,
            "zoning-proxy",
            co_no,
            {
                "objectid": pa.array([10], pa.int64()),
                "flu_l2": ["RL"],
                "geometry": pa.array([box_wkb(*bounds)], pa.binary()),
            },
        )


def write_acsc(data: Path) -> None:
    """Two areas share the first county 12 parcel's point; A comes first by name."""
    bounds = (-82.005, 30.45, -81.995, 30.55)
    write_statewide(
        data,
        "acsc-boundaries",
        {
            "name": ["SYN AREA B", "SYN AREA A"],
            "geometry": pa.array([box_wkb(*bounds), box_wkb(*bounds)], pa.binary()),
        },
    )


# Synthetic BPS value per unit (never real): 200 USD per sqft x unit_sqft_multi 1,000.
SAMPLE_BPS_PER_UNIT = 200_000
SAMPLE_BPS_COUNTIES = ("12001", "12003", "12005")
SAMPLE_BPS_YEARS = range(2021, 2026)


def write_bps(data: Path) -> None:
    """Write synthetic construction-cost-bps rows (every county, class and year)."""
    rows = [
        (y, c, s)
        for y in SAMPLE_BPS_YEARS
        for c in SAMPLE_BPS_COUNTIES
        for s in ("1-unit", "2-units", "3-4 units", "5+ units")
    ]
    write_statewide(
        data,
        "construction-cost-bps",
        {
            "year": pa.array([r[0] for r in rows], pa.int16()),
            "county_fips": [r[1] for r in rows],
            "structure": [r[2] for r in rows],
            "bldgs": [10] * len(rows),
            "units": [10] * len(rows),
            "value_usd": [10 * SAMPLE_BPS_PER_UNIT] * len(rows),
            "value_per_unit": [float(SAMPLE_BPS_PER_UNIT)] * len(rows),
        },
    )


def write_new_layers(data: Path) -> None:
    """Write every synthetic Session 03 layer and the varied county 11 NAL rows."""
    write_nal_with_zips(data)
    write_bps(data)
    for writer in (write_rents, write_limits, write_millage, write_fees, write_bebr):
        writer(data)
    for writer in (write_flood, write_stops, write_zoning, write_flu, write_acsc):
        writer(data)
