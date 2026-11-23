"""Tests of the Live Local set-aside lines on the Figures (D-1.21, D-3.10; lead
decisions 2026-11-22 after the V25 sb1730 trace): the affordability term is recorded
but not simulated and every Figure of the bill says "The 30-year affordability term
is not valued; the set-aside is treated as permanent.", and a county Figure says
whether the 120% AMI cap rent is at or above that county's market rent, measured by
the run per county, never asserted. Session V25 wrote them before the code; the
store is the clearly synthetic sample, every number illustrative.
"""

from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from b2p import figure
from b2p.eligibility import PREMIUM_COLUMN, RENT_COLUMNS
from b2p.figure import answers_from_run
from b2p.manifests import SetAsideRent, load_run_manifest
from b2p.pipeline import _set_aside_rent
from b2p.runs import run_simulation
from b2p.setaside import SetAside
from pydantic import ValidationError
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


def test_both_who_benefits_lines_are_on_every_live_local_figure(run: Path) -> None:
    """D-3.10 (V25 row 9, 2026-11-23): every Live Local Figure says the property-tax
    exemption is not modelled (s.196.1978(3), opened 2026-11-23) and that up to 120%
    of area median income is not low-income housing; a Figure of a bill without a
    set-aside term carries neither."""
    lines = (figure.EXEMPTION_LINE, figure.AMI_LINE)
    assert "s.196.1978(3)" in figure.EXEMPTION_LINE
    seen = 0
    for fig in answers_from_run(run).figures:
        for line in lines:
            if fig.root.scenario == BILL:
                assert fig.root.cannot_say.count(line) == 1, fig.root.scenario
            else:
                assert line not in fig.root.cannot_say, fig.root.scenario
        seen += fig.root.scenario == BILL
    assert seen, "the run has Live Local Figures"


def test_each_county_figure_says_whether_the_cap_rent_lowers_rent(run: Path) -> None:
    m = load_run_manifest(run / "manifest.json")
    rent = m.set_aside_rent[BILL]  # type: ignore[index]
    assert rent, "the run measures the cap against market rent per county"
    for fips, r in rent.items():
        assert r.parcels > 0, (fips, r)
        assert 0 <= r.cap_below_market <= r.measured <= r.parcels, (fips, r)
    # Re-check 915b61d: only 12001 has a cap-rent row (rules/livelocal-rent-cap.yaml
    # coverage 1 of 67). The synthetic 12003 has no parcel with a set-aside share, so
    # the NaN cap case is pinned on hand-built parcels below.
    assert rent["12001"].measured == rent["12001"].parcels
    state_line = figure.state_set_aside_rent_line(rent)
    seen = set()
    for fig in answers_from_run(run).figures:
        f = fig.root
        if f.scenario == BILL and getattr(f, "level", None) == "state":
            assert state_line in f.cannot_say
        if f.scenario != BILL or getattr(f, "level", None) != "county":
            continue
        r = rent.get(f.county_fips)
        if r is None:
            continue
        want = figure.set_aside_rent_line(r.parcels, r.cap_below_market, r.measured)
        assert want in f.cannot_say, (f.county_fips, f.cannot_say)
        if r.measured == 0:
            assert "NOT FOUND" in want and "at or above" not in want
        seen.add(f.county_fips)
    assert "12001" in seen


def test_the_cap_rent_line_words() -> None:
    assert figure.set_aside_rent_line(10, 0, 10) == (
        "The 120% AMI cap rent is at or above this county's market rent on every "
        "parcel with a set-aside share, so the set-aside does not lower rent here."
    )
    assert figure.set_aside_rent_line(10, 10, 10) == (
        "The 120% AMI cap rent is below market rent on every parcel with a "
        "set-aside share here, so the set-aside lowers their rent."
    )
    assert figure.set_aside_rent_line(4, 1, 4) == (
        "The 120% AMI cap rent is below market rent on 1 of 4 parcels with a "
        "set-aside share here; on the rest it does not lower rent."
    )
    assert figure.set_aside_rent_line(10, 0, 0) == (
        "The 120% AMI cap rent or market rent is NOT FOUND for this county, so "
        "whether the set-aside lowers rent here is not measured."
    )
    assert figure.set_aside_rent_line(10, 0, 6) == (
        "The 120% AMI cap rent is below market rent on 0 of 6 measured parcels with "
        "a set-aside share here; on the other 4 the cap rent or market rent is NOT "
        "FOUND, so whether the set-aside lowers their rent is not measured."
    )


def test_the_state_line_counts_only_measured_counties() -> None:
    def row(parcels: int, below: int, measured: int) -> SetAsideRent:
        return SetAsideRent(parcels=parcels, cap_below_market=below, measured=measured)

    rows = {"12001": row(5, 0, 5), "12003": row(4, 0, 0), "12005": row(3, 2, 3)}
    assert figure.state_set_aside_rent_line(rows) == (
        "The 120% AMI cap rent is at or above market rent on every measured parcel "
        "in 1 of 2 measured counties with a set-aside share, so the set-aside does "
        "not lower rent there. In 1 more county the cap rent or market rent is NOT "
        "FOUND, so it is not measured."
    )
    two = {"12003": row(4, 0, 0), "12007": row(2, 0, 0)}
    assert figure.state_set_aside_rent_line(two) == (
        "The 120% AMI cap rent or market rent is NOT FOUND in every county with a "
        "set-aside share, so whether the set-aside lowers rent is not measured."
    )
    assert "In 2 more counties" in figure.state_set_aside_rent_line(
        {**two, "12001": row(5, 0, 5)}
    )


