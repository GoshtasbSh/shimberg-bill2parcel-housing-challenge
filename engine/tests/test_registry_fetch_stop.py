# These tests check that b2p data fetch --all stops when asked: Ctrl-C starts no queued
# layer and swaps nothing in, a fetch process whose parent dies stops before it swaps
# anything in, a swap in progress finishes first, and two fetches of one layer never
# run at once. Session 03 made them after a review; every layer is synthetic.
import _thread
import fcntl
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest
from b2p import registry
from b2p.registry import fetch_all, fetch_layer
from synth import add_layer_folder, layer_manifest, layer_path

SCRIPT = """
import datetime as dt
import os
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from b2p.download import snapshot_of

SIGNALS = Path({signals!r})


def fetch(out_dir, counties=None):
    (SIGNALS / "pid-{layer}").write_text(str(os.getpid()))
    (SIGNALS / "started-{layer}").touch()
    end = time.monotonic() + 60
    while not (SIGNALS / "go").exists() and time.monotonic() < end:
        time.sleep(0.01)
    (out_dir / "work.txt").write_text("half done")
    pq.write_table(pa.table({{"layer": ["{layer}"]}}), out_dir / "{layer}.parquet")
    return snapshot_of(out_dir, dt.date(2026, 1, 2))
"""

# Runs fetch_all in a process of its own, so the test can signal or kill it. It takes
# SIGINT as a terminal's foreground command does, even when pytest runs as a background
# job that ignores it (test_registry_fetch_ignored_signals covers that case).
RUNNER = """
import signal
import sys
from pathlib import Path
from b2p.registry import fetch_all

if __name__ == "__main__":  # spawned fetch processes import this file again
    signal.signal(signal.SIGINT, signal.default_int_handler)
    fetch_all(layers=Path(sys.argv[1]), workers=int(sys.argv[2]))
"""

LAYERS = [f"syn-{i}" for i in range(6)]


@pytest.fixture
def signals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(tmp_path / "layers"))
    folder = tmp_path / "signals"
    folder.mkdir()
    for layer in LAYERS:
        add_layer_folder(tmp_path / "layers", layer_manifest(layer))
        text = SCRIPT.format(signals=str(folder), layer=layer)
        (tmp_path / "layers" / layer / "fetch.py").write_text(text, encoding="utf-8")
    return folder


