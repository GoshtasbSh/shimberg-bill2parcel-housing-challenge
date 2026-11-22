# These tests check the Municipality rollup engine of b2p.places (A2-10, STATUS
# "A2-10 rollup owner"): per place and draw, the five-year permitted units and ADUs of
# each county, scenario and side, the county's demand-ceiling share applied per draw,
# and the exactness gate (places + unincorporated + new plats = county per draw).
# Session V23 made them; every number is planted, never real.
import dataclasses
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p import hazard, hazard_run, methods, places
from b2p.atoms import AtomSet, RowKey
from b2p.hazard import CLASSES
from b2p.histograms import GeoCell
from test_hazard import NO_CAP, _draws, _parcels

FIPS = ["12001", "12003"]
PLACES = ["", "1225175", "1250750"]  # unincorporated and two planted place codes
CEILING = methods.resolve(methods.default_methods())


def _rows() -> list[RowKey]:
    """Sorted row keys: 2 sides x 2 counties x 3 places x 2 House districts."""
    keys = [
        RowKey(scenario, side, fips, GeoCell(h, "9", p), "", ("", None))
        for scenario, side in (("bill-a", "bill"), ("today", "today"))
        for fips in FIPS
        for p in PLACES
        for h in ("1", "2")
    ]
    return sorted(keys, key=lambda r: (r.scenario, r.side, r.county_fips, r.cell))


def _found(seed: int = 3) -> AtomSet:
    keys = _rows()
    a = _parcels(seed, 900, 3, len(keys), 2)
    county = np.array([FIPS.index(keys[int(r)].county_fips) for r in a.row])
    return AtomSet(
        atoms=dataclasses.replace(a, county=county), rows=keys, lots={}, missing={}
    )


def _sim(found: AtomSet, u: Any, annual: dict[str, float], run: Any,
         plat: Any = None) -> Any:  # fmt: skip
    return hazard_run.simulate(found, u, annual, run, new_plat=plat, cells=True)


def test_place_rows_are_one_per_county_scenario_side_and_place() -> None:
    found = _found()
    rows, of_cell = places.place_rows(found)
    want = sorted(
        {(r.county_fips, r.scenario, r.side, r.cell.place) for r in found.rows}
    )
    assert [tuple(r) for r in rows] == want
    assert len(rows) == 2 * 2 * 3
    assert [rows[i].place for i in of_cell] == [r.cell.place for r in found.rows]


def test_places_sum_to_the_county_per_draw_without_a_ceiling() -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    got = places.rollup(found, {}, NO_CAP, sim)
    assert places.check(got, sim) <= places.GATE_REL
    county = got.by_group()
    assert (
        np.abs(county - sim.permits[:, :, 0]).max() <= 1e-9 * np.abs(sim.permits).max()
    )


def test_the_county_ceiling_share_reaches_every_place_per_draw() -> None:
    found, u = _found(), _draws(7, 64, 2)
    annual = {"12001": 3.0, "12003": 1e9}
    sim = _sim(found, u, annual, CEILING)
    got = places.rollup(found, annual, CEILING, sim)
    assert places.check(got, sim) <= places.GATE_REL
    capped = [i for i, g in enumerate(sim.groups) if g.county_fips == "12001"]
    assert sim.cap_binds[capped].any()
    total = got.by_group()
    assert (total[capped] <= 15.0 * (1 + 1e-12)).all()
    # the uncapped county keeps its places' own units
    free = [i for i, g in enumerate(sim.groups) if g.county_fips == "12003"]
    raw = places.rollup(found, {}, NO_CAP, _sim(found, u, {}, NO_CAP))
    assert np.array_equal(got.units[np.isin(got.group, free)],
                          raw.units[np.isin(raw.group, free)])  # fmt: skip


def test_new_plats_are_a_county_line_never_spread_over_places() -> None:
    found, u = _found(), _draws(9, 64, 2)
    plat = {f: [1.0] * len(CLASSES) for f in FIPS}
    annual = {"12001": 50.0, "12003": 50.0}
    sim = _sim(found, u, annual, CEILING, plat)
    got = places.rollup(found, annual, CEILING, sim)
    assert np.array_equal(got.new_plat, sim.new_plat.sum(axis=1))
    assert places.check(got, sim) <= places.GATE_REL


