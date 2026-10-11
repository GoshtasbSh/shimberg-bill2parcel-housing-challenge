# These tests check the per-stratum break-even histograms: the log-spaced bin edges, the
# one option per parcel choice, the counts and units in each bin and the merge of county
# chunks. Session 05 made them; every run folder and number here is synthetic.
import json
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from b2p.assumptions import load_assumptions
from b2p.histograms import (
    TODAY,
    Histograms,
    HistogramSettings,
    bin_edges,
    build,
    choose_option,
    merge,
)
from b2p.pipeline import RUN_OPTIONS, read_parcels, run_deterministic
from b2p.store import COUNTY_FIPS, build_store
from synth_parcels import write_new_layers
from synth_store import CITY_A, CITY_B, write_attributes, write_places, write_polygons

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "assumptions" / "fl-2026q3.yaml"
K = len(RUN_OPTIONS)
LO, HI = 0.1, 10.0
Numbers = dict[str, np.ndarray]


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("sample") / "data"
    write_polygons(folder)
    write_attributes(folder)
    write_places(folder, [CITY_A, CITY_B])
    write_new_layers(folder)
    build_store(folder)
    return folder


@pytest.fixture(scope="module")
def parcels(data: Path) -> pa.Table:
    return read_parcels(data, [11, 12])


@pytest.fixture(scope="module")
def settings() -> HistogramSettings:
    return HistogramSettings.from_assumptions(load_assumptions(DEFAULT))


def numbers(n: int, seed: int) -> Numbers:
    """Return one side's synthetic pro forma numbers, shape (options, parcels).

    The rent multiplier is 1 over the cost multiplier, so both agree on feasibility
    the way the Session 04 break-even multipliers do.
    """
    rng = np.random.default_rng(seed)
    units = rng.integers(0, 5, (K, n))
    allowed = units > 0
    computed = allowed & (rng.random((K, n)) > 0.1)
    raw = np.exp(rng.normal(0.0, 1.5, (K, n)))
    cost = np.clip(raw, LO, HI)
    rent = np.clip(1.0 / raw, LO, HI)
    clip_cost = np.where(
        raw < LO, "clipped_low", np.where(raw > HI, "clipped_high", "none")
    )
    clip_rent = np.where(
        1 / raw < LO, "clipped_low", np.where(1 / raw > HI, "clipped_high", "none")
    )
    out: Numbers = {
        "allowed": allowed,
        "units": units.astype(np.int64),
        "computed": computed,
        "residual": np.where(computed, np.round(rng.normal(0, 1e5, (K, n))), 0.0),
        "cost": np.where(computed, cost, 0.0),
        "rent": np.where(computed, rent, 0.0),
        "clip_cost": np.where(computed, clip_cost, "not_computed"),
        "clip_rent": np.where(computed, clip_rent, "not_computed"),
        "feasible": computed & (raw >= 1.0),
    }
    return out


def table(parcels: pa.Table, nums: Numbers, today: bool) -> pa.Table:
    """Return a Session 04 shaped options.parquet (bill) or today.parquet table."""
    n = parcels.num_rows
    s = "_today" if today else ""
    names = {
        "allowed": "allowed_today" if today else "allowed_under_bill",
        "units": "units_today" if today else "units_bill",
        "computed": f"computed{s}",
        "residual": f"residual{s}",
        "cost": f"breakeven_cost_multiplier{s}",
        "rent": f"breakeven_rent_multiplier{s}",
        "clip_cost": f"clip_flag_cost{s}",
        "clip_rent": f"clip_flag_rent{s}",
        "feasible": "feasible_today" if today else "feasible_under_bill",
    }
    columns: dict[str, Any] = {
        "co_no": pa.array(np.tile(parcels.column("co_no").to_numpy(), K)),
        "parcel_id": pa.array(parcels.column("parcel_id").to_pylist() * K),
        "option": pa.array(np.repeat(np.array(RUN_OPTIONS), n)),
    }
    for key, name in names.items():
        columns[name] = pa.array(nums[key].reshape(-1))
    return pa.table(columns)


