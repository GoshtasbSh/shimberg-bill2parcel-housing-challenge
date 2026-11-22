"""Tests of the Live Local set-aside lines on the Figures (D-1.21, D-3.10; lead
decisions 2026-11-22 after the V25 sb1730 trace): the affordability term is recorded
but not simulated and every Figure of the bill says "The 30-year affordability term
is not valued; the set-aside is treated as permanent.", and a county Figure says
whether the 120% AMI cap rent is at or above that county's market rent, measured by
the run per county, never asserted. Session V25 wrote them before the code; the
store is the clearly synthetic sample, every number illustrative.
"""

from pathlib import Path

import pytest
from b2p import figure
from b2p.figure import answers_from_run
from b2p.manifests import load_run_manifest
from b2p.runs import run_simulation
from synth_store import build_sample, write_illustrative_assumptions

ROOT = Path(__file__).resolve().parents[2]
BILL = "livelocal-sb1730-2025"
TERM = (
    "The 30-year affordability term is not valued; the set-aside is treated as "
    "permanent."
)


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("setaside-lines")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    return run_simulation(
        [11, 12], [BILL], base / "runs", draws=16, seed=7,
        metric="permits_authorized", data=data, assumptions=a,
    )  # fmt: skip


def test_the_term_is_recorded_not_simulated_and_named_on_every_figure(
    run: Path,
) -> None:
    m = load_run_manifest(run / "manifest.json")
    rules = m.rules_simulated[BILL]  # type: ignore[index]
    assert rules.term_years == 30.0
    recorded = {r.id for r in rules.not_simulated}
    assert {"d005", "d006"} <= recorded, "the term is recorded, not simulated (A2-2)"
    assert figure.term_line(30.0) == TERM
    for fig in answers_from_run(run).figures:
        if fig.root.scenario == BILL:
            assert TERM in fig.root.cannot_say


def test_each_county_figure_says_whether_the_cap_rent_lowers_rent(run: Path) -> None:
    m = load_run_manifest(run / "manifest.json")
    rent = m.set_aside_rent[BILL]  # type: ignore[index]
    assert rent, "the run measures the cap against market rent per county"
    for fips, r in rent.items():
        assert r.parcels > 0 and 0 <= r.cap_below_market <= r.parcels, (fips, r)
    state_line = figure.state_set_aside_rent_line(rent)
    for fig in answers_from_run(run).figures:
        f = fig.root
        if f.scenario == BILL and getattr(f, "level", None) == "state":
            assert state_line in f.cannot_say
        if f.scenario != BILL or getattr(f, "level", None) != "county":
            continue
        r = rent.get(f.county_fips)
        if r is None:
            continue
        want = figure.set_aside_rent_line(r.parcels, r.cap_below_market)
        assert want in f.cannot_say, (f.county_fips, f.cannot_say)


def test_the_cap_rent_line_words() -> None:
    assert figure.set_aside_rent_line(10, 0) == (
        "The 120% AMI cap rent is at or above this county's market rent, so the "
        "set-aside does not lower rent here."
    )
    assert figure.set_aside_rent_line(10, 10) == (
        "The 120% AMI cap rent is below market rent on all set-aside parcels here, "
        "so the set-aside lowers their rent."
    )
    assert figure.set_aside_rent_line(4, 1) == (
        "The 120% AMI cap rent is below market rent on 1 of 4 set-aside parcels "
        "here; on the rest it does not lower rent."
    )


ALACHUA_FAR = (
    "The Live Local floor-area-ratio floor is not modelled. Gainesville and "
    "unincorporated Alachua County zoning set no floor-area ratio (intensity is by "
    "density and height, both modelled); a few smaller cities set one, and it is not "
    "in the model."
)


def test_the_far_floor_line_is_specific_where_researched_and_plain_elsewhere(
    run: Path,
) -> None:
    """Lead FAR decision (2026-11-22): the FAR floor is not wired; a Figure of a bill
    with a recorded floor_area_ratio rule says so, in the researched words for
    Alachua (V25 report, FAR research) and in plain words elsewhere."""
    assert figure.far_line(["12001"]) == ALACHUA_FAR
    other = figure.far_line(["12003"])
    assert other.startswith("The Live Local floor-area-ratio floor is not modelled.")
    assert "Gainesville" not in other
    assert figure.far_line(["12001", "12003"]) == other
    seen = 0
    for fig in answers_from_run(run).figures:
        f = fig.root
        if f.scenario != BILL:
            continue
        level = getattr(f, "level", None)
        if level == "county":
            assert figure.far_line([f.county_fips]) in f.cannot_say
            seen += 1
        elif level == "state":
            assert other in f.cannot_say, "a two-county state Figure: plain words"
            seen += 1
    assert seen >= 3
