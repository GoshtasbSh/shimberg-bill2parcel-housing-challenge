"""Tests for the memory cap of the API's children (ARCH-16, D-2.5).

Session V08 made them (WP3). On Linux a capped child's first lines set RLIMIT_AS; on
macOS setrlimit(RLIMIT_AS) is refused, so the child skips it and the supervisor's
watchdog sums the process group's resident memory and kills the group over the cap.
Every allocating child here is synthetic and small (hundreds of MB at most).
"""

from __future__ import annotations

import os
import sys
import time
import types
from pathlib import Path

import pytest
from b2p_api import supervisor
from b2p_api.app import JOB_RECORDS_MAX, RUN_MEM_MB, load_settings

MB = 1024 * 1024
# A leader that starts a grandchild in its group which writes (so touches) 400 MB,
# says ready and sleeps; the leader itself stays small.
GRANDCHILD_HOG = (
    "import os, sys, time\n"
    'hog = \'import sys, time\\nx = b"x" * (400 << 20)\\nprint("ready", flush=True)\\n'
    "time.sleep(60)\\n'\n"
    "pid = os.posix_spawn(sys.executable, [sys.executable, '-I', '-c', hog],"
    " {'PATH': os.environ.get('PATH', '')})\n"
    "print(pid, flush=True)\n"
    "time.sleep(60)\n"
)


def gone(pid: int, timeout_s: float = 5.0) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.01)
    return False


def test_the_memory_prelude_sets_rlimit_as_on_linux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The Linux branch on any machine: a faked platform and resource module.
    calls: list[tuple[int, tuple[int, int]]] = []
    fake = types.ModuleType("resource")
    fake.RLIMIT_AS = 9  # type: ignore[attr-defined]
    fake.RLIM_INFINITY = -1  # type: ignore[attr-defined]
    fake.getrlimit = lambda which: (-1, -1)  # type: ignore[attr-defined]
    fake.setrlimit = lambda which, pair: calls.append((which, pair))  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    exec(supervisor.mem_prelude(256), {})  # noqa: S102 (our own prelude)
    assert calls == [(9, (256 * MB, 256 * MB))]
    assert sys.excepthook.__name__ == "_b2p_memhook"


def test_the_memory_prelude_never_raises_the_inherited_hard_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []
    fake = types.ModuleType("resource")
    fake.RLIMIT_AS = 9  # type: ignore[attr-defined]
    fake.RLIM_INFINITY = -1  # type: ignore[attr-defined]
    fake.getrlimit = lambda which: (100 * MB, 100 * MB)  # type: ignore[attr-defined]
    fake.setrlimit = lambda which, pair: calls.append(pair)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    exec(supervisor.mem_prelude(256), {})  # noqa: S102 (our own prelude)
    assert calls == [(100 * MB, 100 * MB)]


def test_the_memory_prelude_does_nothing_off_linux(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = types.ModuleType("resource")
    monkeypatch.setitem(sys.modules, "resource", fake)  # any use would fail
    monkeypatch.setattr(sys, "platform", "darwin")
    hook = sys.excepthook
    exec(supervisor.mem_prelude(256), {})  # noqa: S102 (our own prelude)
    assert sys.excepthook is hook


@pytest.mark.skipif(sys.platform != "darwin", reason="the real macOS skip")
def test_a_capped_child_on_macos_skips_rlimit_as_which_macos_refuses() -> None:
    body = (
        "import resource\n"
        "print(resource.getrlimit(resource.RLIMIT_AS)[0] == resource.RLIM_INFINITY)\n"
        "try:\n"
        "    resource.setrlimit(resource.RLIMIT_AS, (1 << 33, 1 << 33))\n"
        "except ValueError:\n"
        "    print('refused')\n"
    )
    done = supervisor.run_capture(
        ["-I", "-c", supervisor.child_code(body, 256)],
        env=supervisor.child_env(),
        mem_cap_mb=256,
        timeout_s=30,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == [b"True", b"refused"]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="RLIMIT_AS is a Linux path (CI); macOS refuses setrlimit(RLIMIT_AS)",
)
def test_on_linux_a_child_past_rlimit_as_ends_over_memory() -> None:
    body = "x = b'x' * (600 << 20)\nprint('never')\n"
    with pytest.raises(supervisor.ChildOverMemory) as over:
        supervisor.run_capture(
            ["-I", "-c", supervisor.child_code(body, 256)],
            env=supervisor.child_env(),
            mem_cap_mb=256,
            timeout_s=30,
        )
    assert over.value.cap_mb == 256
    assert b"never" not in over.value.stdout


def test_group_rss_sums_a_childs_resident_memory() -> None:
    body = (
        "import time\nx = b'x' * (200 << 20)\n"
        "print('ready', flush=True)\ntime.sleep(60)\n"
    )
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(body)], env=supervisor.child_env()
    )
    try:
        assert child.stdout is not None
        assert os.read(child.stdout, 16).startswith(b"ready")
        assert supervisor.process_rss(child.pid) >= 200 * MB
        assert supervisor.group_rss(child.pgid) >= 200 * MB
        assert supervisor.process_rss(os.getpid()) > 0
    finally:
        supervisor.kill_group(child.pgid, grace_s=1)
        child.close()
    assert child.wait(5) is not None
    assert supervisor.process_rss(child.pid) == 0
    assert supervisor.group_rss(child.pgid) == 0


