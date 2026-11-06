# These tests check that a run records the lock_sha its store was built from (ARCH-3):
# None on legacy data, the data/current generation after b2p data adopt, and that a
# run on adopted data still reproduces. The data is the synthetic sample store.
# Session V03 made them.
import json
from pathlib import Path

import pytest
from b2p.datalock import adopt, pinned, store_lock_sha
from b2p.pipeline import run_deterministic
from b2p.runs import reproduce, run_simulation
from b2p.store import build_store
from synth import copy_real_layers
from synth_store import build_sample, write_illustrative_assumptions


def simulate(out: Path, data: Path, assumptions: Path) -> Path:
    return run_simulation(
        [11],
        ["fees-benchmark"],
        out,
        draws=64,
        seed=7,
        metric="permits_authorized",
        data=data,
        assumptions=assumptions,
    )


def test_runs_record_none_on_legacy_data_and_the_pinned_lock_after_adopt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = build_sample(tmp_path / "data")
    assumptions = write_illustrative_assumptions(data / "illustrative.yaml")
    assert store_lock_sha(data) is None
    legacy = simulate(tmp_path / "runs", data, assumptions)
    manifest = json.loads((legacy / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["lock_sha"] is None
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    assert "parcels-fgio" in adopt(data, layers)
    build_store(data)
    sha = pinned(data).lock_sha
    assert sha is not None
    assert store_lock_sha(data) == sha
    det = run_deterministic([11], ["fees-benchmark"], tmp_path / "det", data)
    assert json.loads((det / "run.json").read_text())["lock_sha"] == sha
    run = simulate(tmp_path / "runs", data, assumptions)
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["lock_sha"] == sha
    assert reproduce(run, data).matches
