"""Tests of the near-tie coverage rules of the run comparator (b2p.numprint) that
session V09 tightened (V04 comparator LOWs L1 to L3): a `today` block is today's side,
identity keys of a tied row compare exactly, and a tie covers the numbers of its own
scenario and county. Session V09 made them; every run and number is synthetic."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from b2p import numprint
from b2p.runs import DETERMINISTIC, run_simulation
from synth_store import build_sample, write_illustrative_assumptions

SCENARIO = "fees-benchmark"
OTHER = "adu-benchmark"
COUNTY = "12001"


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data = build_sample(tmp_path_factory.mktemp("ties-sample") / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    return run_simulation(
        [11],
        [SCENARIO, OTHER],
        tmp_path_factory.mktemp("ties-sim"),
        draws=32,
        seed=7,
        data=data,
        assumptions=a,
    )


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def pair(sim: Path, tmp_path: Path, side: str = "bill") -> tuple[Path, Path]:
    """Copy the run twice and list one near tie of SCENARIO (bill side) or of the
    shared today side in COUNTY in both manifests."""
    out = []
    for name in ("a", "b"):
        folder = tmp_path / name
        shutil.copytree(sim, folder)
        m = read_json(folder / "manifest.json")
        scenario = SCENARIO if side == "bill" else "today"
        m["near_ties"] = [
            {
                "atom": f"{scenario}/{side}/{COUNTY}/P1/adu",
                "step": "option",
                "margin": 0.0,
                "scenario": scenario,
                "county": COUNTY,
            }
        ]
        write_json(folder / "manifest.json", m)
        out.append(folder)
    return out[0], out[1]


def row_of(rows: list[dict[str, Any]], scenario: str = SCENARIO) -> dict[str, Any]:
    return next(r for r in rows if r["scenario"] == scenario)


# L1: a difference in a `today` block is today's side; a bill tie never covers it.


@pytest.mark.parametrize("name", ["state.json", "counties.json"])
def test_a_today_block_difference_in_a_bill_tied_scenario_fails(
    sim: Path, tmp_path: Path, name: str
) -> None:
    a, b = pair(sim, tmp_path)
    rows = read_json(b / name)
    row = row_of(rows)
    assert row["today"] is not None
    row["today"]["p90"] += 1000.0
    write_json(b / name, rows)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
    assert any(f"{name} $[" in line and ".today.p90" in line for line in got.failures)


def test_a_chunk_funnel_today_difference_in_a_bill_tied_scenario_fails(
    sim: Path, tmp_path: Path
) -> None:
    a, b = pair(sim, tmp_path)
    (chunk,) = list((b / DETERMINISTIC).iterdir())
    path = chunk / SCENARIO / "funnel.json"
    funnel = read_json(path)
    funnel["today"]["all"][0]["count"] += 1000
    write_json(path, funnel)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
    assert any("$.today.all[0].count" in line for line in got.failures)


def test_a_today_tie_still_covers_a_today_block(sim: Path, tmp_path: Path) -> None:
    a, b = pair(sim, tmp_path, side="today")
    rows = read_json(b / "counties.json")
    row_of(rows)["today"]["p90"] += 1000.0
    write_json(b / "counties.json", rows)
    got = numprint.compare_runs(a, b)
    assert got.ok, got.lines()
    assert [d.column for d in got.tie_diffs][0].endswith(".today.p90")


def test_a_bill_block_difference_in_the_tied_scenario_is_a_tie(
    sim: Path, tmp_path: Path
) -> None:
    a, b = pair(sim, tmp_path)
    rows = read_json(b / "state.json")
    row_of(rows)["bill"]["p90"] += 1000.0
    write_json(b / "state.json", rows)
    got = numprint.compare_runs(a, b)
    assert got.ok, got.lines()


# L2: identity keys of a tied row are compared exactly.


@pytest.mark.parametrize(
    ("key", "value"),
    [("county_fips", "12003"), ("scenario", "renamed"), ("proxy_zoning", None)],
)
def test_an_identity_key_difference_in_a_tied_row_fails(
    sim: Path, tmp_path: Path, key: str, value: Any
) -> None:
    a, b = pair(sim, tmp_path)
    rows = read_json(b / "counties.json")
    row = row_of(rows)
    row[key] = (not row[key]) if key == "proxy_zoning" else value
    write_json(b / "counties.json", rows)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
    assert any(f".{key}" in line and "identity" in line for line in got.failures)


# L3 (accepted design, pinned): a tie covers every number of its own scenario and
# county, and the scenario totals; not another county, not another scenario.


def test_a_tie_covers_every_number_of_its_scenario_and_county(
    sim: Path, tmp_path: Path
) -> None:
    a, b = pair(sim, tmp_path)
    rows = read_json(b / "counties.json")
    row = row_of(rows)
    row["median"] += 1.0
    row["p90"] += 1.0
    row["parcels_affected"] += 1000
    write_json(b / "counties.json", rows)
    state = read_json(b / "state.json")
    row_of(state)["funnel"][3]["count"] += 1000
    write_json(b / "state.json", state)
    got = numprint.compare_runs(a, b)
    assert got.ok, got.lines()
    assert len(got.tie_diffs) == 4


def test_a_tie_does_not_cover_another_scenario(sim: Path, tmp_path: Path) -> None:
    a, b = pair(sim, tmp_path)
    rows = read_json(b / "counties.json")
    row_of(rows, OTHER)["parcels_affected"] += 1000
    write_json(b / "counties.json", rows)
    got = numprint.compare_runs(a, b)
    assert not got.ok, got.lines()
