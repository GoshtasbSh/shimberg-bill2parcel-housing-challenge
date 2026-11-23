# These tests check the b2p run simulate and b2p reproduce commands on the clearly
# synthetic store sample: the printed run folder and a non-zero exit when reproduce
# finds a mismatch. Session 05 made them; every number is illustrative (ruling R3).
import json
from pathlib import Path

import pytest
from b2p.cli import main
from synth_store import build_sample, write_illustrative_assumptions


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_sample(tmp_path_factory.mktemp("sample") / "data")


def run_cli(out: Path, data: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    # Under the data root, since reproduce reads inputs only there or in the repo.
    folder = data / "test-inputs" / out.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    return main(
        [
            "run",
            "simulate",
            "--counties",
            "11",
            "--scenarios",
            "fees-benchmark",
            "--draws",
            "16",
            "--seed",
            "3",
            "--out",
            str(out),
            "--assumptions",
            str(assumptions),
        ]
    )


def test_cli_run_simulate_prints_the_run_folder(
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "runs"
    code = run_cli(out, data, monkeypatch)
    printed = capsys.readouterr().out
    (folder,) = list(out.iterdir())
    assert code == 0
    assert f"run written to {folder}" in printed


def test_cli_reproduce_exit_code_nonzero_on_mismatch(
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "runs"
    assert run_cli(out, data, monkeypatch) == 0
    (folder,) = list(out.iterdir())
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["outputs"]["state.json"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    capsys.readouterr()
    code = main(["reproduce", str(folder)])
    err = capsys.readouterr().err
    assert code != 0
    assert "state.json" in err


def test_cli_reproduce_prints_the_three_facts_it_verifies(
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Session F7 (Q1, lead decision 2026-11-22): on a match, b2p reproduce prints what
    # it checked, the same three lines as the Reproduce page (D7, M12): the data.lock
    # sha (only when the run recorded one), the simulated futures and seed, and the
    # published run_hash the re-run's outputs match.
    out = tmp_path / "runs"
    assert run_cli(out, data, monkeypatch) == 0
    (folder,) = list(out.iterdir())
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    capsys.readouterr()
    assert main(["reproduce", str(folder)]) == 0
    lines = capsys.readouterr().out.splitlines()
    lock = [f"data.lock {m['lock_sha']} verified"] if m["lock_sha"] else []
    assert lines[: len(lock) + 2] == [
        *lock,
        f"{m['draws']:,} simulated futures, seed {m['seed']}",
        f"outputs match published run_hash {m['run_hash']}",
    ]
    assert lines[-1].startswith(f"reproduce: run {m['run_id']} matches (")
    assert not any("answers.json" in line or "draws" in line for line in lines)


def test_reproduce_compares_the_data_lock_sha(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Session F7 (Q1): "data.lock <sha> verified" is a check, not a copy: the re-run's
    # lock_sha is compared with the run's and named when it differs.
    from b2p.runs import reproduce

    out = tmp_path / "runs"
    assert run_cli(out, data, monkeypatch) == 0
    (folder,) = list(out.iterdir())
    report = reproduce(folder)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert report.matches
    # The synthetic store has no data.lock (lock_sha None): then nothing is compared
    # and the CLI prints no data.lock line.
    assert ("lock_sha" in report.compared) == (m["lock_sha"] is not None)
    assert (report.lock_sha, report.draws, report.seed, report.run_hash) == (
        m["lock_sha"],
        m["draws"],
        m["seed"],
        m["run_hash"],
    )
    m["lock_sha"] = "0" * 64
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert "lock_sha" in reproduce(folder).mismatched


def test_a_1x_run_records_the_tornado_analysis_it_computed(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Session F7 (Q2): a 1.x run computes the one-at-a-time tornado, so its manifest
    # lists the registered analysis tornado_oat at its registry version.
    from b2p.analyses import REGISTRY

    out = tmp_path / "runs"
    assert run_cli(out, data, monkeypatch) == 0
    (folder,) = list(out.iterdir())
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert m["analyses"] == [f"tornado_oat@{REGISTRY['tornado_oat'].version}"]
