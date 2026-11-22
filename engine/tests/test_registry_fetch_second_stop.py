# This test checks that a second Ctrl-C during b2p data fetch --all never kills a fetch
# process in the middle of its swap and manifest write: the layer ends with its new
# data and its new manifest together. Session 03 made it after a review found the
# second Ctrl-C left new data beside the old manifest; every layer is synthetic.
import os
import signal
import time
from pathlib import Path

from synth import layer_path
from test_registry_fetch_stop import (
    child_pids,
    gone,
    runner,
    signals,
    started,
    wait_until,
)

__all__ = ["signals"]  # the fixture, imported for the test below

# Writes its data at once and makes the commit slow: the registry's commit step (run
# while the commit lock is held; Session V03 made it datalock.commit_fetch) marks that
# it began and sleeps.
SLOW_COMMIT = """
import datetime as dt
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from b2p import registry
from b2p.download import snapshot_of

SIGNALS = Path({signals!r})
real = registry.commit_fetch


def slow_commit(*args, **kwargs):
    (SIGNALS / "committing").touch()
    time.sleep(3)
    return real(*args, **kwargs)


def fetch(out_dir, counties=None):
    registry.commit_fetch = slow_commit
    (SIGNALS / "started-syn-0").touch()
    pq.write_table(pa.table({{"layer": ["syn-0"]}}), out_dir / "syn-0.parquet")
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""


def test_a_second_ctrl_c_waits_for_a_commit_in_progress(
    tmp_path: Path, signals: Path
) -> None:
    layers, data = tmp_path / "layers", tmp_path / "data"
    script = SLOW_COMMIT.format(signals=str(signals))
    (layers / "syn-0" / "fetch.py").write_text(script, encoding="utf-8")
    proc = runner(tmp_path, workers=2)
    try:
        wait_until(lambda: (signals / "committing").exists())
        wait_until(lambda: "syn-1" in started(signals))
        os.killpg(proc.pid, signal.SIGINT)  # first Ctrl-C: the commit goes on
        time.sleep(0.2)
        os.killpg(proc.pid, signal.SIGINT)  # second Ctrl-C while the commit runs
        assert proc.wait(15) != 0
        wait_until(lambda: all(gone(pid) for pid in child_pids(signals)), 10)
    finally:
        (signals / "go").touch()
        if proc.poll() is None:
            proc.kill()
    manifest = (layers / "syn-0" / "manifest.yaml").read_text(encoding="utf-8")
    assert (layer_path(data, "syn-0") / "syn-0.parquet").is_file()
    assert "status: connected" in manifest
    assert "snapshot: null" not in manifest
    assert not layer_path(data, "syn-1").exists()
    tmp = data / "tmp"
    assert not tmp.exists() or [p for p in tmp.iterdir() if p.is_dir()] == []
