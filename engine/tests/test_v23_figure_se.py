"""Tests of the chance SEs on the Figure (06-DESIGN D-3.9, D-4.7, FI-26; lead pick B
2026-11-23): every difference Figure carries se_p_gt0 and se_p_meaningful copied from
the run's RQMC replicate rows (se.json), and when a run has no replicate row for it
both are None with se_p_note saying why. Session V23 made them before the code; every
number is planted test data from the sample store."""

import json
from pathlib import Path
from typing import Any

from b2p import levers
from b2p.figure import (
    PROTOCOL,
    SE_GT0_MISMATCH,
    SE_MISMATCH,
    SE_NO_MEANINGFUL,
    SE_NO_REPLICATES,
    answers,
    answers_from_run,
    meaningful_effect,
)
from b2p.manifests import (
    CountyResult,
    RunManifest,
    SeResult,
    StateResult,
    load_run_manifest,
)
from b2p.outcome_draws import read_outcome_draws
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _fitted_paths,
    assumptions,
    data,
    planted,
    reg,
    run,
    sha,
    write,
)


def _parts(folder: Path) -> tuple[RunManifest, list[StateResult], list[CountyResult]]:
    m = load_run_manifest(folder / "manifest.json")
    state = [
        StateResult.model_validate(r)
        for r in json.loads((folder / "state.json").read_text("utf-8"))
    ]
    counties = [
        CountyResult.model_validate(r)
        for r in json.loads((folder / "counties.json").read_text("utf-8"))
    ]
    return m, state, counties


def _rows(folder: Path) -> dict[tuple[str, str | None], SeResult]:
    rows = [
        SeResult.model_validate(r)
        for r in json.loads((folder / "se.json").read_text("utf-8"))
    ]
    return {(r.scenario, r.county_fips): r for r in rows}


NUMBERS = ("mean", "se_mean", "p_gt0", "se_p_gt0", "p_meaningful", "se_p_meaningful")
NUMBERS += ("se_median", "se_p10", "se_p90")


def _difference(a: Any) -> list[Any]:
    return [f.root for f in a.figures if f.root.stamp_scope == "difference"]


def _key(f: Any) -> tuple[str, str | None]:
    return (f.scenario, f.county_fips if f.level == "county" else None)


def test_every_difference_figure_carries_the_replicate_ses_of_se_json(
    run: Path,  # noqa: F811
) -> None:
    rows = _rows(run)
    diff = _difference(answers_from_run(run))
    assert {f.level for f in diff} == {"state", "county"}
    for f in diff:
        row = rows[_key(f)]
        assert row.no_estimate_reason is None
        assert f.p_gt0 is not None
        assert f.se_p_gt0 == row.se_p_gt0
        if f.p_meaningful is None:
            assert f.se_p_meaningful is None and f.se_p_note is None
        elif row.p_meaningful is None:
            # the fixture's replicate rows carry no chance above T: that SE is pending
            assert f.se_p_meaningful is None and f.se_p_note == SE_NO_MEANINGFUL
        else:
            assert f.se_p_meaningful == row.se_p_meaningful and f.se_p_note is None


def test_the_chance_above_t_se_is_copied_when_its_row_has_the_same_chance(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    plain = {_key(f): f for f in _difference(answers_from_run(run))}
    rows = [
        r.model_copy(
            update={
                "p_meaningful": plain[(r.scenario, r.county_fips)].p_meaningful,
                "se_p_meaningful": 0.0004,
            }
        )
        for r in _rows(run).values()
        if (r.scenario, r.county_fips) in plain
    ]
    for f in _difference(
        answers(
            m,
            state,
            counties,
            read_outcome_draws(run),
            meaningful_effect(PROTOCOL),
            se=rows,
        )
    ):
        assert f.p_meaningful is not None
        assert f.se_p_meaningful == 0.0004 and f.se_p_note is None
    off = [r.model_copy(update={"p_meaningful": 0.123456}) for r in rows]
    for f in _difference(
        answers(
            m,
            state,
            counties,
            read_outcome_draws(run),
            meaningful_effect(PROTOCOL),
            se=off,
        )
    ):
        assert (
            f.se_p_gt0 is not None
            and f.se_p_meaningful is None
            and f.se_p_note == SE_MISMATCH
        )


def test_the_today_baseline_carries_no_chance_and_no_chance_se(
    run: Path,  # noqa: F811
) -> None:
    level = [
        f.root for f in answers_from_run(run).figures if f.root.stamp_scope == "level"
    ]
    assert level
    for f in level:
        assert f.se_p_gt0 is None and f.se_p_meaningful is None and f.se_p_note is None


def test_without_replicate_rows_the_ses_are_none_with_the_reason(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    for f in _difference(answers(m, state, counties, read_outcome_draws(run))):
        assert f.p_gt0 is not None
        assert f.se_p_gt0 is None and f.se_p_meaningful is None
        assert f.se_p_note == SE_NO_REPLICATES


def test_a_replicate_row_with_no_estimate_gives_its_reason(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    reason = "planted: no estimate for this county"
    rows = [
        r.model_copy(update={**dict.fromkeys(NUMBERS), "no_estimate_reason": reason})
        if r.level == "county"
        else r
        for r in _rows(run).values()
    ]
    for f in _difference(answers(m, state, counties, read_outcome_draws(run), se=rows)):
        if f.level == "county":
            assert f.se_p_gt0 is None and f.se_p_meaningful is None
            assert f.se_p_note == f"SE pending: {reason}"
        else:
            assert f.se_p_gt0 is not None and f.se_p_note is None


def test_each_se_is_copied_on_its_own_when_only_its_chance_matches(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    plain = {_key(f): f for f in _difference(answers_from_run(run))}
    rows = [
        r.model_copy(
            update={
                "p_gt0": _moved(r.p_gt0),
                "p_meaningful": plain[(r.scenario, r.county_fips)].p_meaningful,
                "se_p_meaningful": 0.02,
            }
        )
        for r in _rows(run).values()
        if (r.scenario, r.county_fips) in plain
    ]
    effect = meaningful_effect(PROTOCOL)
    for f in _difference(
        answers(m, state, counties, read_outcome_draws(run), effect, se=rows)
    ):
        assert f.se_p_gt0 is None and f.se_p_meaningful == 0.02
        assert f.se_p_note == SE_GT0_MISMATCH


def _moved(p: float | None) -> float:
    """A planted chance that differs from p by at least 0.25."""
    q = p or 0.0
    return q + 0.25 if q < 0.75 else 0.0


def test_a_replicate_row_that_does_not_match_the_figure_is_not_copied(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    rows = [
        r.model_copy(update={"p_gt0": _moved(r.p_gt0)}) for r in _rows(run).values()
    ]
    for f in _difference(answers(m, state, counties, read_outcome_draws(run), se=rows)):
        assert f.se_p_gt0 is None and f.se_p_meaningful is None
        assert f.se_p_note == SE_GT0_MISMATCH


def test_saved_lever_points_of_the_older_schema_are_made_again() -> None:
    # The point bodies carry the chance SEs: a point of an older schema is stale.
    assert levers.POINT_SCHEMA == "b2p.lever_point/4"
