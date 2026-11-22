"""Tests of the static grid export (ARCH-19, FA6, FA7; TALLY-R2 A05, A13). Session V27
WP1a wrote them before the code: 1 km cells in the pack's grid CRS, the small-cell rule
with k as a required input, complementary suppression, the county-total-only case, no
parcel geometry, the synthetic stamp copied only from the source, the size budget and
the methods map / variants ledger. Every k and every number here is a fixture value.
"""

import itertools
import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
from b2p import grid_export as ge
from b2p import methods as registry
from b2p import states
from b2p.runhash import methods_ref

FIXTURE_K = 5  # fixture value only; the real k is set by the team lead with counsel


def _cells(rows: list[tuple[int, int, int, float]]) -> ge.CountyCells:
    """Cells of one fixture county from (ix, iy, residential parcels, units) rows."""
    ix, iy, n, units = zip(*rows, strict=True)
    return ge.CountyCells(
        county_fips="12001",
        ix=np.array(ix, dtype=np.int64),
        iy=np.array(iy, dtype=np.int64),
        residential=np.array(n, dtype=np.int64),
        values={"units": np.array(units, dtype=np.float64)},
    )


def _ids(published: ge.PublishedCounty) -> set[str]:
    return set(published.cells)


# 1. cell index in the pack's grid CRS -------------------------------------------------


def test_cell_index_floors_metres_to_1km() -> None:
    x = np.array([0.0, 999.999, 1000.0, -0.001, -1000.0, 25_400.5])
    y = np.array([0.0, 1.0, 1999.0, -1.0, -1000.001, 3_000_000.0])
    ix, iy = ge.cell_index(x, y)
    assert ix.tolist() == [0, 0, 1, -1, -1, 25]
    assert iy.tolist() == [0, 0, 1, -1, -2, 3000]
    assert ge.cell_id(25, 3000) == "25_3000"


def test_grid_crs_read_from_pack_and_is_5070_for_florida() -> None:
    pack = states.load("fl")
    assert pack.grid_crs == "EPSG:5070"
    assert ge.grid_crs(pack) == "EPSG:5070"


def test_pack_without_grid_crs_refuses() -> None:
    pack = states.load("fl").model_copy(update={"grid_crs": None})
    with pytest.raises(ValueError, match="grid_crs"):
        ge.grid_crs(pack)


def test_geographic_grid_crs_refused() -> None:
    pack = states.load("fl").model_copy(update={"grid_crs": "EPSG:4326"})
    with pytest.raises(ValueError, match="projected"):
        ge.grid_crs(pack)


def test_bin_points_projects_lonlat_to_grid_cells() -> None:
    # Two points 10 m apart in Gainesville land in one cell; a point 5 km east does not.
    lon = np.array([-82.3248, -82.32470, -82.2700])
    lat = np.array([29.6516, 29.6516, 29.6516])
    ix, iy = ge.cell_index(*ge.project_points(lon, lat, "EPSG:5070"))
    assert (ix[0], iy[0]) == (ix[1], iy[1])
    assert (ix[0], iy[0]) != (ix[2], iy[2])


def test_aggregate_counts_and_sums_per_cell() -> None:
    ix = np.array([3, 3, 4, 3], dtype=np.int64)
    iy = np.array([7, 7, 7, 8], dtype=np.int64)
    res = np.array([True, False, True, True])
    units = np.array([1.0, 2.0, 4.0, 8.0])
    cells = ge.aggregate("12001", ix, iy, res, {"units": units})
    got = {
        ge.cell_id(a, b): (int(n), float(u))
        for a, b, n, u in zip(
            cells.ix, cells.iy, cells.residential, cells.values["units"], strict=True
        )
    }
    assert got == {"3_7": (1, 3.0), "4_7": (1, 4.0), "3_8": (1, 8.0)}


# 2. planted one-parcel cell -----------------------------------------------------------


