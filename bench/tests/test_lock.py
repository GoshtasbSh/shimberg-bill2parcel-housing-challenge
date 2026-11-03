"""These tests check the bench lock: wait while held, refuse a stale lock, release.

Session V02 made them; every lock lives in tmp_path through B2P_BENCH_LOCK.
"""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from bench import cli
from bench.lock import BenchLock, LockTimeout, StaleLock, lock_path


def dead_pid() -> int:
    """Return the pid of a process that has already exited."""
    p = subprocess.Popen([sys.executable, "-c", "pass"])  # noqa: S603
    p.wait()
    return p.pid


def test_lock_path_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_BENCH_LOCK", str(tmp_path / "x.lock"))
    assert lock_path() == tmp_path / "x.lock"


def test_lock_path_default_is_competition_worktrees(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("B2P_BENCH_LOCK", raising=False)
    p = lock_path()
    assert p.name == ".bench.lock"
    assert p.parent.name == "worktrees"


def test_owner_file_written_and_lock_removed(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    with BenchLock(path, session="V02"):
        owner = json.loads((path / "owner").read_text(encoding="utf-8"))
        assert owner["session"] == "V02"
        assert owner["pid"] > 0
        assert "started_utc" in owner
    assert not path.exists()


def test_second_acquirer_waits_then_proceeds(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    held = threading.Event()

    def holder() -> None:
        with BenchLock(path, session="A"):
            held.set()
            time.sleep(0.4)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(2)
    start = time.perf_counter()
    with BenchLock(path, session="B", poll=0.05, timeout=5):
        waited = time.perf_counter() - start
    t.join()
    assert waited >= 0.3


def test_timeout_while_held(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    with (
        BenchLock(path, session="A"),
        pytest.raises(LockTimeout),
        BenchLock(path, session="B", poll=0.05, timeout=0.2),
    ):
        pass


def test_stale_lock_refused_and_kept(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    path.mkdir()
    pid = dead_pid()
    (path / "owner").write_text(json.dumps({"session": "V99", "pid": pid}), "utf-8")
    with (
        pytest.raises(StaleLock, match=f"pid {pid} dead"),
        BenchLock(path, session="B", poll=0.05, timeout=2),
    ):
        pass
    assert (path / "owner").exists()


def test_cli_stale_lock_exit_3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "b.lock"
    path.mkdir()
    (path / "owner").write_text(
        json.dumps({"session": "V9", "pid": dead_pid()}), "utf-8"
    )
    monkeypatch.setenv("B2P_BENCH_LOCK", str(path))
    assert cli.main(["run", "--cases", "none", "--lock-timeout", "1"]) == 3
    assert path.exists()


def test_lock_released_on_exception(tmp_path: Path) -> None:
    path = tmp_path / "b.lock"
    with pytest.raises(ValueError), BenchLock(path, session="A"):
        raise ValueError("boom")
    assert not path.exists()
