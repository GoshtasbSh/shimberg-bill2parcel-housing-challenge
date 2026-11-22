"""V20 WP2 part 2: the fit-year +10% capacity pair (STATUS "V20 WP2 design (a)").

capacity_scale multiplies the per-lot cap, the density limit and the building
volume before the floor; it never touches the option maximum, the minimum units or
the ADU. Scale 1.0 is byte-identical and keeps the run hash; the base and the
+10% run are paired lot by lot from run_atoms(group=False).
"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
from b2p import atoms as am
from b2p import fit as ft
from b2p import hazard
from b2p.eligibility import STORY_FIELDS, UNIT_CAP_FIELDS
from b2p.envelope import LIMITS, EnvelopeSettings, default_settings, fit
from b2p.pipeline import RunSettings, run_deterministic
from synth_store import build_sample

PARAMS = {"unit_sqft_multi": 1000.0, "unit_sqft_adu": 600.0}
SCENARIOS = ["adu-benchmark", "missing-middle-benchmark"]


OPT = "small_apartments"
ACRE = 43560.0


def _fields(
    n: int,
    cap: float = np.nan,
    density: float = np.nan,
    coverage: float = 1.0,
    stories: float = 40.0,
) -> dict[str, Any]:
    """Every envelope column; caps and stories of option OPT set to one value."""
    base = {
        "max_units_by_right": np.nan,
        "mm_max_units": np.nan,
        "transit_max_units": np.nan,
        "min_lot_per_unit_sqft": np.nan,
        "max_density_du_per_acre": density,
        "transit_density_du_per_acre": np.nan,
        "lot_coverage_max": coverage,
        "height_max_stories": np.nan,
        "mm_max_stories": np.nan,
        "transit_max_stories": np.nan,
        "transit_distance_m": 800.0,
        "adu_min_size_sqft": 600.0,
    }
    for name in UNIT_CAP_FIELDS[OPT]:
        base[name] = cap
    for name in STORY_FIELDS[OPT]:
        base[name] = stories
    return {k: np.full(n, v, dtype=np.float64) for k, v in base.items()}


def _lots(lots: list[float]) -> pa.Table:
    n = len(lots)
    return pa.table(
        {
            "use_code": pa.array(["001"] * n, pa.string()),
            "lot_sqft": pa.array(lots, pa.float64()),
            "living_area": pa.array([1480] * n, pa.int64()),
            "transit_dist_m": pa.array([480.0] * n, pa.float64()),
        }
    )


def _scaled(scale: float) -> EnvelopeSettings:
    return replace(default_settings(), capacity_scale=scale)


def _open(**over: Any) -> EnvelopeSettings:
    top = {k: float("inf") for k in default_settings().max_units}
    lo = {k: 1 for k in default_settings().min_units}
    return replace(default_settings(), max_units=top, min_units=lo, **over)


# -- envelope ---------------------------------------------------------------------


def test_default_capacity_scale_is_one() -> None:
    assert default_settings().capacity_scale == 1.0


@pytest.mark.parametrize("bad", [0.0, -1.1, float("nan"), float("inf")])
def test_a_non_positive_or_non_finite_scale_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="capacity_scale"):
        _scaled(bad)


@pytest.mark.parametrize("binding", ["cap", "density", "volume"])
def test_scale_multiplies_the_binding_capacity_before_the_floor(binding: str) -> None:
    """Each binding quantity is 9.5: floor(9.5 x 1.1) = 10, while scaling after the
    floor gives floor(9) x 1.1 = 9.9 -> 9 (lead check WP2b: the order mutant must
    change the output)."""
    lot = ACRE
    if binding == "cap":
        f = _fields(1, cap=9.5)  # a non-integer cap
    elif binding == "density":
        f = _fields(1, density=9.5)
    else:  # 9,500 x 0.5 x 2 / 1000 = 9.5 -> 9; x1.1 = 10.45 -> 10
        f = _fields(1, coverage=0.5, stories=2.0)
        lot = 9500.0
    base = fit(OPT, f, _lots([lot]), PARAMS, _open())
    plus = fit(OPT, f, _lots([lot]), PARAMS, _open(capacity_scale=1.1))
    assert LIMITS[int(base.limit[0])] == binding
    assert LIMITS[int(plus.limit[0])] == binding
    assert (int(base.units[0]), int(plus.units[0])) == (9, 10)


def test_scale_never_moves_the_option_maximum_or_the_minimum() -> None:
    cfg = _open()
    cfg = replace(cfg, max_units={**cfg.max_units, OPT: 10.0},
                  min_units={**cfg.min_units, OPT: 3})  # fmt: skip
    # lot 1: density 20 -> option max 10 binds; a scaled max would give 11
    # lot 2: 0.13 acre x 20 = 2.6 -> 2 < min 3; x1.1 = 2.86 -> 2, still below
    f = _fields(2, density=20.0)
    lots = _lots([ACRE, ACRE * 0.13])
    base = fit(OPT, f, lots, PARAMS, cfg)
    plus = fit(OPT, f, lots, PARAMS, replace(cfg, capacity_scale=1.1))
    assert base.units.tolist() == plus.units.tolist() == [10, 0]
    assert base.limit.tolist() == plus.limit.tolist()
    assert LIMITS[int(base.limit[0])] == "option_max"
    # the minimum is not scaled either: 2.86 -> 2 stays below 3 (a scaled minimum
    # 3.3 would refuse 3 units); 0.16 acre x 20 = 3.2 -> 3 meets min 3 at both
    edge = _lots([ACRE * 0.16])
    one = _fields(1, density=20.0)
    assert fit(OPT, one, edge, PARAMS, cfg).units.tolist() == [3]
    assert fit(OPT, one, edge, PARAMS, replace(cfg, capacity_scale=1.1)
               ).units.tolist() == [3]  # fmt: skip


def test_scale_never_changes_the_adu() -> None:
    f = _fields(3, coverage=0.5)
    lots = _lots([4000.0, 4160.0, 30000.0])
    base = fit("adu", f, lots, PARAMS, default_settings())
    plus = fit("adu", f, lots, PARAMS, _scaled(1.1))
    assert base.units.tolist() == plus.units.tolist()
    assert base.limit.tolist() == plus.limit.tolist()


def test_scale_one_gives_the_same_bytes_as_no_scale() -> None:
    rng = np.random.default_rng(3)
    n = 500
    f = _fields(n)
    for name in UNIT_CAP_FIELDS[OPT]:
        f[name] = np.where(rng.random(n) < 0.3, np.nan, rng.integers(0, 30, n))
    f["max_density_du_per_acre"] = rng.uniform(0, 40, n)
    f["min_lot_per_unit_sqft"] = np.where(rng.random(n) < 0.5, np.nan,
                                          rng.uniform(500, 9000, n))  # fmt: skip
    f["lot_coverage_max"] = rng.uniform(0, 1, n)
    for name in STORY_FIELDS[OPT]:
        f[name] = rng.integers(1, 6, n).astype(np.float64)
    lots = _lots(rng.uniform(0, 80000, n).tolist())
    a = fit(OPT, f, lots, PARAMS, _open())
    b = fit(OPT, f, lots, PARAMS, _open(capacity_scale=1.0))
    assert a.units.tobytes() == b.units.tobytes()
    assert a.limit.tobytes() == b.limit.tobytes()
    c = fit(OPT, f, lots, PARAMS, _open(capacity_scale=1.1))
    assert (c.units >= a.units).all() and (c.units > a.units).any()


# -- runs -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(
    tmp_path_factory: pytest.TempPathFactory, class_baseline_module: Path
) -> dict[str, Path]:
    data = build_sample(tmp_path_factory.mktemp("pair-sample") / "data")
    out = tmp_path_factory.mktemp("pair-runs")
    plus = RunSettings(envelope=_scaled(1.1))
    one = RunSettings(envelope=_scaled(1.0))
    return {
        "data": data,
        "base": run_deterministic([11], SCENARIOS, out, data),
        "one": run_deterministic([11], SCENARIOS, out, data, one),
        "plus": run_deterministic([11], SCENARIOS, out, data, plus),
    }


def _run_json(run: Path) -> dict[str, Any]:
    return json.loads((run / "run.json").read_text(encoding="utf-8"))


def test_scale_one_keeps_the_run_hash_and_the_settings_block(
    runs: dict[str, Path],
) -> None:
    assert runs["one"] == runs["base"]  # same run id, the folder is reused
    assert "capacity_scale" not in _run_json(runs["base"])["settings"]["envelope"]


def test_scale_above_one_is_its_own_run_and_is_recorded(
    runs: dict[str, Path],
) -> None:
    assert runs["plus"] != runs["base"]
    assert _run_json(runs["plus"])["settings"]["envelope"]["capacity_scale"] == 1.1


def test_ungrouped_atoms_carry_their_lot_index(runs: dict[str, Path]) -> None:
    flat = am.run_atoms(runs["base"], group=False)
    grouped = am.run_atoms(runs["base"])
    assert grouped.lot is None
    assert flat.lot is not None
    total = sum(flat.lots.values())
    assert sorted(flat.lot.tolist()) == list(range(total))


def test_the_pair_matches_lot_by_lot_and_only_capacity_grows(
    runs: dict[str, Path],
) -> None:
    pair = ft.capacity_pair(runs["base"], runs["plus"])
    base, plus = pair.base, pair.plus
    assert base.size == plus.size
    for name in ("row", "county", "millage", "cls", "group", "carry", "cap"):
        assert np.array_equal(getattr(base, name), getattr(plus, name)), name
    # more capacity never drops a slot or a unit; on the sample only the +10% run
    # lifts some lots over an option's minimum
    assert not (base.valid & ~plus.valid).any()
    assert (plus.units[base.valid] >= base.units[base.valid]).all()
    assert plus.units.sum() > base.units.sum()
    assert pair.scale == 1.1
    # the ADU never changes with capacity
    assert base.adu is not None and plus.adu is not None
    assert np.array_equal(base.adu.valid, plus.adu.valid)
    assert np.array_equal(base.adu.fin, plus.adu.fin)


def test_the_floor_refuses_a_pair_whose_base_has_no_computable_option(
    runs: dict[str, Path],
) -> None:
    """The sample's base run, like Alachua before V11d, has no unit option that
    fits; the floor is never measured on missing_inputs or ADU-only atoms."""
    from test_fit_floor import neutral

    pair = ft.capacity_pair(runs["base"], runs["plus"])
    assert not pair.base.valid.any() and pair.plus.valid.any()
    counties = int(pair.base.county.max()) + 1
    target = np.ones((counties, len(hazard.CLASSES)))
    with pytest.raises(ValueError, match="no atom has a computable option"):
        ft.floor(pair.base, pair.plus, neutral(4, counties), target, 0.0)


def test_a_pair_of_two_base_runs_is_refused(runs: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match="capacity_scale"):
        ft.capacity_pair(runs["base"], runs["base"])


def test_a_pair_of_runs_on_different_inputs_is_refused(
    runs: dict[str, Path], tmp_path: Path
) -> None:
    other = run_deterministic(
        [11], ["adu-benchmark"], tmp_path, runs["data"],
        RunSettings(envelope=_scaled(1.1)),
    )  # fmt: skip
    with pytest.raises(ValueError, match="differ"):
        ft.capacity_pair(runs["base"], other)


def test_a_reordered_plus_side_is_put_back_in_base_order() -> None:
    rng = np.random.default_rng(1)
    lot = np.arange(6)
    perm = rng.permutation(6)
    assert not np.array_equal(perm, lot)
    idx = ft.lot_alignment(lot, perm)
    assert np.array_equal(perm[idx], lot)
    with pytest.raises(ValueError, match="lots"):
        ft.lot_alignment(lot, np.array([0, 1, 2, 3, 4, 4]))
