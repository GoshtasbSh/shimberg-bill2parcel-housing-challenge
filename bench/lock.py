"""This module is the bench hand-off lock, so one session at a time measures.

Session V02 made it. The lock is a folder made atomically with mkdir in
Shimberg_Competition/worktrees/.bench.lock (or B2P_BENCH_LOCK), holding an owner file.
A lock whose owner process is gone is never removed here: the team lead decides.
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType

REPO = Path(__file__).resolve().parents[1]


class StaleLock(RuntimeError):
    """The lock folder exists but its owner process has exited."""


class LockTimeout(RuntimeError):
    """The lock stayed held by a live process longer than the timeout."""


def lock_path() -> Path:
    """Return B2P_BENCH_LOCK, else <competition root>/worktrees/.bench.lock.

    The competition root is the folder above the main repo, found through the main .git
    folder (git rev-parse --git-common-dir), so every worktree shares one lock.
    """
    env = os.environ.get("B2P_BENCH_LOCK")
    if env:
        return Path(env)
    out = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],  # noqa: S607
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    common = Path(out)
    if not common.is_absolute():
        common = REPO / common
    return common.resolve().parent.parent / "worktrees" / ".bench.lock"


def _alive(pid: int) -> bool:
    """Return True when a process with this pid exists on this machine."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _owner(path: Path) -> dict[str, object] | None:
    """Return the owner record, or None while it is not written yet or unreadable."""
    try:
        data = json.loads((path / "owner").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class BenchLock:
    """Hold the bench lock for a with block; wait while a live session holds it."""

    def __init__(
        self,
        path: Path,
        session: str,
        poll: float = 2.0,
        timeout: float | None = None,
        command: str = "bench",
    ) -> None:
        self.path = path
        self.session = session
        self.poll = poll
        self.timeout = timeout
        self.command = command
        self.held = False

    def acquire(self) -> None:
        """Make the lock folder; poll while a live owner holds it."""
        start = time.monotonic()
        said = ""
        missing_since: float | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                os.mkdir(self.path)
            except FileExistsError:
                pass
            else:
                self.held = True
                owner = {
                    "session": self.session,
                    "pid": os.getpid(),
                    "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                    "command": self.command,
                }
                (self.path / "owner").write_text(json.dumps(owner), encoding="utf-8")
                return
            owner_rec = _owner(self.path)
            if owner_rec is None:
                # The holder may be between mkdir and writing owner; after 10 s of no
                # owner file it is treated as stale (10 s is an estimate: V02 choice).
                missing_since = missing_since or time.monotonic()
                if time.monotonic() - missing_since > 10:
                    raise StaleLock(
                        f"bench lock {self.path} has no owner file: "
                        "ask the team lead before removing"
                    )
                msg = "waiting for bench lock (owner not written yet)"
            else:
                missing_since = None
                raw_pid = owner_rec.get("pid", 0)
                try:
                    pid = int(raw_pid) if isinstance(raw_pid, int | str) else 0
                except ValueError:
                    raise StaleLock(
                        f"bench lock {self.path} owner pid {raw_pid!r} is not a "
                        "number: ask the team lead before removing"
                    ) from None
                if not _alive(pid):
                    raise StaleLock(
                        f"stale bench lock (pid {pid} dead): "
                        "ask the team lead before removing"
                    )
                msg = (
                    f"waiting for bench lock held by {owner_rec.get('session', '?')} "
                    f"pid {pid}"
                )
            if msg != said:
                print(msg, file=sys.stderr, flush=True)
                said = msg
            if self.timeout is not None and time.monotonic() - start > self.timeout:
                raise LockTimeout(
                    f"bench lock {self.path} still held after {self.timeout} s"
                )
            time.sleep(self.poll)

    def release(self) -> None:
        """Remove the lock folder if this object holds it."""
        if not self.held:
            return
        self.held = False
        try:
            (self.path / "owner").unlink(missing_ok=True)
            self.path.rmdir()
        except OSError as exc:
            print(f"bench lock: could not remove {self.path}: {exc}", file=sys.stderr)

    def __enter__(self) -> "BenchLock":
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