def write_run(
    folder: Path,
    data: Path,
    parcels: pa.Table,
    today: Numbers,
    bills: dict[str, Numbers],
) -> Path:
    """Write a synthetic run folder with the files build reads; return it."""
    folder.mkdir(parents=True)
    counties = sorted(set(parcels.column("co_no").to_pylist()))
    run = {
        "counties": counties,
        "county_fips": [COUNTY_FIPS[c] for c in counties],
        "parcels": {"rows": parcels.num_rows, "store": str(data / "b2p.duckdb")},
        "scenarios": [{"id": name} for name in bills],
    }
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    pq.write_table(table(parcels, today, True), folder / "today.parquet")
    for name, nums in bills.items():
        (folder / name).mkdir()
        pq.write_table(table(parcels, nums, False), folder / name / "options.parquet")
    return folder


def side_rows(parcels: pa.Table, nums: Numbers, side: str) -> pa.Table:
    """Return the rows choose_option reads for one side."""
    n = parcels.num_rows
    return pa.table(
        {
            "side": pa.array([side] * (K * n)),
            "co_no": pa.array(np.tile(parcels.column("co_no").to_numpy(), K)),
            "parcel_id": pa.array(parcels.column("parcel_id").to_pylist() * K),
            "option": pa.array(np.repeat(np.array(RUN_OPTIONS), n)),
            "allowed": pa.array(nums["allowed"].reshape(-1)),
            "units": pa.array(nums["units"].reshape(-1)),
            "computed": pa.array(nums["computed"].reshape(-1)),
            "residual": pa.array(nums["residual"].reshape(-1)),
        }
    )


def small(
    residual: list[float], units: list[int], computed: list[bool] | None = None
) -> pa.Table:
    """Return one parcel's five option rows for choose_option."""
    return pa.table(
        {
            "side": ["bill"] * K,
            "co_no": [11] * K,
            "parcel_id": ["P1"] * K,
            "option": list(RUN_OPTIONS),
            "allowed": [u > 0 for u in units],
            "units": units,
            "computed": computed if computed is not None else [u > 0 for u in units],
            "residual": residual,
        }
    )


def chosen(t: pa.Table) -> list[str]:
    return [str(v) for v in t.column("option").to_pylist()]


def candidates(nums: Numbers) -> np.ndarray:
    return np.asarray((nums["allowed"] & (nums["units"] > 0)).any(axis=0))


def by_side(h: Histograms, scenario: str, side: str) -> list[int]:
    return [
        i for i, s in enumerate(h.strata) if s.scenario == scenario and s.side == side
    ]


