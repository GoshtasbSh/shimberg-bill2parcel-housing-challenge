# These tests check the funnel: how many parcels reach each stage from all parcels to
# feasible, with missing inputs and no estimate counted apart. Session 04 made them;
# every array is synthetic.
import numpy as np
import pytest
from b2p.funnel import STAGES, OptionStages, funnel, funnel_by_option


def stages(
    base: list[bool],
    eligible: list[bool],
    fits: list[bool],
    feasible: list[bool],
    missing: list[bool] | None = None,
    no_estimate: list[bool] | None = None,
) -> OptionStages:
    n = len(base)
    return OptionStages(
        base=np.array(base),
        eligible=np.array(eligible),
        fits=np.array(fits),
        feasible=np.array(feasible),
        missing=np.array(missing or [False] * n),
        no_estimate=np.array(no_estimate or [False] * n),
    )


def counts(result: list) -> dict[str, int]:  # type: ignore[type-arg]
    return {stage.name: stage.count for stage in result}


def test_funnel_counts_are_monotone_non_increasing() -> None:
    rng = np.random.default_rng(7)
    n = 2_000
    by_option = {
        option: OptionStages(*(rng.random((6, n)) < 0.6))
        for option in ("adu", "duplex", "small_apartments")
    }
    scope = rng.random(n) < 0.8
    chain = [s.count for s in funnel(by_option, scope)][: STAGES.index("feasible") + 1]
    assert all(a >= b for a, b in zip(chain, chain[1:], strict=False))
    assert chain[-1] > 0


def test_missing_inputs_are_counted_apart_from_feasible_and_infeasible() -> None:
    # Parcel 0 is feasible, parcel 1 fits but is not feasible, parcel 2 lacks its rent.
    option = stages(
        base=[True, True, True],
        eligible=[True, True, False],
        fits=[True, True, False],
        feasible=[True, False, False],
        missing=[False, False, True],
    )
    got = counts(funnel({"duplex": option}, np.ones(3, dtype=bool)))
    assert got["feasible"] == 1
    assert got["fits"] - got["feasible"] == 1
    assert got["missing inputs"] == 1
    assert got["eligible"] == 2


def test_funnel_stage_names_are_in_order() -> None:
    option = stages([True], [True], [True], [True])
    names = [s.name for s in funnel({"adu": option}, np.ones(1, dtype=bool))]
    assert names == [
        "all parcels",
        "in scope",
        "option base",
        "eligible",
        "fits",
        "feasible",
        "missing inputs",
        "no estimate",
    ]


def test_a_parcel_counts_once_when_several_options_reach_a_stage() -> None:
    one = stages([True], [True], [True], [True])
    got = counts(funnel({"adu": one, "duplex": one}, np.ones(1, dtype=bool)))
    assert got["feasible"] == 1


def test_parcels_outside_the_scope_reach_no_stage_after_all_parcels() -> None:
    option = stages([True, True], [True, True], [True, True], [True, True])
    got = counts(funnel({"adu": option}, np.array([True, False])))
    assert got["all parcels"] == 2
    assert got["in scope"] == 1
    assert got["feasible"] == 1


def test_a_stage_needs_every_stage_before_it_for_the_same_option() -> None:
    # Feasible without fits (inconsistent input) is not counted as feasible.
    option = stages([True], [True], [False], [True])
    got = counts(funnel({"adu": option}, np.ones(1, dtype=bool)))
    assert got["fits"] == 0
    assert got["feasible"] == 0


def test_no_estimate_is_counted_apart_and_never_feasible() -> None:
    option = stages([True], [False], [False], [False], no_estimate=[True])
    got = counts(funnel({"adu": option}, np.ones(1, dtype=bool)))
    assert got["no estimate"] == 1
    assert got["eligible"] == 0
    assert got["missing inputs"] == 0


def test_per_option_funnels_count_each_option_alone() -> None:
    adu = stages([True, True], [True, True], [True, False], [True, False])
    duplex = stages([True, False], [False, False], [False, False], [False, False])
    got = funnel_by_option({"adu": adu, "duplex": duplex}, np.ones(2, dtype=bool))
    assert counts(got["adu"])["fits"] == 1
    assert counts(got["duplex"])["option base"] == 1
    assert counts(got["duplex"])["eligible"] == 0


def test_funnel_refuses_arrays_of_another_length() -> None:
    option = stages([True], [True], [True], [True])
    with pytest.raises(ValueError, match="length"):
        funnel({"adu": option}, np.ones(2, dtype=bool))


def test_funnel_of_no_options_counts_only_all_parcels_and_scope() -> None:
    got = counts(funnel({}, np.array([True, False, True])))
    assert got["all parcels"] == 3
    assert got["in scope"] == 2
    assert got["option base"] == 0
