# These tests check the BPS hard cost per unit (D-1.11): county x class value per unit
# of year t-1, the empty-cell fallback ladder (pooled county, regional planning
# council, state), the 5+ only scale and the per-class fallback shares. Session V13
# made them. Every number here is synthetic (three made-up counties), never real.
import os
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from b2p.hardcost import (
    LEVELS,
    build_hard_cost,
    fallback_shares,
    hard_cost_report,
    per_parcel,
    read_hard_cost,
    run_fallback_shares,
)
from b2p.options import BPS_CLASSES, spec
from b2p.proforma import proforma

REGIONS = {"90001": "r1", "90003": "r1", "90005": "r2", "90007": "r3"}
CLASS = {c: i for i, c in enumerate(BPS_CLASSES)}


def rows(cells: list[tuple[int, str, str, int, int]]) -> dict[str, np.ndarray]:
    """BPS rows (year, county, structure, units, value_usd) as column arrays."""
    year, county, structure, units, value = zip(*cells, strict=True)
    return {
        "year": np.array(year),
        "county_fips": np.array(county, dtype=object),
        "structure": np.array(structure, dtype=object),
        "units": np.array(units, dtype=np.float64),
        "value_usd": np.array(value, dtype=np.float64),
    }


def full_year(year: int, per: dict[str, dict[str, tuple[int, int]]]) -> list:
    out = []
    for county, by in per.items():
        for c in BPS_CLASSES:
            u, v = by.get(c, (0, 0))
            out.append((year, county, c, u, v))
    return out


def own_three() -> dict[str, np.ndarray]:
    """Three counties with own data in every class of 2025 (synthetic values)."""
    per = {
        "90001": {
            c: (10, 10 * (100_000 + 1000 * i)) for i, c in enumerate(BPS_CLASSES)
        },
        "90003": {c: (4, 4 * (300_000 - 5000 * i)) for i, c in enumerate(BPS_CLASSES)},
        "90005": {c: (7, 7 * (200_000 + 7000 * i)) for i, c in enumerate(BPS_CLASSES)},
    }
    return rows(full_year(2025, per) + full_year(2024, per))


def test_own_cells_take_the_t_minus_1_value_per_unit() -> None:
    t = build_hard_cost(**own_three(), regions=REGIONS)
    assert t.year == 2025 and "latest" in t.year_rule
    i = t.counties.index("90003")
    assert t.value[i, CLASS["2-units"]] == pytest.approx(295_000.0)
    rows3 = [t.counties.index(c) for c in ("90001", "90003", "90005")]
    assert (t.level[rows3] == LEVELS.index("own")).all()
    assert set(t.label[rows3].reshape(-1)) == {"bps"}
    # 90007 (in the regions, no rows at all) falls to the state level.
    assert (t.level[t.counties.index("90007")] == LEVELS.index("state")).all()


def test_bps_year_picks_origin_minus_one() -> None:
    t = build_hard_cost(**own_three(), regions=REGIONS, bps_year=2024)
    assert t.year == 2024 and "origin" in t.year_rule


def test_rank_of_hard_cost_equals_rank_of_bps_value_within_each_class() -> None:
    data = own_three()
    t = build_hard_cost(**data, regions=REGIONS)
    counties = np.array(["90001", "90003", "90005"], dtype=object)
    value, level = per_parcel(t, counties)
    for option in ("duplex", "triplex_fourplex", "small_apartments", "townhouse"):
        k = CLASS[spec(option).bps_class]
        pf = run(option, value[:, k])
        hard = pf.cost_hard_soft / pf.units
        bps = [
            data["value_usd"][m] / data["units"][m]
            for county in counties
            for m in np.flatnonzero(
                (data["year"] == 2025)
                & (data["county_fips"] == county)
                & (data["structure"] == spec(option).bps_class)
            )
        ]
        assert (level[:, k] == LEVELS.index("own")).all()
        assert list(np.argsort(hard)) == list(np.argsort(bps))
        assert hard / np.array(bps) == pytest.approx(np.full(3, hard[0] / bps[0]))


