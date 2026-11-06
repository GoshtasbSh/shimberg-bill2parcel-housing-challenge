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


def _exclusive_free(data: Path) -> bool:
    """Return True when a fetch, adopt or gc could take the generation lock now."""
    import fcntl
    import os

    fd = os.open(data / ".gen.lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
    return True


def test_build_store_holds_the_shared_gen_lock_only_while_it_pins_and_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review round 4, F5: between the last data/current check and the store swap a
    # fetch plus gc could delete the generation the new store names. build_store now
    # holds the generation lock shared there (gc and fetch take it exclusive), and
    # not during the long source build, so a fetch is not held up by it.
    from b2p import store

    data = build_sample(tmp_path / "data")
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    adopt(data, layers)
    seen: dict[str, bool] = {}
    real_build, real_write = store._build_sources, store._write_store

    def build(*args: object) -> object:
        seen["build"] = _exclusive_free(data)
        return real_build(*args)  # type: ignore[arg-type]

    def write(*args: object) -> None:
        seen["write"] = _exclusive_free(data)
        real_write(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "_build_sources", build)
    monkeypatch.setattr(store, "_write_store", write)
    build_store(data)
    assert seen == {"build": True, "write": False}
    assert _exclusive_free(data)
    assert store_lock_sha(data) == pinned(data).lock_sha


def test_build_store_rebuilds_when_its_generation_vanishes_mid_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A fetch swaps data/current and gc frees the old generation while the sources
    # are read: the read fails, and build_store starts again from the new generation.
    import os
    import shutil

    from b2p import store

    data = build_sample(tmp_path / "data")
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    adopt(data, layers)
    old = pinned(data).lock_sha
    new = "e" * 64
    real_build = store._build_sources
    calls: list[str | None] = []

    def build(root: Path, pin: object) -> object:
        calls.append(pin.lock_sha)  # type: ignore[attr-defined]
        if len(calls) == 1:
            shutil.copytree(data / "gen" / old, data / "gen" / new, symlinks=True)
            (data / "current.new").symlink_to(f"gen/{new}")
            os.replace(data / "current.new", data / "current")
            raise FileNotFoundError("the old generation was freed mid-build")
        return real_build(root, pin)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "_build_sources", build)
    build_store(data)
    assert calls == [old, new]
    assert store_lock_sha(data) == new