def test_index_cells_matches_a_2d_unique() -> None:
    rng = np.random.default_rng(3)
    ix = rng.integers(-40, 40, 5000)
    iy = rng.integers(-3, 3000, 5000)
    index = ge.index_cells(ix, iy)
    uniq, inverse = np.unique(np.stack([ix, iy], axis=1), axis=0, return_inverse=True)
    assert index.ix.tolist() == uniq[:, 0].tolist()
    assert index.iy.tolist() == uniq[:, 1].tolist()
    assert index.inverse.tolist() == inverse.reshape(-1).tolist()


def test_planted_one_parcel_cell_absent_and_in_suppressed_total() -> None:
    cells = _cells([(0, 0, 9, 90.0), (1, 0, 8, 80.0), (2, 0, 7, 70.0), (9, 9, 1, 1.0)])
    out = ge.suppress(cells, k=FIXTURE_K)
    assert "9_9" not in out.cells
    assert out.suppressed is not None
    assert out.suppressed.residential >= FIXTURE_K
    assert out.suppressed.cells >= 2
    # the planted cell's parcel and units are inside the suppressed total
    hidden = out.total.residential - sum(c.residential for c in out.cells.values())
    assert hidden == out.suppressed.residential
    assert out.suppressed.residential >= 1


# 3. complementary suppression ---------------------------------------------------------


def test_complementary_adds_smallest_other_cell_lowest_id_on_tie() -> None:
    # one small cell (2 parcels): the total alone would equal it, so the smallest other
    # cell joins; 6_0 and 5_0 tie at 6 parcels and the lower id 5_0 is taken.
    cells = _cells([(0, 0, 20, 1.0), (6, 0, 6, 1.0), (5, 0, 6, 1.0), (8, 0, 2, 1.0)])
    out = ge.suppress(cells, k=FIXTURE_K)
    assert _ids(out) == {"0_0", "6_0"}
    assert out.suppressed is not None
    assert (out.suppressed.cells, out.suppressed.residential) == (2, 8)


def test_two_small_cells_below_k_together_pull_a_third() -> None:
    # 2_0 and 3_0 hold 2 parcels together (< k), so the smallest other cell 1_0 joins.
    rows = [
        (0, 0, 30, 1.0),
        (4, 0, 20, 1.0),
        (1, 0, 9, 1.0),
        (2, 0, 1, 1.0),
        (3, 0, 1, 1.0),
    ]
    out = ge.suppress(_cells(rows), k=FIXTURE_K)
    assert _ids(out) == {"0_0", "4_0"}
    assert out.suppressed is not None
    assert (out.suppressed.cells, out.suppressed.residential) == (3, 11)


def test_no_small_cell_publishes_every_cell_and_no_suppressed_total() -> None:
    cells = _cells([(0, 0, 9, 1.0), (1, 0, 8, 1.0)])
    out = ge.suppress(cells, k=FIXTURE_K)
    assert _ids(out) == {"0_0", "1_0"}
    assert out.suppressed is None
    assert not out.county_only


# 4. differencing ----------------------------------------------------------------------


@pytest.mark.parametrize("planted", [1, 2, 4])
def test_differencing_cannot_recover_a_single_suppressed_cell(planted: int) -> None:
    rng = np.random.default_rng(27)
    rows = [
        (i, 0, int(n), float(n) * 1.5) for i, n in enumerate(rng.integers(5, 40, 12))
    ]
    rows.append((50, 50, planted, 1000.0 + planted))
    out = ge.suppress(_cells(rows), k=FIXTURE_K)
    payload = out.as_dict()
    published_units = sum(c["units"] for c in payload["cells"].values())
    hidden_units = payload["total"]["units"] - published_units
    assert payload["suppressed"] is not None
    # every hidden cell is one of at least two; the hidden sum equals no single cell
    assert payload["suppressed"]["cells"] >= 2
    hidden_rows = [r for r in rows if ge.cell_id(r[0], r[1]) not in payload["cells"]]
    assert len(hidden_rows) >= 2
    assert math.isclose(hidden_units, sum(r[3] for r in hidden_rows))
    assert all(not math.isclose(hidden_units, r[3]) for r in hidden_rows)