def test_a_count_that_is_not_a_subset_is_refused() -> None:
    with pytest.raises(ValidationError):
        SetAsideRent(parcels=3, cap_below_market=0, measured=4)
    with pytest.raises(ValidationError):
        SetAsideRent(parcels=3, cap_below_market=2, measured=1)


def test_the_county_count_from_hand_built_parcels() -> None:
    """Re-check 915b61d (mutations C, C2, C3 survived): the count is pinned on hand
    built arrays. rooms is 2; the 0-bedroom cap and market are set so that reading
    the wrong bedroom count flips a case."""
    rooms = 2
    nan = float("nan")
    #       county   share  cap2   prem  market2
    rows = [("A",    0.1,   1100., 0.1,  1050.),  # cap/(1+prem) = 1000 < 1050: below
            ("A",    0.1,   1000., 0.0,  1000.),  # equal: not below (<, not <=)
            ("A",    0.1,   nan,   0.0,  1000.),  # cap NOT FOUND: not measured
            ("A",    0.1,   900.,  0.0,  nan),    # market NOT FOUND: not measured
            ("A",    0.0,   500.,  0.0,  1000.),  # no share: not counted
            ("A",    nan,   500.,  0.0,  1000.),  # NaN share: not counted
            ("B",    0.2,   1500., 0.0,  1000.),  # measured, not below
            ("C",    0.3,   nan,   0.0,  1000.)]  # fmt: skip
    n = len(rows)
    cap = np.full((n, 6), 400.0)  # 0-bedroom and other caps: below every market
    cap[:, rooms] = [r[2] for r in rows]
    cols: dict[str, list[float]] = {c: [5000.0] * n for c in RENT_COLUMNS}
    cols[RENT_COLUMNS[rooms]] = [r[4] for r in rows]
    cols[PREMIUM_COLUMN] = [r[3] for r in rows]
    got = _set_aside_rent(
        SetAside(cap=cap), np.array([r[1] for r in rows]), pa.table(cols),
        np.array([r[0] for r in rows], dtype=object), rooms,
    )  # fmt: skip
    assert got == {
        "A": {"parcels": 4, "measured": 2, "cap_below_market": 1},
        "B": {"parcels": 1, "measured": 1, "cap_below_market": 0},
        "C": {"parcels": 1, "measured": 0, "cap_below_market": 0},
    }
    no_premium = _set_aside_rent(
        SetAside(cap=cap[:1]), np.array([0.1]), pa.table(
            {**{c: [5000.0] for c in RENT_COLUMNS}, RENT_COLUMNS[rooms]: [1050.0],
             PREMIUM_COLUMN: [0.0]}
        ), np.array(["A"], dtype=object), rooms,
    )  # fmt: skip
    assert no_premium["A"]["cap_below_market"] == 0, "1100 > 1050 with no premium"


ALACHUA_FAR = (
    "The Live Local floor-area-ratio floor is not modelled. In the zoning text that "
    "could be opened (Gainesville 2017, the unincorporated Alachua County commercial "
    "table 2016) no district sets a floor-area ratio; intensity there is by density "
    "and height, both modelled. The current Gainesville text and the County's "
    "industrial and mixed-use tables are NOT FOUND, and the floor-area ratios a few "
    "smaller cities set are not in the model."
)


def test_the_far_floor_line_is_specific_where_researched_and_plain_elsewhere(
    run: Path,
) -> None:
    """Lead FAR decision (2026-11-22): the FAR floor is not wired; a Figure of a bill
    with a recorded floor_area_ratio rule says so, in the researched words for
    Alachua (V25 report, FAR research) and in plain words elsewhere."""
    assert figure.far_line(["12001"]) == ALACHUA_FAR
    assert "set no floor-area ratio" not in ALACHUA_FAR, "only what the sources show"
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


def test_a_run_recorded_before_the_measured_count_loads_and_says_not_measured(
    run: Path, tmp_path: Path
) -> None:
    """Lead (2026-11-22, after cdb2cbd): a manifest written between 0828eec and
    cdb2cbd has set_aside_rent rows without measured. It loads, and its Figures say
    the cap rent was not measured, never at or above market."""
    import json
    import shutil

    old = tmp_path / "old-run"
    shutil.copytree(run, old)
    path = old / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    for rows in raw["set_aside_rent"].values():
        for r in rows.values():
            del r["measured"]
    path.write_text(json.dumps(raw), encoding="utf-8")
    m = load_run_manifest(path)
    r = m.set_aside_rent[BILL]["12001"]  # type: ignore[index]
    assert r.measured is None
    line = figure.set_aside_rent_line(r.parcels, r.cap_below_market, r.measured)
    assert line == figure.NOT_MEASURED_RENT_LINE
    assert "not measured" in line and "at or above" not in line
    state = figure.state_set_aside_rent_line(m.set_aside_rent[BILL])  # type: ignore[index]
    assert "at or above" not in state and "not measured" in state
    for fig in answers_from_run(old).figures:
        f = fig.root
        if f.scenario == BILL:
            assert not any("cap rent is at or above" in x for x in f.cannot_say)