def ladder_rows() -> dict[str, np.ndarray]:
    """2025 empty 3-4 cells planted so each county lands on a different level."""
    cells = []
    for y in range(2021, 2026):
        g = 1.0 + 0.1 * (y - 2021)  # synthetic state growth, carried to 2025
        # 90001: own 3-4 in 2023 only (pooled county); 90003: never, shares r1 with
        # 90001 (RPC); 90005: never, alone in r2 (state); 90007: own every year.
        mid = 4 if y == 2023 else 0
        cells += [
            (y, "90001", "3-4 units", mid, mid * 100_000 * g),
            (y, "90003", "3-4 units", 0, 0),
            (y, "90005", "3-4 units", 0, 0),
            (y, "90007", "3-4 units", 10, 10 * 200_000 * g),
        ]
        cells += [(y, c, "1-unit", 0, 0) for c in REGIONS]
    return rows(cells)


def test_planted_empty_cells_resolve_pooled_county_then_rpc_then_state() -> None:
    t = build_hard_cost(**ladder_rows(), regions=REGIONS)
    k = CLASS["3-4 units"]
    lv = {c: LEVELS[t.level[t.counties.index(c), k]] for c in REGIONS}
    assert lv == {
        "90001": "pooled_county",
        "90003": "rpc",
        "90005": "state",
        "90007": "own",
    }
    for c in ("90001", "90003", "90005"):
        assert t.label[t.counties.index(c), k] == "estimate"
    assert t.label[t.counties.index("90007"), k] == "bps"
    # 90001's 2023 value per unit carried to 2025 by the state ratio of 2025 to 2023;
    # 90003 takes the same (its region holds only 90001's units).
    s25 = 200_000 * 1.4
    s23 = (4 * 100_000 * 1.2 + 10 * 200_000 * 1.2) / 14
    want = 100_000 * 1.2 * s25 / s23
    assert t.value[t.counties.index("90001"), k] == pytest.approx(want)
    assert t.value[t.counties.index("90003"), k] == pytest.approx(want)
    assert np.isfinite(t.value[:, k]).all()
    # 1-unit: empty everywhere in every year: NOT FOUND, never a number.
    j = CLASS["1-unit"]
    assert (t.level[:, j] == LEVELS.index("not_found")).all()
    assert np.isnan(t.value[:, j]).all()
    assert set(t.label[:, j]) == {"NOT FOUND"}


def test_pooled_value_carries_earlier_years_by_the_state_ratio() -> None:
    cells = full_year(2025, {"90003": {"2-units": (2, 2 * 300_000)}})
    cells += full_year(2024, {"90001": {"2-units": (5, 5 * 100_000)}})
    cells += full_year(2024, {"90003": {"2-units": (5, 5 * 200_000)}})
    t = build_hard_cost(**rows(cells), regions=REGIONS)
    k = CLASS["2-units"]
    i = t.counties.index("90001")
    # state 2-units value per unit: 2025 300,000; 2024 (500k + 1,000k) / 10 = 150,000
    # ratio 2.0, so 90001's 2024 cells carry to 200,000 per unit (pooled county).
    assert LEVELS[t.level[i, k]] == "pooled_county"
    assert t.value[i, k] == pytest.approx(200_000.0)


def test_fallback_shares_per_class_over_counties_and_atoms() -> None:
    t = build_hard_cost(**ladder_rows(), regions=REGIONS)
    shares = fallback_shares(
        t,
        atom_county=np.array(["90001", "90001", "90005"], dtype=object),
        atom_class=np.array([CLASS["3-4 units"]] * 3),
    )
    s = shares["3-4 units"]
    for level in ("own", "pooled_county", "rpc", "state"):
        assert s["counties"][level] == pytest.approx(1 / 4)
    assert s["atoms"]["pooled_county"] == pytest.approx(2 / 3)
    assert s["atoms"]["state"] == pytest.approx(1 / 3)


def run(option: str, hard_unit: np.ndarray, **param_over: float) -> object:
    from test_proforma import DESIGN_PARCEL, default_params, fields

    n = hard_unit.size
    parcels = pa.table(
        {
            k: pa.array([v] * n)
            for k, v in DESIGN_PARCEL.items()
            if k not in ("homestead",)
        }
        | {f"rent_{b}br": pa.array([1000.0] * n) for b in (0, 3, 4)}
    )
    params = default_params() | param_over
    units = np.full(n, 4)
    return proforma(
        option, units, fields(n), parcels, params, "bill", hard_unit=hard_unit
    )


