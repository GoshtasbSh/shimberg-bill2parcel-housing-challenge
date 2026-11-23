"""Runs the README's checker walkthrough (api/tests/walkthrough.sh) end to end against a
freshly seeded synthetic sample server, so the script a judge is told to run cannot
drift from the API again (fresh e2e F2, lead 2026-11-22: step 10 failed on the
paired-draw diff rule). Session V30 made it; the sample is synthetic, never real, and no
call leaves the machine (step 17 routes its model call to a local stub). Every child
starts with posix_spawn (ARCH-16: the API tests refuse fork)."""

import os
import shutil
import signal
import socket
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "api" / "tests" / "walkthrough.sh"
UNSET = (
    "B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL", "B2P_DATA_DIR",
    "B2P_LAYERS_DIR", "B2P_WORKSPACE", "VIRTUAL_ENV",
)  # fmt: skip


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in UNSET}
    env["B2P_API_ENV_FILE"] = "/nonexistent"
    return env


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _spawn(argv: list[str], env: dict[str, str], out: Path) -> int:
    """Start argv in the repo with posix_spawn, stdout and stderr to out; its pid."""
    actions = [
        (
            os.POSIX_SPAWN_OPEN,
            1,
            str(out),
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600,
        ),
        (os.POSIX_SPAWN_DUP2, 1, 2),
    ]
    full = shutil.which(argv[0]) or argv[0]
    here = os.getcwd()
    os.chdir(REPO)  # posix_spawn takes the parent's working folder
    try:
        return os.posix_spawn(full, argv, env, file_actions=actions)
    finally:
        os.chdir(here)


def _wait(pid: int, timeout: float) -> int:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            return os.waitstatus_to_exitcode(status)
        time.sleep(0.2)
    os.kill(pid, signal.SIGTERM)
    raise AssertionError(f"pid {pid} did not finish in {timeout} s")


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if shutil.which("bash") is None or shutil.which("curl") is None:
        pytest.skip("the walkthrough needs bash and curl")
    env, logs = _env(), tmp_path_factory.mktemp("walkthrough")
    py = [sys.executable, "-m", "b2p_api.app"]
    # The script works on the repo's sample workspace, as make api serves it; rebuild it
    # so every run starts from the seeded sample (as the e2e config does).
    seeded = _wait(_spawn([*py, "seed-sample", "--force"], env, logs / "seed.log"), 600)
    assert seeded == 0, (logs / "seed.log").read_text()[-2000:]
    port = _free_port()
    pid = _spawn([*py, "serve", "--port", str(port)], env, logs / "serve.log")
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                health = f"{base}/api/health"  # loopback http only
                with urllib.request.urlopen(health, timeout=2):  # noqa: S310
                    break
            except OSError:
                time.sleep(0.25)
        else:
            pytest.fail(
                "the sample API did not start: "
                + (logs / "serve.log").read_text()[-2000:]
            )
        yield base
    finally:
        os.kill(pid, signal.SIGTERM)
        _wait(pid, 30)


def test_the_readme_walkthrough_passes_every_step(server: str, tmp_path: Path) -> None:
    out = tmp_path / "walkthrough.log"
    code = _wait(_spawn(["bash", str(SCRIPT), server], _env(), out), 900)
    text = out.read_text(encoding="utf-8", errors="replace")
    assert code == 0, text[-3000:]
    assert "FAIL" not in text
    assert "== 10. a second run, then its diff against the first" in text
