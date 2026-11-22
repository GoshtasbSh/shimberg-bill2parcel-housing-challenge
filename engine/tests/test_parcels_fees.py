# These tests check the guards of the impact fee total on a store: an unresearched city
# or unincorporated area, a per sq ft rate, a multifamily row and a row whose area is
# not stated each keep the total honest. Session 03 made them for the parcels view;
# Session V13 moved them to the resolver (b2p.fees, D-1.20) read from the store's
# impact_fees view, the sf housing type standing in for an option (tests only). Every
# layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p.fees import fee_context, read_fee_rows, resolve
from b2p.pipeline import read_parcels
from b2p.store import build_store, connect
from synth_store import CITY_A, CITY_B, write_part, write_places, write_polygons

CITY_A_PARCEL = "SYN-11004"
CITY_B_PARCEL = "SYN-11020"
UNINCORPORATED_PARCEL = "SYN-11036"
SQFT = 1500.0  # synthetic unit size
SCHOOL = ("countywide", None, "school", "sf", "found", 1000.0, "per_unit")
CITY_A_PARKS = ("city", CITY_A[0], "parks", "sf", "found", 200.0, "per_unit")
UNINC_PARKS = ("unincorporated", None, "parks", "sf", "found", 500.0, "per_unit")


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    return folder


def build(data: Path, rows: list[tuple[Any, ...]]) -> None:
    """The store sample with city A and B and only the given county 11 fee rows.

    Each row is applies_in, place code, category, housing type, status, amount, basis.
    """
    write_polygons(data)
    write_places(data, [CITY_A, CITY_B])
    n = len(rows)
    write_part(
        data,
        "impact-fees",
        11,
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "county_fips": ["12001"] * n,
            "jurisdiction": [f"Synthetic {r[2]} body" for r in rows],
            "place_geoid": pa.array([r[1] for r in rows], pa.string()),
            "applies_in": [r[0] for r in rows],
            "category": [r[2] for r in rows],
            "housing_type": [r[3] for r in rows],
            "status": [r[4] for r in rows],
            "amount": pa.array([r[5] for r in rows], pa.float64()),
            "basis": pa.array([r[6] for r in rows], pa.string()),
        },
    )
    build_store(data)


def fee(data: Path, pid: str) -> tuple[Any, ...]:
    """(known_sum per unit if complete else None, missing parts or None) of pid."""
    con = connect(data)
    try:
        fee_rows = read_fee_rows(con, ["12001"])
    finally:
        con.close()
    parcels = read_parcels(data, [11])
    at = np.flatnonzero(np.asarray(parcels.column("parcel_id").to_pylist()) == pid)
    assert at.size == 1
    ctx = fee_context(parcels, fee_rows, fee_types={"duplex": "sf"})
    got = resolve(ctx, "duplex", SQFT)
    i = int(at[0])
    text = got.missing_texts[got.missing[i]]
    return (float(got.per_unit[i]) if got.complete[i] else None, text or None)


def test_a_parcel_in_a_city_with_no_fee_rows_gets_null_and_says_not_researched(
    data: Path,
) -> None:
    build(data, [SCHOOL, CITY_A_PARKS, UNINC_PARKS])
    assert fee(data, CITY_B_PARCEL) == (None, "city impact fees not researched")


def test_a_parcel_in_a_city_with_fee_rows_still_gets_its_total(data: Path) -> None:
    build(data, [SCHOOL, CITY_A_PARKS, UNINC_PARKS])
    assert fee(data, CITY_A_PARCEL) == (1200.0, None)


def test_an_unincorporated_parcel_with_no_unincorporated_rows_gets_null(
    data: Path,
) -> None:
    build(data, [SCHOOL, CITY_A_PARKS])
    expected = (None, "unincorporated impact fees not researched")
    assert fee(data, UNINCORPORATED_PARCEL) == expected


def test_a_found_per_sqft_rate_is_charged_on_the_unit_size(data: Path) -> None:
    mobility = ("unincorporated", None, "mobility", "sf", "found", 3.42, "per_sqft")
    build(data, [SCHOOL, UNINC_PARKS, mobility])
    assert fee(data, UNINCORPORATED_PARCEL) == (1500.0 + 3.42 * SQFT, None)


def test_a_multifamily_row_does_not_change_the_single_family_total(
    data: Path,
) -> None:
    flats = ("countywide", None, "school", "mf_low", "found", 700.0, "per_unit")
    build(data, [SCHOOL, UNINC_PARKS, flats])
    assert fee(data, UNINCORPORATED_PARCEL) == (1500.0, None)


def test_a_row_whose_area_is_not_stated_makes_the_total_null(data: Path) -> None:
    unsure = ("not_stated", None, "fire", "sf", "found", 300.0, "per_unit")
    build(data, [SCHOOL, UNINC_PARKS, unsure])
    total, why = fee(data, UNINCORPORATED_PARCEL)
    assert total is None and why == "Synthetic fire body fire: area not stated"


def test_a_per_unit_city_sewer_charge_is_not_summed_as_an_impact_fee(
    data: Path,
) -> None:
    sewer = ("city", CITY_A[0], "sewer", "sf", "found", 2100.0, "per_unit")
    build(data, [SCHOOL, CITY_A_PARKS, sewer])
    assert fee(data, CITY_A_PARCEL) == (1200.0, None)


def test_a_city_with_only_water_and_sewer_rows_counts_as_not_researched(
    data: Path,
) -> None:
    water = ("city", CITY_B[0], "water", "sf", "found", 1300.0, "per_erc")
    sewer = ("city", CITY_B[0], "sewer", "sf", "found", 2100.0, "per_unit")
    build(data, [SCHOOL, water, sewer])
    assert fee(data, CITY_B_PARCEL) == (None, "city impact fees not researched")
