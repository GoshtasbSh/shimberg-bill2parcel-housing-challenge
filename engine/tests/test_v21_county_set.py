# These tests check the statewide rules of D-2.6 (V21 WP3 part 2, lead GO 2026-11-16):
# one county set per run (a county without an estimate in any scenario is left out of
# every scenario), the fail rule (a county with no data fails the whole run, no
# partial result), and the partial stamp (excluded parcels above the share in
# partial_state_excluded_parcel_share, 5% by D-2.6, stamp every state result, which
# is then never a headline). Session V21 made them; every number is synthetic.
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import aggregate
from b2p.aggregate import CountyFlags, county_results, one_county_set, state_results
from b2p.figure import StateFigure
from b2p.simulate import Group, Simulated
from test_aggregate import FUNNEL, empty_hist, sim_of

A, B, C = "12001", "12003", "12005"
H = 5


def _flags(excluded: dict[tuple[str, str], str], parcels: dict[str, int]) -> Any:
    return {
        (c, s): CountyFlags(
            no_estimate_reason=excluded.get((c, s)), proxy_zoning=False,
            residential_parcels=parcels[c],
        )
        for c in (A, B, C)
        for s in ("s1", "s2")
    }  # fmt: skip


def _sim() -> Simulated:
    return sim_of({
        Group(c, s, side): np.full((4, H), 1.0 + i)
        for i, c in enumerate((A, B, C))
        for s in ("s1", "s2")
        for side in ("bill", "today")
    })  # fmt: skip


# --- (A) one county set per run ----------------------------------------------------


def test_a_county_without_an_estimate_in_one_scenario_is_left_out_of_every_one() -> (
    None
):
    flags = one_county_set(_flags({(B, "s2"): "exempt in s2"}, {A: 10, B: 10, C: 80}))
    assert flags[(B, "s2")].no_estimate_reason == "exempt in s2"
    assert flags[(B, "s1")].no_estimate_reason == (
        "left out of every scenario: no estimate in s2 (exempt in s2); one county "
        "set per run (D-2.6)"
    )
    assert all(flags[(c, s)].no_estimate_reason is None
               for c in (A, C) for s in ("s1", "s2"))  # fmt: skip
    sim = _sim()
    states = {r.scenario: r for r in state_results(
        sim, flags, {"s1": FUNNEL, "s2": FUNNEL}, {"s1": [], "s2": []},
        "permits_authorized")}  # fmt: skip
    for s in ("s1", "s2"):
        assert states[s].excluded_counties == [B]
        assert states[s].excluded_parcel_share == 0.1
    rows = county_results(sim, empty_hist(), flags, "permits_authorized")
    left = [r for r in rows if r.county_fips == B]
    assert left and all(r.median is None and r.no_estimate_reason for r in left)


def test_the_first_scenario_in_order_names_the_reason() -> None:
    flags = one_county_set(
        _flags({(B, "s2"): "r2", (B, "s1"): "r1"}, {A: 1, B: 1, C: 1})
    )
    assert flags[(B, "s1")].no_estimate_reason == "r1"  # its own reason stays
    assert flags[(B, "s2")].no_estimate_reason == "r2"


def test_a_run_with_every_county_estimated_is_unchanged() -> None:
    flags = _flags({}, {A: 1, B: 1, C: 1})
    assert one_county_set(flags) == flags


# --- (B) the fail rule: no partial statewide number from missing data --------------


def test_a_county_with_no_data_fails_the_whole_run(tmp_path: Path) -> None:
    from b2p.runs import run_simulation
    from synth_store import build_sample, write_illustrative_assumptions

    data = build_sample(tmp_path / "data")
    s = write_illustrative_assumptions(data / "illustrative.yaml")
    with pytest.raises(ValueError, match="no parcels for county"):
        run_simulation([11, 13], ["fees-benchmark"], tmp_path / "runs", draws=8,
                       seed=1, data=data, assumptions=s)  # fmt: skip
    published = [p for p in (tmp_path / "runs").iterdir()
                 if not p.name.startswith(".")]  # fmt: skip
    assert published == []  # no partial result is written


# --- (C) the partial stamp ---------------------------------------------------------


def _states(share: float | None, excluded_parcels: int) -> Any:
    flags = one_county_set(
        _flags(
            {(C, "s1"): "exempt"},
            {A: 100 - excluded_parcels, B: 0, C: excluded_parcels},
        )  # fmt: skip
    )
    return {r.scenario: r for r in state_results(
        _sim(), flags, {"s1": FUNNEL, "s2": FUNNEL}, {"s1": [], "s2": []},
        "permits_authorized", partial_share=share)}  # fmt: skip


def test_more_than_the_share_excluded_stamps_every_state_result_partial() -> None:
    states = _states(0.05, 6)
    for r in states.values():
        assert r.excluded_parcel_share == 0.06
        assert r.partial is True
        assert r.partial_label == (
            "partial: counties holding 6.0% of the state's residential parcels "
            "have no estimate (above 5.0%, D-2.6); not a headline"
        )


@pytest.mark.parametrize("excluded", [0, 5])
def test_at_or_below_the_share_there_is_no_stamp(excluded: int) -> None:
    for r in _states(0.05, excluded).values():
        assert r.partial is False and r.partial_label is None


def test_the_share_is_read_from_the_set_or_a_labelled_planted_default() -> None:
    from b2p.assumptions import load_assumptions

    root = Path(__file__).resolve().parents[2]
    s = load_assumptions(root / "assumptions" / "fl-2026q3.yaml")
    keys = {a.key for a in s.assumptions}
    value, label = aggregate.partial_share(s)
    if aggregate.PARTIAL_SHARE_KEY in keys:
        assert label is None
    else:
        assert value == 0.05
        assert label == aggregate.PARTIAL_SHARE_PLANTED
        assert "estimate, not registered" in label


# --- (C) a stamped state Figure is never an unstamped headline ---------------------


def _figure(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema_version": "1.0.0", "scenario": "s1", "stamp_scope": "difference",
        "side": None, "median": 1.0, "p10": 0.0, "p90": 2.0, "n_draws": 64,
        "units_basis": "homes", "band_basis": "parameter_uncertainty_only",
        "stamp": None, "source_status": "simulated", "cannot_say": ["x"],
        "run_hash": "a" * 64, "methods_ref": "b" * 64, "level": "state",
        "pooled_gate_passed": False, "coverage_tier": "not_computed",
        "estimated_counties": [A], "excluded_counties": [C],
        "excluded_parcel_share": 0.06,
    }  # fmt: skip
    return {**base, **kw}


def test_a_partial_state_figure_must_carry_the_partial_source_status() -> None:
    with pytest.raises(ValueError, match="partial"):
        StateFigure.model_validate(_figure(partial=True))
    ok = StateFigure.model_validate(_figure(partial=True, source_status="partial"))
    assert ok.partial is True
    assert StateFigure.model_validate(_figure()).partial is False