def test_the_watchdog_kills_the_whole_group_when_a_grandchild_allocates() -> None:
    # No RLIMIT_AS (no prelude): the watchdog alone, as the live worker will use it.
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(GRANDCHILD_HOG)],
        env=supervisor.child_env(),
        mem_cap_mb=128,
    )
    assert child.mem_cap_mb == 128
    with pytest.raises(supervisor.ChildOverMemory) as over:
        supervisor.communicate(child, None, timeout_s=60)
    assert over.value.cap_mb == 128
    assert over.value.rss is not None and over.value.rss > 128 * MB
    grandchild = int(over.value.stdout.split()[0])
    assert gone(grandchild)
    assert not supervisor.group_alive(child.pgid)


def test_a_child_under_its_cap_ends_normally() -> None:
    done = supervisor.run_capture(
        ["-I", "-c", supervisor.child_code("print('small')\n", 512)],
        env=supervisor.child_env(),
        mem_cap_mb=512,
        timeout_s=30,
    )
    assert done.returncode == 0 and done.stdout == b"small\n"


def test_a_bad_cap_is_refused() -> None:
    with pytest.raises(ValueError):
        supervisor.mem_prelude(0)
    with pytest.raises(ValueError):
        load_settings({"B2P_CHILD_MEM_MB": "12"})
    with pytest.raises(ValueError):
        load_settings({"B2P_JOB_RECORDS_MAX": "lots"})


def test_caps_come_from_settings_and_env(tmp_path: Path) -> None:
    s = load_settings({})
    assert s.run_mem_mb == RUN_MEM_MB and s.job_records_max == JOB_RECORDS_MAX
    s = load_settings(
        {
            "B2P_CHILD_MEM_MB": "3000",
            "B2P_INGEST_MEM_MB": "700",
            "B2P_SEED_MEM_MB": "900",
            "B2P_JOB_RECORDS_MAX": "20",
        }
    )
    assert (s.run_mem_mb, s.ingest_mem_mb, s.seed_mem_mb) == (3000, 700, 900)
    assert s.job_records_max == 20
    # D-2.5: run child + ingest child + about 2 GB for the API and live worker.
    assert RUN_MEM_MB + 1024 + 2048 <= 8192


def test_the_ingest_child_over_its_cap_is_refused_memory_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import dataclasses

    from b2p.public import IngestError
    from b2p_api import projects

    hog = "import time\nx = b'x' * (500 << 20)\ntime.sleep(30)\n"
    monkeypatch.setattr(projects, "INGEST_CHILD", hog)
    s = dataclasses.replace(load_settings({}), ingest_mem_mb=128)
    with pytest.raises(IngestError) as refused:
        projects.read_bill(b"%PDF-1.4 synthetic", "bill.pdf", settings=s)
    assert refused.value.code == "memory_cap"
    assert "128" in refused.value.message