# 5. A13 county-only and A05 identical ids ---------------------------------------------


def test_county_with_fewer_than_two_publishable_cells_publishes_total_only() -> None:
    cells = _cells([(0, 0, 40, 4.0), (1, 0, 3, 3.0), (2, 0, 1, 1.0)])
    out = ge.suppress(cells, k=FIXTURE_K)
    assert out.county_only
    assert out.cells == {}
    assert out.suppressed is None
    assert out.total.residential == 44
    assert out.as_dict()["total"]["units"] == 8.0


def test_two_runs_of_one_lock_suppress_identical_cell_ids() -> None:
    rows = [(i % 7, i // 7, (i * 13) % 11, float(i)) for i in range(49)]
    first = ge.suppress(_cells(rows), k=FIXTURE_K)
    # the same parcels with other values (another lever level) hide the same cells
    other = [(a, b, n, u * 3 + 1) for a, b, n, u in rows]
    second = ge.suppress(_cells(other), k=FIXTURE_K)
    assert _ids(first) == _ids(second)
    shuffled = list(reversed(rows))
    assert _ids(ge.suppress(_cells(shuffled), k=FIXTURE_K)) == _ids(first)


# 6. k is required ---------------------------------------------------------------------


@pytest.mark.parametrize("k", [None, 0, -1, 1])
def test_k_unset_or_below_two_refuses(k: int | None) -> None:
    cells = _cells([(0, 0, 9, 1.0), (1, 0, 8, 1.0)])
    with pytest.raises(ge.ExportRefused, match="k"):
        ge.suppress(cells, k=k)


def test_committed_config_has_k_unset_and_load_refuses() -> None:
    config = ge.load_config()
    assert config.k is None
    with pytest.raises(ge.ExportRefused, match="counsel"):
        config.required_k()


def test_config_reads_k_from_a_file(tmp_path: Path) -> None:
    path = tmp_path / "publish.yaml"
    path.write_text("k: 7\n", encoding="utf-8")
    assert ge.load_config(path).required_k() == 7


# 7. no geometry; synthetic stamp only from the source ---------------------------------

FORBIDDEN_KEYS = {"parcel_id", "parcel_ids", "lon", "lat", "geometry", "x", "y", "wkb"}


def _keys(obj: object) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | set(
            itertools.chain.from_iterable(_keys(v) for v in obj.values())
        )
    if isinstance(obj, list):
        return set(itertools.chain.from_iterable(_keys(v) for v in obj))
    return set()


def _grid(source: dict[str, object]) -> dict[str, object]:
    cells = _cells([(0, 0, 9, 1.0), (1, 0, 8, 2.0), (2, 0, 1, 3.0)])
    plan = ge.plan_suppression([cells], FIXTURE_K)
    return ge.export_grid(source, [cells], plan, crs="EPSG:5070")


def test_export_has_no_parcel_geometry_keys() -> None:
    out = _grid({"lever": "fee", "level": "1", "lock_sha": "a" * 64})
    assert not (_keys(out) & FORBIDDEN_KEYS)
    assert out["grid_crs"] == "EPSG:5070" and out["cell_m"] == 1000


def test_synthetic_copied_only_when_the_source_carries_it() -> None:
    plain = _grid({"lever": "fee", "level": "1", "lock_sha": "a" * 64})
    assert "synthetic" not in plain
    stamped = _grid(
        {"lever": "fee", "level": "1", "lock_sha": "a" * 64, "synthetic": True}
    )
    assert stamped["synthetic"] is True
    assert stamped["lock_sha"] == "a" * 64


# 8. size budget, methods map, variants ledger -----------------------------------------


def _methods() -> dict[str, str]:
    return dict(registry.default_methods())


def _variant_methods(i: int) -> dict[str, str]:
    # a fixture variant: one slot names a method id that exists only in this test
    return {**_methods(), "option_rule": f"fixture_variant_{i}@0.0.1"}


def test_bundle_carries_methods_once_and_every_ref_resolves() -> None:
    methods = _methods()
    variant = {"variant_id": "fixture-variant", "methods": _variant_methods(0)}
    bundle = ge.run_bundle(
        run_hash="b" * 64,
        methods=methods,
        figures=[{"run_hash": "b" * 64, "methods_ref": methods_ref(methods)}],
        variants=[variant],
        method_deltas=[{"variant_id": "fixture-variant"}],
    )
    refs = bundle["methods"]
    # each map once: the run's and the variant's, keyed by their methods_ref
    assert len(refs) == 2
    assert all(set(fig) == {"run_hash", "methods_ref"} for fig in bundle["figures"])
    assert methods_ref(methods) in refs and refs[methods_ref(methods)] == methods
    for fig in bundle["figures"]:
        assert fig["methods_ref"] in refs
    ledger = bundle["variants_run"]
    assert [v["variant_id"] for v in ledger] == ["fixture-variant"]
    assert ledger[0]["methods_ref"] in refs


def test_bundle_refuses_a_figure_whose_methods_ref_does_not_resolve() -> None:
    with pytest.raises(ge.ExportRefused, match="methods_ref"):
        ge.run_bundle(
            run_hash="b" * 64,
            methods=_methods(),
            figures=[{"run_hash": "b" * 64, "methods_ref": "c" * 64}],
            variants=[],
            method_deltas=[],
        )


def test_bundle_keeps_every_variant_and_caps_method_deltas_at_two() -> None:
    methods = _methods()
    variants = [
        {"variant_id": f"v{i}", "methods": _variant_methods(i)} for i in range(4)
    ]
    ok = ge.run_bundle(
        "b" * 64, methods, [], variants, [{"variant_id": "v0"}, {"variant_id": "v2"}]
    )
    assert [v["variant_id"] for v in ok["variants_run"]] == ["v0", "v1", "v2", "v3"]
    with pytest.raises(ge.ExportRefused, match="two"):
        ge.run_bundle(
            "b" * 64, methods, [], variants, [{"variant_id": f"v{i}"} for i in range(3)]
        )
    with pytest.raises(ge.ExportRefused, match="ledger"):
        ge.run_bundle("b" * 64, methods, [], variants, [{"variant_id": "missing"}])


def test_alachua_sized_grid_set_fits_25_mb() -> None:
    # fixture: 300,000 points over 60 x 60 km and 25 lever grids (5 levers x 5 levels)
    rng = np.random.default_rng(7)
    n = 300_000
    ix, iy = ge.cell_index(rng.uniform(0, 60_000, n), rng.uniform(0, 60_000, n))
    res = rng.random(n) < 0.8
    index = ge.index_cells(ix, iy)
    plan = ge.plan_suppression(
        [ge.aggregate_indexed("12001", index, res, {})], FIXTURE_K
    )
    total = 0
    for level in range(25):
        units = rng.random(n) * level
        cells = ge.aggregate_indexed(
            "12001", index, res, {"units": units, "parcels": res * 1.0}
        )
        grid = ge.export_grid(
            {"lever": f"l{level // 5}", "level": str(level % 5), "lock_sha": "a" * 64},
            [cells],
            plan,
            crs="EPSG:5070",
        )
        total += len(ge.dumps(grid))
    assert total <= ge.RUN_BYTES_MAX == 25 * 1024 * 1024


# B1 non-finite coordinates (lead checker 2026-11-16) ----------------------------------


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_cell_index_refuses_non_finite_coordinates(bad: float) -> None:
    with pytest.raises(ge.ExportRefused, match="NaN or infinite"):
        ge.cell_index([100.0, bad], [5.0, 5.0])
    with pytest.raises(ge.ExportRefused, match="NaN or infinite"):
        ge.cell_index([100.0, 7.0], [5.0, bad])


def test_parcels_with_no_coordinates_are_in_no_cell_and_in_the_ledger_row() -> None:
    # lead probe D/E: NaN and inf parcels beside a real cluster of 5 parcels
    x = np.array([np.inf, np.nan, 500100.0, 500200.0, 500300.0, 500400.0, 500500.0])
    y = np.array([300500.0, np.nan, 300100.0, 300200.0, 300300.0, 300400.0, 300500.0])
    index = ge.index_points(x, y)
    assert index.ok.tolist() == [False, False, True, True, True, True, True]
    cells = ge.aggregate_indexed("12001", index, np.ones(7), {"v": np.arange(7.0)})
    ids = [ge.cell_id(a, b) for a, b in zip(cells.ix, cells.iy, strict=True)]
    assert ids == ["500_300"]
    assert cells.residential.tolist() == [5]
    assert (cells.nocoord_parcels, cells.nocoord_residential) == (2, 2)
    assert cells.nocoord_values == {"v": 1.0}
    out = ge.suppress(cells, k=FIXTURE_K).as_dict()
    # no "0_0" or other cell holds the two parcels; the total keeps them
    assert "0_0" not in out["cells"] and all("0_" not in c for c in out["cells"])
    assert out["total"]["residential"] == 7
    assert out["no_coordinates"] == {
        "parcels_present": True,
        "residential": None,
        "under_k": True,
    }


def test_all_coordinates_missing_publishes_no_cell() -> None:
    x2 = np.full(5, 500100.0)
    y2 = np.full(5, np.nan)
    cells = ge.aggregate_indexed(
        "12001", ge.index_points(x2, y2), np.ones(5), {"v": np.ones(5)}
    )
    out = ge.suppress(cells, k=FIXTURE_K).as_dict()
    assert out["cells"] == {}
    assert out["county_only"]
    assert out["total"]["residential"] == 5
    assert out["no_coordinates"]["residential"] == 5


def test_withheld_no_coordinates_count_joins_the_suppressed_total() -> None:
    # 2 parcels without coordinates (withheld, under k) and three cells >= k: the
    # bucket alone would be a one-part total, so a shown cell is hidden with it.
    index = ge.index_points(
        np.array([np.nan, np.nan] + [500.0] * 9 + [1500.0] * 8 + [2500.0] * 7),
        np.zeros(26),
    )
    cells = ge.aggregate_indexed("12001", index, np.ones(26), {"v": np.ones(26)})
    out = ge.suppress(cells, k=FIXTURE_K).as_dict()
    assert set(out["cells"]) == {"0_0", "1_0"}
    assert out["suppressed"] == {"cells": 1, "residential": 9, "v": 9.0}


# B2 complementary suppression undone by subtraction (lead checker 2026-11-16) ---------


def _attacker_tables(
    rows: list[tuple[int, int, int]], k: int
) -> tuple[ge.PublishedCounty, list[tuple[int, ...]]]:
    """The attacker of the lead's B2 spec, enumerated by brute force (independent of
    ge.pinned): knows k and every published number (shown cells and counts, how many
    cells are hidden, the hidden total) and the public bounds of the rule (a hidden
    cell holds 0 to k - 1 parcels, or k up to the smallest shown cell; at least one
    hidden cell is under k). Returns every hidden table that fits."""
    cells = _cells([(a, b, n, 1.0) for a, b, n in rows])
    out = ge.suppress(cells, k=k)
    if out.county_only or out.suppressed is None:
        return out, []
    n_hidden = out.suppressed.cells
    total = out.suppressed.residential
    most = min(t.residential for t in out.cells.values())
    allowed = [v for v in range(total + 1) if v < k or k <= v <= most]
    fits = [
        counts
        for counts in itertools.product(allowed, repeat=n_hidden)
        if sum(counts) == total and min(counts) < k
    ]
    return out, fits


def _pinned_under_k(fits: list[tuple[int, ...]], k: int) -> list[int]:
    """Counts under k that appear in every fitting table (an attacker learns that a
    hidden cell holds exactly that many parcels)."""
    return [v for v in range(k) if fits and all(v in f for f in fits)]


def test_lead_fixture_1_5_5_20_pins_no_hidden_count() -> None:
    rows = [(100, 100, 1), (200, 100, 5), (300, 100, 5), (400, 100, 20)]
    out, fits = _attacker_tables(rows, k=5)
    assert out.suppressed is not None
    # published: shown 5 and 20, two hidden cells holding 6; {1, 5}, {2, 4} and
    # {3, 3} all fit, so no hidden count under k is pinned
    assert sorted(set(tuple(sorted(f)) for f in fits)) == [(1, 5), (2, 4), (3, 3)]
    assert _pinned_under_k(fits, 5) == []
    assert not ge.pinned([1, 5], 0, 5, 5)


def test_audit_flags_a_pinnable_table() -> None:
    # k = 2, two hidden cells holding 3, smallest shown 2: only {1, 2} fits ({0, 3}
    # breaks the bound 3 > 2), so the 1 is pinned and the audit must say so
    assert ge.pinned([1, 2], 0, 2, 2)


def test_audit_hides_more_until_nothing_is_pinned() -> None:
    # k = 2: cells 1, 2, 2, 9. First pass hides {1, 2} (total 3, pinned as above), so
    # the next smallest shown cell joins: {1, 2, 2} total 5 has several splits.
    rows = [(0, 0, 1), (1, 0, 2), (2, 0, 2), (3, 0, 9), (4, 0, 8)]
    out, fits = _attacker_tables(rows, k=2)
    assert out.suppressed is not None and out.suppressed.cells == 3
    assert _pinned_under_k(fits, 2) == []


@pytest.mark.parametrize("seed", range(60))
def test_brute_force_attacker_never_pins_a_hidden_count_under_k(seed: int) -> None:
    rng = np.random.default_rng(seed)
    k = int(rng.integers(2, 6))
    n_cells = int(rng.integers(3, 7))
    rows = [(i, 0, int(rng.integers(0, 3 * k))) for i in range(n_cells)]
    out, fits = _attacker_tables(rows, k)
    assert _pinned_under_k(fits, k) == [], (rows, k, fits)


def test_brute_force_with_a_withheld_no_coordinates_count() -> None:
    # the bucket is withheld (1 to k - 1), so its own count is never pinned either
    for seed in range(30):
        rng = np.random.default_rng(100 + seed)
        k = int(rng.integers(3, 6))
        counts = [int(c) for c in rng.integers(0, 3 * k, int(rng.integers(3, 6)))]
        bucket = int(rng.integers(1, k))
        c = _cells([(i, 0, n, 1.0) for i, n in enumerate(counts)])
        cells = ge.CountyCells(
            "12001", c.ix, c.iy, c.residential, c.values, bucket, bucket, {"v": 1.0}
        )
        out = ge.suppress(cells, k=k)
        if out.county_only:
            continue
        assert out.suppressed is not None
        hidden_n = out.suppressed.cells
        total = out.suppressed.residential
        most = min(t.residential for t in out.cells.values())
        allowed = [v for v in range(total + 1) if v < k or k <= v <= most]
        buckets = set()
        tables = []
        for b in range(1, k):
            for tab in itertools.product(allowed, repeat=hidden_n):
                if sum(tab) + b == total:
                    buckets.add(b)
                    tables.append(tab)
        assert len(buckets) >= 2, (counts, bucket, k)
        assert _pinned_under_k(tables, k) == [] or hidden_n == 0, (counts, bucket, k)


# R3 one plan per lock (lead checker 2026-11-16) ---------------------------------------


def test_plan_refuses_a_level_whose_counts_differ() -> None:
    rows = [(0, 0, 9, 1.0), (1, 0, 8, 1.0), (2, 0, 1, 1.0), (3, 0, 7, 1.0)]
    plan = ge.plan_suppression([_cells(rows)], FIXTURE_K)
    other = [(0, 0, 9, 1.0), (1, 0, 8, 1.0), (2, 0, 6, 1.0), (3, 0, 7, 1.0)]
    with pytest.raises(ge.ExportRefused, match="differ from the suppression plan"):
        plan.apply(_cells(other))
    src = {"lever": "fee", "level": "2", "lock_sha": "a" * 64}
    with pytest.raises(ge.ExportRefused, match="differ"):
        ge.export_grid(src, [_cells(other)], plan, crs="EPSG:5070")


def test_one_plan_hides_the_same_ids_at_every_level() -> None:
    rows = [(i % 7, i // 7, (i * 13) % 11, float(i)) for i in range(49)]
    plan = ge.plan_suppression([_cells(rows)], FIXTURE_K)
    ids = set()
    for level in range(5):
        lvl = [(a, b, n, u * level + 2) for a, b, n, u in rows]
        ids.add(frozenset(plan.apply(_cells(lvl)).cells))
    assert len(ids) == 1


# Q1 global ids and joint suppression across a county line (lead decision) -------------


def _county(fips: str, rows: list[tuple[int, int, int]]) -> ge.CountyCells:
    c = _cells([(a, b, n, float(n)) for a, b, n in rows])
    return ge.CountyCells(fips, c.ix, c.iy, c.residential, c.values)


def test_cell_ids_are_global_grid_ids() -> None:
    # the id is the EPSG:5070 index itself, the same whichever county holds the parcel
    ix, iy = ge.cell_index([1_234_567.0], [-987.0])
    assert ge.cell_id(ix[0], iy[0]) == "1234_-1"


def test_a_cell_split_by_a_county_line_is_hidden_jointly() -> None:
    # cell 5_0 is split: 3 parcels in county A (hidden there) and 9 in county B. B must
    # hide its piece too, so no piece of a hidden split cell is published anywhere.
    a = _county("12001", [(5, 0, 3), (6, 0, 9), (7, 0, 8), (8, 0, 7)])
    b = _county("12003", [(5, 0, 9), (1, 0, 9), (2, 0, 8), (3, 0, 7), (4, 0, 6)])
    plan = ge.plan_suppression([a, b], FIXTURE_K)
    pa, pb = plan.apply(a), plan.apply(b)
    assert "5_0" not in pa.cells
    assert "5_0" not in pb.cells
    assert pb.suppressed is not None and pb.suppressed.cells >= 2


def test_a_piece_under_k_is_hidden_even_when_the_merged_cell_reaches_k() -> None:
    a = _county("12001", [(5, 0, 1), (6, 0, 9), (7, 0, 8), (8, 0, 7)])
    b = _county("12003", [(5, 0, 9), (1, 0, 9), (2, 0, 8), (3, 0, 7)])
    plan = ge.plan_suppression([a, b], FIXTURE_K)
    assert "5_0" not in plan.apply(a).cells
    assert "5_0" not in plan.apply(b).cells


def test_a_county_twice_is_refused() -> None:
    a = _county("12001", [(5, 0, 9), (6, 0, 9)])
    with pytest.raises(ge.ExportRefused, match="twice"):
        ge.plan_suppression([a, a], FIXTURE_K)


# Pin audit speed-up (lead checker round 2): same answers as the first bitset audit


def _reach_reference(
    n: int, values: Sequence[int], k: int, cap: int, start: tuple[int, int] = (1, 0)
) -> tuple[int, int]:
    """Return two bitsets over sums 0..cap after adding n parts drawn from values to
    start: sums reachable with no part under k, and with at least one part under k."""
    full = (1 << (cap + 1)) - 1
    none, some = start
    for _ in range(n):
        new_none, new_some = 0, 0
        for v in values:
            if v > cap:
                continue
            if v < k:
                new_some |= (none | some) << v
            else:
                new_none |= none << v
                new_some |= some << v
        none, some = new_none & full, new_some & full
    return none, some


def _pinned_reference(
    hidden: Sequence[int], bucket: int, k: int, most: int, free: int = 0
) -> bool:
    """The first-round bitset pin audit (f28fd8c1), kept as the reference: tell
    whether an attacker who knows k, the published numbers and the rule's
    bounds could pin a residential count under k (B2). The attacker sees how many
    cells are hidden, their total (plus the no_coordinates count, withheld when 1 to
    k - 1) and the smallest shown cell (most): each hidden cell holds 0 to k - 1
    parcels (a primary) or k to most (a complement; complements are the smallest
    other cells), and at least one hidden part is a primary. The free cells (hidden
    because a neighbouring county hides the same split cell, Q1) may hold any count
    and lift the primary rule. A count v under k is pinned when every hidden table
    that fits holds a bounded cell of exactly v, or when only one withheld
    no_coordinates count fits."""
    n = len(hidden)
    unknown = 0 < bucket < k
    total = int(sum(hidden)) + (bucket if unknown else 0)
    buckets = range(1, k) if unknown else range(0, 1)
    cap = total
    every = list(range(0, min(most, cap) + 1))
    anything = list(range(0, cap + 1))
    loose = unknown or free > 0

    def fits(values: Sequence[int]) -> set[int]:
        start = _reach_reference(free, anything, k, cap)
        none, some = _reach_reference(n - free, values, k, cap, start)
        found = set()
        for b in buckets:
            s = total - b
            if s >= 0 and ((some >> s) & 1 or (loose and (none >> s) & 1)):
                found.add(b)
        return found

    if unknown and len(fits(every)) <= 1:
        return True
    return any(n > free and not fits([w for w in every if w != v]) for v in range(0, k))


def test_interval_pin_check_matches_the_bitset_reference() -> None:
    rng = np.random.default_rng(2027)
    seen = {True: 0, False: 0}
    for _ in range(4000):
        k = int(rng.integers(2, 9))
        n = int(rng.integers(1, 7))
        hidden = [int(v) for v in rng.integers(0, 3 * k, n)]
        free = int(rng.integers(0, n + 1)) if rng.random() < 0.3 else 0
        bucket = int(rng.integers(0, 2 * k)) if rng.random() < 0.4 else 0
        most = int(rng.integers(k, 4 * k))
        want = _pinned_reference(hidden, bucket, k, most, free)
        assert ge.pinned(hidden, bucket, k, most, free) == want, (
            hidden,
            bucket,
            k,
            most,
            free,
        )
        seen[want] += 1
    assert seen[True] > 100 and seen[False] > 100


@pytest.mark.parametrize("seed", range(12))
def test_plans_are_identical_with_the_reference_audit(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = np.random.default_rng(500 + seed)
    k = int(rng.integers(2, 12))
    n = int(rng.integers(5, 60))
    side = 8
    counties = []
    for f, fips in enumerate(("12001", "12003")):
        ix = np.arange(n, dtype=np.int64) % side + f * (side - 2)
        iy = np.arange(n, dtype=np.int64) // side
        res = (rng.geometric(1 / (2 * k), n) - 1).astype(np.int64)
        bucket = int(rng.integers(0, 2 * k)) if rng.random() < 0.5 else 0
        counties.append(ge.CountyCells(fips, ix, iy, res, {}, bucket, bucket, {}))
    fast = ge.plan_suppression(counties, k)
    monkeypatch.setattr(ge, "pinned", _pinned_reference)
    slow = ge.plan_suppression(counties, k)
    for fips in ("12001", "12003"):
        assert np.array_equal(fast.counties[fips].hidden, slow.counties[fips].hidden)
        assert fast.counties[fips].county_only == slow.counties[fips].county_only