def test_counts_per_stratum_sum_to_the_parcel_count(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    today, bill = numbers(n, 1), numbers(n, 2)
    run = write_run(tmp_path / "run", data, parcels, today, {"s1": bill})
    h = build(run, ["s1"], settings)
    for scenario, side, nums in ((TODAY, "today", today), ("s1", "bill", bill)):
        rows = by_side(h, scenario, side)
        assert int(h.affected[rows].sum()) == int(candidates(nums).sum())
        for i in rows:
            assert 0 < int(h.parcels[i].sum()) <= int(h.affected[i])


def test_counts_on_a_session_04_run_of_the_synthetic_sample_sum_to_the_parcel_count(
    tmp_path: Path, data: Path, settings: HistogramSettings
) -> None:
    run = run_deterministic([11], ["adu-benchmark"], tmp_path, data)
    h = build(run, ["adu-benchmark"], settings)
    options = pq.read_table(run / "adu-benchmark" / "options.parquet")
    units = options.column("units_bill").to_numpy().reshape(K, -1)
    allowed = options.column("allowed_under_bill").to_numpy().reshape(K, -1)
    computed = options.column("computed").to_numpy().reshape(K, -1)
    expected = int(((units > 0) & allowed).any(axis=0).sum())
    rows = by_side(h, "adu-benchmark", "bill")
    assert int(h.affected[rows].sum()) == expected
    in_histogram = int(h.parcels[rows].sum())
    assert in_histogram <= expected
    assert in_histogram == int(((units > 0) & allowed & computed).any(axis=0).sum())


def test_bins_cover_the_clipped_multiplier_range() -> None:
    edges = bin_edges(LO, HI, 200)
    assert len(edges) == 201
    assert edges[0] == LO and edges[-1] == HI
    assert np.all(np.diff(edges) > 0)
    assert np.allclose(np.diff(np.log(edges)), np.log(HI / LO) / 200)
    assert 1.0 in edges


def test_one_is_an_exact_edge_for_odd_bins_and_asymmetric_ranges() -> None:
    odd = bin_edges(LO, HI, 7)
    assert 1.0 in odd and len(odd) == 9
    skew = bin_edges(0.2, 10.0, 200)
    assert 1.0 in skew and skew[0] == 0.2 and skew[-1] == 10.0
    assert np.all(np.diff(skew) > 0)


def test_clipped_multipliers_fall_in_the_edge_bins(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    high, low = numbers(n, 3), numbers(n, 4)
    for nums, cost, rent in ((high, HI, LO), (low, LO, HI)):
        c = nums["computed"]
        nums["cost"] = np.where(c, cost, 0.0)
        nums["rent"] = np.where(c, rent, 0.0)
        nums["feasible"] = c & (cost >= 1.0)
    run = write_run(tmp_path / "run", data, parcels, high, {"s1": low})
    h = build(run, ["s1"], settings)
    last = len(h.edges) - 2
    for i in by_side(h, TODAY, "today"):
        assert int(h.parcels[i].sum()) == int(h.parcels[i, last, 0])
    for i in by_side(h, "s1", "bill"):
        assert int(h.parcels[i].sum()) == int(h.parcels[i, 0, last])


def test_missing_multipliers_never_enter_a_histogram(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    bill = numbers(n, 5)
    bill["computed"][:] = bill["allowed"]
    bill["cost"] = np.where(bill["allowed"], np.nan, 0.0)
    bill["rent"] = np.where(bill["allowed"], np.nan, 0.0)
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 6), {"s1": bill})
    h = build(run, ["s1"], settings)
    rows = by_side(h, "s1", "bill")
    assert int(h.parcels[rows].sum()) == 0
    assert float(h.units[rows].sum()) == 0.0
    assert not np.isnan(h.units).any()
    assert int(h.affected[rows].sum()) == int(candidates(bill).sum())


def test_units_weighting_matches_units_that_fit(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    bill = numbers(n, 7)
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 8), {"s1": bill})
    h = build(run, ["s1"], settings)
    picked = choose_option(side_rows(parcels, bill, "bill"), max_residual=True)
    k = np.array([RUN_OPTIONS.index(o) for o in chosen(picked)])
    # Parcel ids repeat across counties ("00042"): find rows by county and id.
    keys = list(
        zip(
            parcels.column("co_no").to_pylist(),
            parcels.column("parcel_id").to_pylist(),
            strict=True,
        )
    )
    got = zip(
        picked.column("co_no").to_pylist(),
        picked.column("parcel_id").to_pylist(),
        strict=True,
    )
    p = np.array([keys.index(key) for key in got])
    entered = bill["computed"][k, p]
    expected = float(bill["units"][k, p][entered].sum())
    rows = by_side(h, "s1", "bill")
    assert float(h.units[rows].sum()) == expected
    assert np.all(h.units[rows] >= h.parcels[rows])


def test_one_option_per_parcel_by_largest_residual() -> None:
    t = small([5.0, 9.0, 7.0, -1.0, 0.0], [1, 2, 4, 6, 0])
    picked = choose_option(t, max_residual=True)
    assert picked.num_rows == 1
    assert chosen(picked) == ["duplex"]


def test_ties_go_to_fewer_units() -> None:
    t = small([3.0, 9.0, 9.0, 9.0, 0.0], [1, 4, 2, 6, 0])
    assert chosen(choose_option(t, max_residual=True)) == ["triplex_fourplex"]


def test_switch_off_picks_the_option_with_most_units() -> None:
    t = small([3.0, 9.0, 9.0, 1.0, 0.0], [1, 4, 2, 6, 0])
    assert chosen(choose_option(t, max_residual=False)) == ["small_apartments"]


def test_an_option_without_units_is_never_chosen() -> None:
    t = small([0.0, 0.0, 0.0, 0.0, 0.0], [0, 0, 0, 0, 0])
    assert choose_option(t, max_residual=True).num_rows == 0


def test_a_computed_option_beats_an_uncomputed_one() -> None:
    t = small(
        [-5.0, 0.0, 0.0, 0.0, 0.0], [1, 2, 0, 0, 0], [True, False, False, False, False]
    )
    assert chosen(choose_option(t, max_residual=True)) == ["adu"]


def test_rows_out_of_session_04_order_are_refused() -> None:
    t = small([5.0, 9.0, 7.0, -1.0, 0.0], [1, 2, 4, 6, 0])
    shuffled = t.take(pa.array([1, 0, 2, 3, 4]))
    with pytest.raises(ValueError, match="option after option"):
        choose_option(shuffled, max_residual=True)


