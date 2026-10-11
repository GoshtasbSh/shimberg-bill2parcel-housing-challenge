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
