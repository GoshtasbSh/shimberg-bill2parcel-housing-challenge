# These tests check the simulation run folder and reproduce on the clearly synthetic
# store sample: the five files, the footer, identical bytes for the same seed, and that
# reproduce fails naming a changed input. Session 05 made them; every number is
# illustrative (a test-only assumption copy with a lower hard cost, ruling R3).
# Test-only assumption and rules copies live in the data folder, since reproduce reads
# inputs only under the repo root or the data root (ruling R15).
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
from b2p import runs
from b2p.manifests import footer_line, load_run_manifest
from b2p.runs import ReproduceError, reproduce, run_simulation
from synth_store import (
    build_sample,
    write_illustrative_assumptions,
)

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ["fees-benchmark"]
RESULTS = ("state.json", "counties.json", "funnel.json")
FIVE = ("manifest.json", "state.json", "counties.json", "funnel.json", "run.log")
DRAWS = 64


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    """V12: runs here read the per-class test baseline (conftest)."""
    return class_baseline_module


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("sample") / "data")


@pytest.fixture(scope="module")
def assumptions(data: Path) -> Path:
    return write_illustrative_assumptions(data / "illustrative.yaml")


def in_data(data: Path, tmp_path: Path, name: str) -> Path:
    """Return a path for a test-only input file under the data root, one per test."""
    folder = data / "test-inputs" / tmp_path.name
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name


def edited_manifest(run: Path, tmp_path: Path, **changes: object) -> Path:
    """Return a copy of the run's manifest with top-level fields changed."""
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(changes)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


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


def test_result_files_hold_bill_and_today_levels(run: Path) -> None:
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    counties = json.loads((run / "counties.json").read_text(encoding="utf-8"))
    for row in [*state, *counties]:
        for side in ("bill", "today"):
            level = row[side]
            assert set(level) == {"median", "p10", "p90"}, (side, row)
            assert level["p10"] <= level["median"] <= level["p90"]


def test_reproduce_on_the_sample_passes(run: Path, data: Path) -> None:
    report = reproduce(run / "manifest.json", data)
    assert report.matches
    assert report.mismatched == []
    assert set(RESULTS) <= set(report.compared)


def test_reproduce_of_a_two_county_chunk_matches_four_times_in_a_row(
    data: Path, tmp_path: Path
) -> None:
    own = write_illustrative_assumptions(in_data(data, tmp_path, "own.yaml"))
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
    own = write_illustrative_assumptions(in_data(data, tmp_path, "own.yaml"))
    folder = simulate_run(tmp_path / "runs", data, own)
    write_illustrative_assumptions(own, {"hard_cost_per_sqft": 101})
    with pytest.raises(ReproduceError) as caught:
        reproduce(folder / "manifest.json", data)
    # Named as the manifest names it: relative to the data root (no home directory).
    assert "$B2P_DATA_DIR/" + own.relative_to(data).as_posix() in str(caught.value)
    assert "hard_cost_per_sqft" in str(caught.value)


