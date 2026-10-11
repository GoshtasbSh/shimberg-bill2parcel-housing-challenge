# These tests check the simulation run folder and reproduce on the clearly synthetic
# store sample: the five files, the footer, identical bytes for the same seed, and that
# reproduce fails naming a changed input. Session 05 made them; every number is
# illustrative (a test-only assumption copy with a lower hard cost, ruling R3).
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
from b2p import runs
from b2p.manifests import footer_line, load_run_manifest
from b2p.runs import ReproduceError, reproduce, run_simulation
from synth_store import (
    ILLUSTRATIVE_CHANGES,
    build_sample,
    write_illustrative_assumptions,
)

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ["fees-benchmark"]
RESULTS = ("state.json", "counties.json", "funnel.json")
FIVE = ("manifest.json", "state.json", "counties.json", "funnel.json", "run.log")
DRAWS = 64


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("sample") / "data")


@pytest.fixture(scope="module")
def assumptions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("assumptions")
    return write_illustrative_assumptions(folder / "illustrative.yaml")


def simulate_run(
    out: Path, data: Path, assumptions: Path, seed: int = 7, **kw: object
) -> Path:
    return run_simulation(
        [11],
        kw.pop("scenarios", SCENARIOS),  # type: ignore[arg-type]
        out,
        draws=DRAWS,
        seed=seed,
        metric="permits_authorized",
        data=data,
        assumptions=assumptions,
        **kw,  # type: ignore[arg-type]
    )


@pytest.fixture(scope="module")
def run(
    data: Path, assumptions: Path, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    return simulate_run(tmp_path_factory.mktemp("runs"), data, assumptions)


def files_of(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_run_folder_has_the_five_files(run: Path) -> None:
    assert all((run / name).is_file() for name in FIVE)


def test_manifest_footer_line_contains_the_run_id(run: Path) -> None:
    manifest = load_run_manifest(run / "manifest.json")
    line = footer_line(manifest)
    assert manifest.run_id == run.name
    assert f"run {run.name}" in line
    last = (run / "run.log").read_text(encoding="utf-8").splitlines()[-1]
    assert last == line


def test_two_runs_with_the_same_seed_give_identical_result_bytes(
    run: Path, data: Path, assumptions: Path, tmp_path: Path
) -> None:
    again = simulate_run(tmp_path, data, assumptions)
    for name in RESULTS:
        assert (again / name).read_bytes() == (run / name).read_bytes(), name


def test_different_seed_gives_different_results(
    run: Path, data: Path, assumptions: Path, tmp_path: Path
) -> None:
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    assert state[0]["p90"] > state[0]["p10"]  # the illustrative copy has a range
    other = simulate_run(tmp_path, data, assumptions, seed=8)
    assert (other / "state.json").read_bytes() != (run / "state.json").read_bytes()


def test_reproduce_on_the_sample_passes(run: Path, data: Path) -> None:
    report = reproduce(run / "manifest.json", data)
    assert report.matches
    assert report.mismatched == []
    assert set(RESULTS) <= set(report.compared)


def test_reproduce_of_a_two_county_chunk_matches_four_times_in_a_row(
    data: Path, tmp_path: Path
) -> None:
    # The synthetic store has no ceiling for county 12, so this copy turns it off.
    own = write_illustrative_assumptions(
        tmp_path / "own.yaml",
        {**ILLUSTRATIVE_CHANGES, "demand_ceiling_enabled": False},
    )
    folder = run_simulation(
        [11, 12],
        ["adu-benchmark", "fees-benchmark"],
        tmp_path / "runs",
        draws=DRAWS,
        seed=7,
        data=data,
        chunk=2,
        assumptions=own,
    )
    for _ in range(4):
        report = reproduce(folder / "manifest.json", data)
        assert report.mismatched == []
        assert report.matches


def test_reproduce_after_changing_one_assumption_value_fails_naming_the_input(
    data: Path, tmp_path: Path
) -> None:
    own = write_illustrative_assumptions(tmp_path / "own.yaml")
    folder = simulate_run(tmp_path / "runs", data, own)
    write_illustrative_assumptions(own, {"hard_cost_per_sqft": 101})
    with pytest.raises(ReproduceError) as caught:
        reproduce(folder / "manifest.json", data)
    assert str(own) in str(caught.value)
    assert "hard_cost_per_sqft" in str(caught.value)


def test_reproduce_after_editing_a_rules_file_fails_naming_it(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    rules = tmp_path / "fees-copy.yaml"
    shutil.copyfile(ROOT / "rules" / "fees-benchmark.yaml", rules)
    folder = simulate_run(tmp_path / "runs", data, assumptions, scenarios=[str(rules)])
    rules.write_text(rules.read_text(encoding="utf-8") + "# edited\n", "utf-8")
    with pytest.raises(ReproduceError, match="fees-copy.yaml"):
        reproduce(folder / "manifest.json", data)


def test_reproduce_never_overwrites_the_original_run(run: Path, data: Path) -> None:
    before = files_of(run.parent)
    reproduce(run / "manifest.json", data)
    assert files_of(run.parent) == before


def test_existing_run_folder_is_refused(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = dt.datetime(2026, 10, 11, 12, 0, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(runs, "_now", lambda: fixed)
    first = simulate_run(tmp_path, data, assumptions)
    before = files_of(first)
    with pytest.raises(ValueError, match="already exists"):
        simulate_run(tmp_path, data, assumptions)
    assert files_of(first) == before
    assert [p.name for p in tmp_path.iterdir()] == [first.name]


def test_hostile_out_path_is_refused(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    hostile = tmp_path / "runs" / ".." / ".." / "escaped"
    with pytest.raises(ValueError, match=r"\.\."):
        simulate_run(hostile, data, assumptions)
    assert not (tmp_path.parent / "escaped").exists()
    assert not (tmp_path / "runs").exists()


def test_two_county_chunks_give_the_same_results_as_one(
    data: Path, tmp_path: Path
) -> None:
    # Counties 11 and 12 one per chunk or together in one chunk: same result bytes.
    own = write_illustrative_assumptions(
        tmp_path / "own.yaml",
        {**ILLUSTRATIVE_CHANGES, "demand_ceiling_enabled": False},
    )
    folders = {
        size: run_simulation(
            [11, 12],
            ["adu-benchmark", "fees-benchmark"],
            tmp_path / f"runs-{size}",
            draws=DRAWS,
            seed=7,
            data=data,
            chunk=size,
            assumptions=own,
        )
        for size in (1, 2)
    }
    chunks = {
        size: [
            i.key
            for i in load_run_manifest(folders[size] / "manifest.json").inputs
            if i.role == "parcels"
        ]
        for size in (1, 2)
    }
    assert chunks == {1: ["11", "12"], 2: ["11,12"]}
    state = json.loads((folders[2] / "state.json").read_text(encoding="utf-8"))
    assert any(row["p90"] > 0 for row in state)  # the comparison is not all zeros
    for name in RESULTS:
        one, two = (folders[s] / name for s in (1, 2))
        assert one.read_bytes() == two.read_bytes(), name