def wait_until(check: object, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while not check():  # type: ignore[operator]
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def started(signals: Path) -> list[str]:
    return sorted(p.name.removeprefix("started-") for p in signals.glob("started-*"))


def gone(pid: int) -> bool:
    """True when the process has ended; a zombie not yet reaped counts as ended."""
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def child_pids(signals: Path) -> list[int]:
    return [int(p.read_text()) for p in signals.glob("pid-*")]


def nothing_swapped_in(data: Path, layers: Path) -> bool:
    swapped = [i for i in LAYERS if layer_path(data, i).exists()]
    fetched = [
        i for i in LAYERS if "connected" in (layers / i / "manifest.yaml").read_text()
    ]
    left = (
        [p for p in (data / "tmp").glob("*") if p.is_dir()]
        if (data / "tmp").exists()
        else []
    )
    assert (swapped, fetched, left) == ([], [], [])
    return True


@pytest.fixture
def ctrl_c() -> Iterator[None]:
    """Take SIGINT as KeyboardInterrupt here, as a terminal's foreground command does,
    even when pytest runs as a background job that ignores it."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


@pytest.mark.usefixtures("ctrl_c")
def test_ctrl_c_starts_no_queued_layer_and_swaps_nothing_in(
    tmp_path: Path, signals: Path
) -> None:
    def interrupt() -> None:
        wait_until(lambda: len(started(signals)) == 2)
        _thread.interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()
    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        fetch_all(layers=tmp_path / "layers", workers=2)
    assert time.monotonic() - began < 15
    (signals / "go").touch()  # a fetch still running would now swap its data in
    time.sleep(1)
    assert started(signals) == ["syn-0", "syn-1"]
    assert all(gone(pid) for pid in child_pids(signals))
    assert nothing_swapped_in(tmp_path / "data", tmp_path / "layers")


def runner(tmp_path: Path, workers: int) -> subprocess.Popen[bytes]:
    script = tmp_path / "runner.py"
    script.write_text(RUNNER, encoding="utf-8")
    command = [sys.executable, str(script), str(tmp_path / "layers"), str(workers)]
    return subprocess.Popen(  # noqa: S603 - this interpreter and a test script
        command, start_new_session=True, stderr=subprocess.DEVNULL
    )


@pytest.mark.parametrize("sig", [signal.SIGKILL, signal.SIGTERM])
def test_fetch_processes_stop_without_swapping_when_their_parent_dies(
    tmp_path: Path, signals: Path, sig: signal.Signals
) -> None:
    proc = runner(tmp_path, workers=3)
    try:
        wait_until(lambda: len(started(signals)) == 3)
        proc.send_signal(sig)  # the parent alone, as a supervisor or kill <pid> does
        proc.wait(10)
        wait_until(lambda: all(gone(pid) for pid in child_pids(signals)), 10)
    finally:
        (signals / "go").touch()
        if proc.poll() is None:
            proc.kill()
    time.sleep(1)
    assert nothing_swapped_in(tmp_path / "data", tmp_path / "layers")


def test_ctrl_c_in_a_terminal_stops_every_fetch_process(
    tmp_path: Path, signals: Path
) -> None:
    proc = runner(tmp_path, workers=3)
    try:
        wait_until(lambda: len(started(signals)) == 3)
        os.killpg(proc.pid, signal.SIGINT)  # a terminal sends it to the whole group
        assert proc.wait(15) != 0
        wait_until(lambda: all(gone(pid) for pid in child_pids(signals)), 10)
    finally:
        (signals / "go").touch()
        if proc.poll() is None:
            proc.kill()
    time.sleep(1)
    assert started(signals) == ["syn-0", "syn-1", "syn-2"]
    assert nothing_swapped_in(tmp_path / "data", tmp_path / "layers")


def test_a_stopped_fetch_swaps_nothing_in_after_its_data_is_ready(
    tmp_path: Path, signals: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (signals / "go").touch()
    monkeypatch.setattr(registry, "_ABANDONED", threading.Event())
    registry._ABANDONED.set()
    with pytest.raises(registry.FetchStopped):
        fetch_layer("syn-0", None, tmp_path / "layers")
    assert nothing_swapped_in(tmp_path / "data", tmp_path / "layers")


def test_a_swap_in_progress_finishes_before_the_fetch_process_stops(
    tmp_path: Path, signals: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stop waits on the commit lock, so data and manifest change together."""
    (signals / "go").touch()
    commit = threading.Lock()
    monkeypatch.setattr(registry, "_COMMIT", commit)
    # Session V03: the commit is datalock.commit_fetch (object, lock, gen, pointer).
    real_commit = registry.commit_fetch
    stopped = threading.Event()

    def slow_commit(*args: Any, **kwargs: Any) -> Any:
        threading.Thread(target=lambda: (commit.acquire(), stopped.set())).start()
        time.sleep(0.3)
        assert not stopped.is_set()
        return real_commit(*args, **kwargs)

    monkeypatch.setattr(registry, "commit_fetch", slow_commit)
    state = fetch_layer("syn-0", None, tmp_path / "layers")
    assert state.status == "connected"
    wait_until(stopped.is_set, 5)
    commit.release()


def test_a_second_fetch_of_a_layer_being_fetched_is_refused(
    tmp_path: Path, signals: Path
) -> None:
    (signals / "go").touch()
    fd = os.open(tmp_path / "layers" / "syn-0", os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ValueError, match="another fetch of syn-0 is running"):
            fetch_layer("syn-0", None, tmp_path / "layers")
    finally:
        os.close(fd)
    assert fetch_layer("syn-0", None, tmp_path / "layers").status == "connected"
