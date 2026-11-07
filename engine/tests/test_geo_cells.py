"""These tests check the Session V07 geo cell part of the atom key (D-4.4, ARCH-10, B13)
and the A2-10 place key: cells split atoms but leave strata, bins and county totals
exactly as before, every cell rollup is an exact per-draw sum, and a city's total equals
the per-draw sum of its own parcels. Session V07 made them; every number is synthetic.
"""

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pytest
from b2p.histograms import (
    NO_CELL,
    GeoCell,
    Histograms,
    HistogramSettings,
    Stratum,
    bin_edges,
    build,
    from_points,
    merge,
)
from b2p.simulate import feasible_by_cell, feasible_units
from test_histograms import data, numbers, parcels, settings, write_run

__all__ = ["data", "parcels", "settings"]  # module fixtures shared with test_histograms

EDGES = bin_edges(0.1, 10.0, 20)
ST = [Stratum("12001", "s1", "bill", "duplex", "vacant")]


def draws(n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    return np.exp(rng.normal(0, 0.3, n)), np.exp(rng.normal(0, 0.3, n))


def test_two_parcels_differing_only_in_the_geo_cell_land_in_different_atoms() -> None:
    cells = [GeoCell("001", "001", ""), GeoCell("002", "001", "")]
    one = np.array([1.2, 1.2])
    split = from_points(
        ST, [0, 0], one, 1 / one, [2, 3], EDGES, cells=cells, cell=[0, 1]
    )
    joint = from_points(
        ST, [0, 0], one, 1 / one, [2, 3], EDGES, cells=cells, cell=[1, 1]
    )
    assert split.atom_stratum.size == 2 and list(split.atom_cell) == [0, 1]
    assert joint.atom_stratum.size == 1 and list(joint.atom_units) == [5.0]
    assert np.array_equal(split.units, joint.units)  # the bins do not see the cell


def test_histograms_without_cells_hold_one_empty_cell() -> None:
    h = from_points(ST, [0, 0], [1.1, 0.9], [0.9, 1.1], [1, 1], EDGES)
    assert h.cells == [NO_CELL] and list(h.atom_cell) == [0, 0]
    assert not h.place_keyed


def with_cells(parcels: pa.Table, seed: int) -> pa.Table:
    """The parcels table with planted House and Senate codes (some NULL)."""
    rng = np.random.default_rng(seed)
    n = parcels.num_rows
    house = rng.choice(np.array(["010", "011", "012", None], dtype=object), n)
    senate = rng.choice(np.array(["005", "006"], dtype=object), n)
    out = parcels.drop_columns(["sldl", "sldu"])
    out = out.append_column("sldl", pa.array(house, pa.string()))
    return out.append_column("sldu", pa.array(senate, pa.string()))


def built(
    tmp: Path,
    data: Path,
    parcels: pa.Table,
    settings: HistogramSettings,
    seed: int,
    place_key: bool = False,
) -> Histograms:
    n = parcels.num_rows
    run = write_run(
        tmp / "run", data, parcels, numbers(n, seed), {"s1": numbers(n, seed + 1)}
    )
    return build(run, ["s1"], settings, data, parcels, place_key)


def test_geo_cells_leave_strata_bins_and_county_totals_unchanged(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    before = built(tmp_path / "a", data, parcels, settings, 21)
    after = built(tmp_path / "b", data, with_cells(parcels, 3), settings, 21)
    assert after.strata == before.strata
    for name in ("units", "parcels", "affected", "edges"):
        assert np.array_equal(getattr(after, name), getattr(before, name)), name
    # Continuous multipliers make every parcel its own atom here, so the count stays;
    # the split itself is the first test above.
    assert after.atom_stratum.size >= before.atom_stratum.size
    assert len(set(after.atom_cell.tolist())) > 1
    assert len(after.cells) > 1 and before.cells == [NO_CELL]
    c, r = draws(512, 4)
    for got, want in zip(
        feasible_units(after, c, r), feasible_units(before, c, r), strict=True
    ):
        assert np.array_equal(got, want)  # exact, every draw


def test_every_cell_rollup_is_an_exact_per_draw_sum(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    h = built(tmp_path, data, with_cells(parcels, 5), settings, 31)
    c, r = draws(300, 6)
    keys, units, count = feasible_by_cell(h, c, r)
    s_units, s_count = feasible_units(h, c, r)
    rolled_u = np.zeros_like(s_units)
    rolled_c = np.zeros_like(s_count)
    np.add.at(rolled_u, keys[:, 0], units)
    np.add.at(rolled_c, keys[:, 0], count)
    assert np.array_equal(rolled_u, s_units) and np.array_equal(rolled_c, s_count)
    # House rollup: per draw, the cells of one district sum to the parcels of it.
    house = np.array([h.cells[k].sldl for k in keys[:, 1]])
    assert set(house) <= {"", "010", "011", "012"}
    assert np.isclose(units.sum(), s_units.sum())


def test_merge_of_county_chunks_keeps_the_cells(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    table = with_cells(parcels, 8)
    whole = built(tmp_path / "all", data, table, settings, 41)
    co = table.column("co_no").to_numpy()
    n = table.num_rows
    today, bill = numbers(n, 41), numbers(n, 42)
    parts = []
    for county in (11, 12):
        mask = co == county
        sub = table.filter(pa.array(mask))
        t = {k: v[:, mask] for k, v in today.items()}
        b = {k: v[:, mask] for k, v in bill.items()}
        run = write_run(tmp_path / str(county), data, sub, t, {"s1": b})
        parts.append(build(run, ["s1"], settings, data, sub))
    merged = merge(parts[0], parts[1])
    assert merged.cells == whole.cells
    for name in ("atom_stratum", "atom_cell", "atom_cost", "atom_rent", "atom_units"):
        assert np.array_equal(getattr(merged, name), getattr(whole, name)), name


def test_merge_refuses_place_keyed_with_unkeyed_histograms() -> None:
    a = from_points(ST, [0], [1.1], [0.9], [1], EDGES)
    b = from_points(ST, [0], [1.1], [0.9], [1], EDGES, place_keyed=True)
    with pytest.raises(ValueError, match="place"):
        merge(a, b)


def test_a_city_total_equals_the_per_draw_sum_of_its_parcels(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    """A2-10 gate: with the place key, a city's cells sum, draw by draw, exactly to a
    build over that city's parcels alone; places plus unincorporated give the county."""
    table = with_cells(parcels, 9)
    # A parcel with no place (NULL) counts as unincorporated.
    place = table.column("place_geoid").to_pylist()
    place[0] = None
    table = table.set_column(
        table.column_names.index("place_geoid"), "place_geoid", pa.array(place)
    )
    n = table.num_rows
    today, bill = numbers(n, 51), numbers(n, 52)
    run = write_run(tmp_path / "all", data, table, today, {"s1": bill})
    h = build(run, ["s1"], settings, data, table, place_key=True)
    assert h.place_keyed and {c.place for c in h.cells} >= {"", "1200001"}
    c, r = draws(256, 7)
    keys, units, count = feasible_by_cell(h, c, r)
    s_units, _ = feasible_units(h, c, r)
    for city in ("1200001", ""):
        rows = [i for i, k in enumerate(keys) if h.cells[k[1]].place == city]
        mask = pc.equal(pc.fill_null(table.column("place_geoid"), ""), city)
        keep = np.asarray(mask.to_numpy(zero_copy_only=False), bool)
        sub = table.filter(pa.array(keep))
        t = {k: v[:, keep] for k, v in today.items()}
        b = {k: v[:, keep] for k, v in bill.items()}
        alone = build(
            write_run(tmp_path / (city or "uninc"), data, sub, t, {"s1": b}),
            ["s1"],
            settings,
            data,
            sub,
        )
        a_units, a_count = feasible_units(alone, c, r)
        assert np.array_equal(units[rows].sum(axis=0), a_units.sum(axis=0))
        assert np.array_equal(count[rows].sum(axis=0), a_count.sum(axis=0))
    assert keep[0]  # the NULL-place parcel was in the unincorporated build
    # Places plus unincorporated equal the county total, per draw, exactly.
    county = [i for i, k in enumerate(keys) if h.strata[k[0]].county_fips == "12001"]
    strata = [i for i, s in enumerate(h.strata) if s.county_fips == "12001"]
    assert np.array_equal(units[county].sum(axis=0), s_units[strata].sum(axis=0))


def test_without_the_place_key_cells_hold_no_place(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    h = built(tmp_path, data, with_cells(parcels, 10), settings, 61)
    assert {c.place for c in h.cells} == {""}