def test_feasibility_at_default_multipliers_matches_session_04(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    bill = numbers(n, 9)
    c = bill["computed"]
    # One ulp off 1.0 on the wrong side of the edge: Session 04 feasibility decides.
    bill["cost"] = np.where(c, np.nextafter(1.0, 0.0), 0.0)
    bill["rent"] = np.where(c, np.nextafter(1.0, 2.0), 0.0)
    bill["feasible"] = c.copy()
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 10), {"s1": bill})
    h = build(run, ["s1"], settings)
    one = int(np.flatnonzero(h.edges == 1.0)[0])
    rows = by_side(h, "s1", "bill")
    feasible = int(h.parcels[rows][:, one:, :one].sum())
    assert feasible == int(h.parcels[rows].sum()) > 0


def test_today_strata_are_stored_once_under_the_today_label(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    bills = {"s1": numbers(n, 11), "s2": numbers(n, 12)}
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 13), bills)
    h = build(run, ["s1", "s2"], settings)
    today = [s for s in h.strata if s.side == "today"]
    assert today and all(s.scenario == TODAY for s in today)
    assert len(set(today)) == len(today)
    assert {s.scenario for s in h.strata if s.side == "bill"} == {"s1", "s2"}


def test_merge_of_two_county_chunks_equals_one_build(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    today, bill = numbers(n, 14), numbers(n, 15)
    whole = build(
        write_run(tmp_path / "all", data, parcels, today, {"s1": bill}),
        ["s1"],
        settings,
    )
    co = parcels.column("co_no").to_numpy()
    parts = []
    for county in (11, 12):
        mask = co == county
        sub = parcels.filter(pa.array(mask))
        t = {k: v[:, mask] for k, v in today.items()}
        b = {k: v[:, mask] for k, v in bill.items()}
        parts.append(
            build(
                write_run(tmp_path / str(county), data, sub, t, {"s1": b}),
                ["s1"],
                settings,
            )
        )
    merged = merge(parts[0], parts[1])
    assert merged.strata == whole.strata
    assert np.array_equal(merged.parcels, whole.parcels)
    assert np.array_equal(merged.units, whole.units)
    assert np.array_equal(merged.affected, whole.affected)
    assert np.array_equal(merged.edges, whole.edges)


def test_new_keys_are_read_from_the_assumption_set_not_code(
    tmp_path: Path, data: Path, parcels: pa.Table
) -> None:
    raw = yaml.safe_load(DEFAULT.read_text(encoding="utf-8"))
    for item in raw["assumptions"]:
        if item["key"] == "histogram_bins":
            item["value"] = 10
        if item["key"] == "option_choice_max_residual":
            item["value"] = False
    path = tmp_path / "edited.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    edited = HistogramSettings.from_assumptions(load_assumptions(path))
    assert edited.bins == 10 and edited.max_residual is False
    n = parcels.num_rows
    run = write_run(
        tmp_path / "run", data, parcels, numbers(n, 16), {"s1": numbers(n, 17)}
    )
    assert len(build(run, ["s1"], edited).edges) == 11


def test_a_missing_histogram_key_is_refused_by_name(tmp_path: Path) -> None:
    raw = yaml.safe_load(DEFAULT.read_text(encoding="utf-8"))
    raw["assumptions"] = [a for a in raw["assumptions"] if a["key"] != "histogram_bins"]
    path = tmp_path / "edited.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="histogram_bins"):
        HistogramSettings.from_assumptions(load_assumptions(path))


def test_a_scenario_missing_from_the_run_is_refused(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    run = write_run(
        tmp_path / "run", data, parcels, numbers(n, 18), {"s1": numbers(n, 19)}
    )
    with pytest.raises(ValueError, match="s2"):
        build(run, ["s2"], settings)


def test_multipliers_that_contradict_feasibility_are_refused(
    tmp_path: Path, data: Path, parcels: pa.Table, settings: HistogramSettings
) -> None:
    n = parcels.num_rows
    bill = numbers(n, 20)
    c = bill["computed"]
    bill["cost"] = np.where(c, 0.5, 0.0)
    bill["rent"] = np.where(c, 2.0, 0.0)
    bill["feasible"] = c.copy()
    run = write_run(tmp_path / "run", data, parcels, numbers(n, 21), {"s1": bill})
    with pytest.raises(ValueError, match="beyond rounding"):
        build(run, ["s1"], settings)
