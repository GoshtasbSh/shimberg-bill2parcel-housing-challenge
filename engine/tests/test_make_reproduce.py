"""Session F7 (Q1, lead decision 2026-11-22): make reproduce RUN=<id> reproduces the
named run (a run id under workspace/runs, or a run folder) and prints what b2p
reproduce verified; an unknown RUN fails with its name. Without RUN the target keeps
its old behaviour (the newest run under workspace/runs). Synthetic store only."""

import json
import os
from pathlib import Path

import pytest
from b2p.cli import main
from b2p.io import spawn
from synth_store import build_sample, write_illustrative_assumptions

REPO = Path(__file__).resolve().parents[2]


def _make(*args: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    done = spawn(
        ["make", "-s", "--no-print-directory", "-C", str(REPO), "reproduce", *args],
        timeout=300,
        env={**os.environ, **(env or {})},
    )
    return done.returncode, done.stdout.decode(), done.stderr.decode()


def test_make_reproduce_refuses_an_unknown_run() -> None:
    code, _, err = _make("RUN=no-such-run-f7")
    assert code != 0
    assert "no-such-run-f7" in err


def test_make_reproduce_run_reproduces_the_named_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = build_sample(tmp_path / "data")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    folder = data / "test-inputs"
    folder.mkdir(parents=True)
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    out = tmp_path / "runs"
    argv = ["run", "simulate", "--counties", "11", "--scenarios", "fees-benchmark"]
    argv += ["--draws", "16", "--seed", "3", "--out", str(out)]
    assert main([*argv, "--assumptions", str(assumptions)]) == 0
    (run,) = list(out.iterdir())
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    code, out_text, err = _make(f"RUN={run}", env={"B2P_DATA_DIR": str(data)})
    assert code == 0, err
    assert f"outputs match published run_hash {m['run_hash']}" in out_text
    assert "16 simulated futures, seed 3" in out_text
    assert f"reproduce: run {m['run_id']} matches (" in out_text