def test_place_adus_sum_to_the_county_adus() -> None:
    found, u = _found(), _draws(11, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    got = places.rollup(found, {}, NO_CAP, sim)
    adu = np.zeros_like(sim.adu)
    np.add.at(adu, got.group, got.adu)
    assert np.abs(adu - sim.adu).max() <= 1e-9 * max(np.abs(sim.adu).max(), 1.0)


def test_the_gate_refuses_places_that_miss_the_county() -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    got = places.rollup(found, {}, NO_CAP, sim)
    bad = dataclasses.replace(got, units=got.units * (1 + 1e-6))
    with pytest.raises(ValueError, match="exactness gate"):
        places.check(bad, sim)


def test_the_gate_refuses_a_rollup_of_other_groups() -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    got = places.rollup(found, {}, NO_CAP, sim)
    with pytest.raises(ValueError, match="groups"):
        places.check(dataclasses.replace(got, groups=got.groups[:-1]), sim)


def test_the_rollup_is_byte_identical_on_a_rerun() -> None:
    found, u = _found(), _draws(13, 64, 2)
    sim = _sim(found, u, {"12001": 4.0, "12003": 4.0}, CEILING)
    a = places.rollup(found, {"12001": 4.0, "12003": 4.0}, CEILING, sim)
    b = places.rollup(found, {"12001": 4.0, "12003": 4.0}, CEILING, sim)
    assert a.units.tobytes() == b.units.tobytes()
    assert places.table_bytes(a) == places.table_bytes(b)


def test_the_place_table_holds_codes_and_draws_and_no_parcel_identifier() -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    t = places.place_table(places.rollup(found, {}, NO_CAP, sim))
    assert t.column_names == list(places.TABLE_COLUMNS)
    assert t.schema.field("units").type == pa.list_(pa.float64(), 64)
    assert t.num_rows == 12
    assert set(t.column("place").to_pylist()) == set(PLACES)
    for banned in ("parcel_id", "address", "owner", "lon", "lat", "geometry"):
        assert banned not in t.column_names


def test_a_county_without_places_rolls_up_to_one_unincorporated_row() -> None:
    keys = sorted(
        [RowKey("today", "today", "12001", GeoCell(h, "9", ""), "", ("", None))
         for h in ("1", "2")],
        key=lambda r: r.cell,
    )  # fmt: skip
    a = _parcels(2, 200, 3, len(keys), 1)
    found = AtomSet(
        atoms=dataclasses.replace(a, county=np.zeros(a.size, dtype=np.int64)),
        rows=keys, lots={}, missing={},
    )  # fmt: skip
    u = _draws(3, 64, 1)
    sim = _sim(found, u, {}, NO_CAP)
    got = places.rollup(found, {}, NO_CAP, sim)
    assert [r.place for r in got.rows] == [places.UNINCORPORATED]
    assert places.check(got, sim) <= places.GATE_REL


def test_the_rollup_runs_no_evaluate_pass_of_its_own(monkeypatch) -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = _sim(found, u, {}, NO_CAP)
    monkeypatch.setattr(hazard, "evaluate", None)  # any call would fail
    places.check(places.rollup(found, {}, NO_CAP, sim), sim)


def test_a_simulation_without_cells_is_refused() -> None:
    found, u = _found(), _draws(5, 64, 2)
    sim = hazard_run.simulate(found, u, {}, NO_CAP)
    with pytest.raises(ValueError, match="cells=True"):
        places.rollup(found, {}, NO_CAP, sim)


def test_group_outputs_are_byte_identical_with_cells() -> None:
    found, u = _found(), _draws(5, 64, 2)
    annual = {"12001": 3.0, "12003": 9.0}
    a = hazard_run.simulate(found, u, annual, CEILING)
    b = _sim(found, u, annual, CEILING)
    assert a.permits.tobytes() == b.permits.tobytes()
    assert a.adu.tobytes() == b.adu.tobytes()
    assert a.cap_binds.tobytes() == b.cap_binds.tobytes()
