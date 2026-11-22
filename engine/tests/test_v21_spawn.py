# These tests check b2p.io.spawn, the one way engine and API code starts a process
# (V21, lead decision after V23 found a SIGSEGV): always posix_spawn (an absolute
# executable, close_fds=False, no cwd, no preexec_fn), never fork, because a fork of a
# process that ran the engine's native libraries can crash before exec on macOS.
# Session V21 made them.
import subprocess
import sys
from typing import Any

import pytest
from b2p import io


def test_spawn_resolves_the_executable_and_never_forks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []

    def fake(args: list[str], **kw: Any) -> Any:
        seen.append({"args": args, **kw})
        return subprocess.CompletedProcess(args, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake)
    io.spawn(["git", "status"], timeout=5)
    (call,) = seen
    assert call["args"][0].startswith("/") and call["args"][1:] == ["status"]
    assert call["close_fds"] is False and call["shell"] is False
    assert "cwd" not in call and "preexec_fn" not in call
    assert call["capture_output"] is True and call["timeout"] == 5


def test_spawn_refuses_a_missing_executable() -> None:
    with pytest.raises(FileNotFoundError, match="no-such-tool"):
        io.spawn(["no-such-tool-v21"], timeout=5)


def test_spawn_runs_a_real_child_with_input_env_and_check() -> None:
    done = io.spawn([sys.executable, "-I", "-c", "import sys, os; "
                     "sys.stdout.write(sys.stdin.read() + os.environ['V21_X'])"],
                    input=b"in-", env={"V21_X": "env"}, timeout=60)  # fmt: skip
    assert done.returncode == 0 and done.stdout == b"in-env"
    with pytest.raises(subprocess.CalledProcessError):
        io.spawn([sys.executable, "-I", "-c", "raise SystemExit(3)"], timeout=60,
                 check=True)  # fmt: skip
