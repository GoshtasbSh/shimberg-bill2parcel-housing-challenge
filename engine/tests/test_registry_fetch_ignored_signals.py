# These tests check that b2p data fetch --all keeps a signal its caller ignores
# ignored in every fetch process too. `nohup b2p data fetch --all &` ignores SIGHUP,
# and a job started with `&` from a script ignores SIGINT; when the terminal hangs
# up or Ctrl-C reaches such a job, the fetch goes on and every layer is swapped in,
# as it does with one worker. Session 03 made them after a review found each fetch
# process threw its layer away instead; every layer is synthetic.
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from synth import layer_path
from test_registry_fetch_stop import LAYERS, signals, started, wait_until

__all__ = ["signals"]  # the fixture, imported for the tests below

# Ignores one signal before fetch_all starts, as nohup or a background job does.
RUNNER = """
import signal
import sys
from pathlib import Path
from b2p.registry import fetch_all

if __name__ == "__main__":  # spawned fetch processes import this file again
    signal.signal(getattr(signal, sys.argv[3]), signal.SIG_IGN)
    for state in fetch_all(layers=Path(sys.argv[1]), workers=int(sys.argv[2])):
        print(state.id, state.status, state.problem, flush=True)
"""


@pytest.mark.parametrize("name", ["SIGHUP", "SIGINT"])
@pytest.mark.parametrize("workers", [3, 1])
def test_a_signal_the_caller_ignores_stops_no_fetch_process(
    tmp_path: Path, signals: Path, name: str, workers: int
) -> None:
    script = tmp_path / "runner.py"
    script.write_text(RUNNER, encoding="utf-8")
    command = [sys.executable, str(script), str(tmp_path / "layers"), str(workers)]
    proc = subprocess.Popen(  # noqa: S603 - this interpreter and a test script
        [*command, name],
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_until(lambda: len(started(signals)) == workers)
        os.killpg(proc.pid, getattr(signal, name))  # the hang-up or Ctrl-C
        time.sleep(0.5)  # a fetch process that stopped on it would be gone by now
        (signals / "go").touch()
        out, _ = proc.communicate(timeout=60)
    finally:
        (signals / "go").touch()
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0
    lines = sorted(out.decode().splitlines())
    assert lines == [f"{layer} connected None" for layer in LAYERS]
    assert all(layer_path(tmp_path / "data", layer).is_dir() for layer in LAYERS)