def test_reproduce_matches_when_only_the_parcels_per_chunk_setting_changes(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Team lead L-2 (2026-11-07): the chunk size is not a run input.
    own = write_illustrative_assumptions(in_data(data, tmp_path, "own.yaml"))
    monkeypatch.setenv("B2P_PARCELS_PER_CHUNK", "8192")
    folder = simulate_run(tmp_path / "runs", data, own)
    monkeypatch.setenv("B2P_PARCELS_PER_CHUNK", "409600")
    report = reproduce(folder / "manifest.json", data)
    assert report.mismatched == []
    assert report.matches


def test_reproduce_after_editing_a_rules_file_fails_naming_it(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    rules = in_data(data, tmp_path, "fees-copy.yaml")
    shutil.copyfile(ROOT / "rules" / "fees-benchmark.yaml", rules)
    folder = simulate_run(tmp_path / "runs", data, assumptions, scenarios=[str(rules)])
    rules.write_text(rules.read_text(encoding="utf-8") + "# edited\n", "utf-8")
    with pytest.raises(ReproduceError, match="fees-copy.yaml"):
        reproduce(folder / "manifest.json", data)


def test_reproduce_never_overwrites_the_original_run(run: Path, data: Path) -> None:
    before = files_of(run.parent)
    reproduce(run / "manifest.json", data)
    assert files_of(run.parent) == before


def test_existing_run_folder_is_reused_unchanged(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # V04 (ARCH-4 FA2'): the same inputs are the same run; b2p.reuse verifies the
    # folder and returns it without writing (test_reuse covers the refusals).
    fixed = dt.datetime(2026, 10, 11, 12, 0, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(runs, "_now", lambda: fixed)
    first = simulate_run(tmp_path, data, assumptions)
    before = files_of(first)
    assert simulate_run(tmp_path, data, assumptions) == first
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
    own = write_illustrative_assumptions(in_data(data, tmp_path, "own.yaml"))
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


def test_two_county_run_with_ceiling_on_succeeds(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    # The synthetic store gives county 12 a ceiling row too, so the default
    # demand_ceiling_enabled true runs both counties.
    folder = run_simulation(
        [11, 12],
        SCENARIOS,
        tmp_path,
        draws=DRAWS,
        seed=7,
        data=data,
        assumptions=assumptions,
    )
    counties = json.loads((folder / "counties.json").read_text(encoding="utf-8"))
    assert {row["county_fips"] for row in counties} == {"12001", "12003"}


def test_manifest_holds_no_absolute_home_path(run: Path, data: Path) -> None:
    text = (run / "manifest.json").read_text(encoding="utf-8")
    log = (run / "run.log").read_text(encoding="utf-8")
    for body in (text, log):
        assert str(Path.home()) not in body
        assert str(data) not in body and str(data.resolve()) not in body
    manifest = load_run_manifest(run / "manifest.json")
    for item in manifest.inputs:
        assert not Path(item.path).is_absolute(), item


def test_reproduce_refuses_an_input_path_outside_the_allowed_roots(
    run: Path, data: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.yaml"
    shutil.copyfile(ROOT / "rules" / "fees-benchmark.yaml", outside)
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest["inputs"]:
        if item["role"] == "rules":
            item["path"] = str(outside)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ReproduceError, match="outside") as caught:
        reproduce(path, data)
    assert str(outside) in str(caught.value)


def test_reproduce_refuses_draws_above_the_maximum(
    run: Path, data: Path, tmp_path: Path
) -> None:
    path = edited_manifest(run, tmp_path, draws=100_001)
    with pytest.raises(ReproduceError, match="simulation_draws_max"):
        reproduce(path, data)


def test_run_refuses_draws_above_the_maximum(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="simulation_draws_max"):
        run_simulation(
            [11], SCENARIOS, tmp_path, draws=100_001, data=data, assumptions=assumptions
        )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("key", ["11,x", "", "11,,12", "99"])
def test_reproduce_names_a_malformed_parcels_key(
    run: Path, data: Path, tmp_path: Path, key: str
) -> None:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest["inputs"]:
        if item["role"] == "parcels":
            item["key"] = key
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ReproduceError, match="parcels") as caught:
        reproduce(path, data)
    assert repr(key) in str(caught.value)


def test_symlinked_out_folder_is_refused(
    data: Path, assumptions: Path, tmp_path: Path
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic link"):
        simulate_run(link, data, assumptions)
    assert list(real.iterdir()) == []


def _pack_dir(tmp_path: Path, name: str, rate: str | None = None) -> Path:
    """Copy states/fl.yaml into tmp_path/name, with the mortgage stamp rate edited."""
    folder = tmp_path / name
    folder.mkdir()
    text = (runs.states.STATES_DIR / "fl.yaml").read_text(encoding="utf-8")
    if rate is not None:
        old = "mortgage_stamp_rate_per_100_usd: 0.35"
        assert old in text
        text = text.replace(old, f"mortgage_stamp_rate_per_100_usd: {rate}")
    (folder / "fl.yaml").write_text(text, encoding="utf-8")
    return folder


def test_a_state_pack_edit_makes_a_new_run_and_the_same_bytes_reuse_it(
    data: Path, assumptions: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Gate round 1 (lead ruling, 2026-11-09): the active state pack's bytes are a run
    # input, so a loan-tax or deed-stamp edit never reuses a stale run.
    monkeypatch.delenv(runs.states.STATE_ENV, raising=False)
    out = tmp_path / "runs"
    monkeypatch.setattr(runs.states, "STATES_DIR", _pack_dir(tmp_path, "a"))
    first = simulate_run(out, data, assumptions)
    monkeypatch.setattr(runs.states, "STATES_DIR", _pack_dir(tmp_path, "b"))
    assert simulate_run(out, data, assumptions) == first  # same bytes: same run
    monkeypatch.setattr(runs.states, "STATES_DIR", _pack_dir(tmp_path, "c", "0.40"))
    edited = simulate_run(out, data, assumptions)
    assert edited.name != first.name
    roles = {i.role for i in load_run_manifest(edited / "manifest.json").inputs}
    assert "state_pack" in roles


# 2026-12-19 (statewide readiness): B2P_COUNTIES_PER_CHUNK is the machine's memory
# setting for the counties per chunk; the run records the size it used.


def test_the_machine_setting_gives_the_counties_per_chunk_and_the_same_results(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = write_illustrative_assumptions(in_data(data, tmp_path, "own.yaml"))

    def two_counties(out: str, **kw: int) -> Path:
        return run_simulation(
            [11, 12], ["adu-benchmark", "fees-benchmark"], tmp_path / out,
            draws=DRAWS, seed=7, data=data, assumptions=own, **kw,
        )  # fmt: skip

    together = two_counties("together", chunk=2)
    monkeypatch.setenv("B2P_COUNTIES_PER_CHUNK", "1")
    apart = two_counties("apart")
    named = two_counties("named", chunk=2)  # the caller's size wins
    monkeypatch.delenv("B2P_COUNTIES_PER_CHUNK")

    def size(folder: Path) -> object:
        manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
        return manifest["counties_per_chunk"]

    assert (size(together), size(apart), size(named)) == (2, 1, 2)
    assert named.name == together.name and apart.name != together.name
    for name in ("state.json", "counties.json"):
        assert (apart / name).read_bytes() == (together / name).read_bytes(), name
    report = reproduce(apart / "manifest.json", data)  # the setting is not needed
    assert report.mismatched == [] and report.matches


@pytest.mark.parametrize("text", ["0", "-1", "1.5", "four", "٣"])
def test_a_bad_counties_per_chunk_setting_is_refused_by_name(text: str) -> None:
    from b2p.runs import env_counties_per_chunk

    with pytest.raises(ValueError, match="B2P_COUNTIES_PER_CHUNK"):
        env_counties_per_chunk({"B2P_COUNTIES_PER_CHUNK": text})
    assert env_counties_per_chunk({"B2P_COUNTIES_PER_CHUNK": " 3 "}) == 3
    assert env_counties_per_chunk({"B2P_COUNTIES_PER_CHUNK": " "}) is None
    assert env_counties_per_chunk({}) is None