def test_scale_s_moves_the_5plus_class_only() -> None:
    hu = np.array([150_000.0])
    for option in ("duplex", "triplex_fourplex", "townhouse", "small_apartments"):
        base = run(option, hu).cost_hard_soft[0]
        scaled = run(option, hu, hard_cost_scale_5_plus_units=1.3).cost_hard_soft[0]
        if spec(option).bps_class == "5+ units":
            assert scaled == pytest.approx(1.3 * base)
        else:
            assert scaled == base
    two = run("duplex", hu, hard_cost_scale_1_to_4_units=1.2).cost_hard_soft[0]
    assert two == pytest.approx(1.2 * run("duplex", hu).cost_hard_soft[0])
    assert run("small_apartments", hu, hard_cost_scale_1_to_4_units=1.2).cost_hard_soft[
        0
    ] == pytest.approx(run("small_apartments", hu).cost_hard_soft[0])


def test_unit_option_without_bps_cost_is_refused_and_nan_is_not_computed() -> None:
    from test_proforma import one

    with pytest.raises(ValueError, match="BPS hard cost"):
        one("duplex", 2, __import__("test_proforma").fields(), hard_unit=None)
    pf = run("duplex", np.array([np.nan]))
    assert not pf.computed[0] and pf.cost_hard_soft[0] == 0.0


DATA = Path(os.environ.get("B2P_DATA_DIR", "/nonexistent"))
BPS = DATA / "construction-cost-bps" / "construction-cost-bps.parquet"


@pytest.mark.skipif(not BPS.is_file(), reason="real BPS layer not present")
def test_real_alachua_hard_cost_per_unit_equals_bps_2025() -> None:
    from b2p.states import active
    from b2p.store import open_duckdb

    con = open_duckdb(":memory:")
    try:
        con.sql(f"CREATE VIEW construction_cost AS SELECT * FROM '{BPS}'")  # noqa: S608
        t = read_hard_cost(con, active().county_region)
        want = {
            r[0]: r[1]
            for r in con.sql(
                "SELECT structure, value_per_unit FROM construction_cost "
                "WHERE county_fips = '12001' AND year = 2025"
            ).fetchall()
        }
    finally:
        con.close()
    assert t.year == 2025
    i = t.counties.index("12001")
    for c, k in CLASS.items():
        assert LEVELS[t.level[i, k]] == "own"
        assert t.value[i, k] == want[c]
    assert want == pytest.approx(
        {
            "1-unit": 368156.32,
            "2-units": 106353.0,
            "3-4 units": 174751.5,
            "5+ units": 129855.84,
        },
        abs=0.01,
    )


def test_run_report_gives_fallback_shares_per_class_over_counties_and_atoms() -> None:
    t = build_hard_cost(**ladder_rows(), regions=REGIONS)
    cells = t.cells()
    strata = [
        ("90001", "triplex_fourplex"),
        ("90005", "triplex_fourplex"),
        ("90001", "adu"),
    ]
    atoms = np.array([0, 0, 0, 1, 2, 2])
    shares = run_fallback_shares(cells, strata, atoms)
    s = shares["3-4 units"]
    assert s["atoms"]["pooled_county"] == pytest.approx(3 / 4)
    assert s["atoms"]["state"] == pytest.approx(1 / 4)
    assert s["counties"]["own"] == pytest.approx(1 / 4)
    assert shares["1-unit"]["counties"]["not_found"] == 1.0
    assert sum(shares["2-units"]["atoms"].values()) == 0.0  # no 2-units atom


def test_run_json_reports_the_hard_cost_block() -> None:
    t = build_hard_cost(**ladder_rows(), regions=REGIONS)
    block = hard_cost_report(t, ["90001", "90003"])
    assert block["year"] == 2025 and "latest" in block["year_rule"]
    assert {c["county_fips"] for c in block["cells"]} == {"90001", "90003"}
    k = block["fallback_share_counties"]["3-4 units"]
    assert k["pooled_county"] == 0.5 and k["rpc"] == 0.5
    assert hard_cost_report(None, ["90001"])["year"] is None
