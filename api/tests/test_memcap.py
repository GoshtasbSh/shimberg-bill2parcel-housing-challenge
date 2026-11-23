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
    # Review round 1 (HIGH-2): a backstop at AS_FLOOR_BYTES, not the cap itself.
    assert calls == [(9, (supervisor.AS_FLOOR_BYTES, supervisor.AS_FLOOR_BYTES))]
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
def test_on_linux_a_child_over_its_cap_ends_over_memory() -> None:
    # The watchdog stops it (RLIMIT_AS is only a backstop far above the cap).
    body = "import time\nx = b'x' * (600 << 20)\ntime.sleep(30)\nprint('never')\n"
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
    # D-2.5: the run cap is the engine's run share plus a stated margin (HIGH-1);
    # V25 WP2: the share leaves room for the live worker's cap too.
    assert RUN_MEM_MB == 6186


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


# V08 review round 1 (HIGH-1): one source of truth for the run child's cap. The
# engine sizes its default chunk so the run child reaches at most MEMORY_CAP_BYTES
# minus API_BYTES minus LIVE_BYTES (b2p.store, V06 WP3 model; V25 WP2 added the live
# worker, D-2.5 sums all three); the run cap must never be below that.
def test_the_largest_default_chunk_the_engine_plans_fits_under_the_run_cap() -> None:
    from b2p import store
    from b2p.public import (
        API_BYTES,
        BYTES_PER_PARCEL,
        CHUNK_BLOCK,
        DEFAULT_PARCELS_PER_CHUNK,
        LIVE_BYTES,
        MEMORY_CAP_BYTES,
        RUN_FIXED_BYTES,
        RUN_SHARE_BYTES,
    )
    from b2p_api import live
    from b2p_api.app import RUN_MEM_MARGIN_MB

    assert DEFAULT_PARCELS_PER_CHUNK == store.DEFAULT_PARCELS_PER_CHUNK == 352_426
    assert store.chunk_parcels({}) == 352_256  # whole blocks of 4096
    assert live.LIVE_MEM_MB * MB == LIVE_BYTES, "the live cap has one source"
    for parcels in (DEFAULT_PARCELS_PER_CHUNK, store.chunk_parcels({})):
        peak = RUN_FIXED_BYTES + parcels * BYTES_PER_PARCEL
        assert peak + API_BYTES + LIVE_BYTES <= MEMORY_CAP_BYTES  # D-2.5 sum
        assert peak <= RUN_SHARE_BYTES <= RUN_MEM_MB * MB
    assert RUN_SHARE_BYTES == MEMORY_CAP_BYTES - API_BYTES - LIVE_BYTES
    assert CHUNK_BLOCK == 4096
    share = -(-RUN_SHARE_BYTES // MB)  # the run share, MiB, rounded up
    assert share + RUN_MEM_MARGIN_MB == RUN_MEM_MB
    # The env override still wins.
    assert load_settings({"B2P_CHILD_MEM_MB": "6000"}).run_mem_mb == 6000


# LOW-1: a cap past physical memory is refused, so setrlimit never overflows.
def test_a_memory_cap_above_physical_memory_is_refused() -> None:
    from b2p_api.app import PHYS_MB

    assert os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // MB == PHYS_MB
    for name in ("B2P_CHILD_MEM_MB", "B2P_INGEST_MEM_MB", "B2P_SEED_MEM_MB"):
        assert (
            getattr(
                load_settings({name: str(PHYS_MB)}),
                {
                    "B2P_CHILD_MEM_MB": "run_mem_mb",
                    "B2P_INGEST_MEM_MB": "ingest_mem_mb",
                    "B2P_SEED_MEM_MB": "seed_mem_mb",
                }[name],
            )
            == PHYS_MB
        )
        for bad in (str(PHYS_MB + 1), str(1 << 62), str(1 << 70)):
            with pytest.raises(ValueError, match=name):
                load_settings({name: bad})


# HIGH-2: on Linux RLIMIT_AS is only a backstop for runaway allocation (address
# space runs far above resident memory): AS_FACTOR times the cap, never under
# AS_FLOOR_BYTES; the RSS watchdog is the cap on every platform.
def test_the_linux_backstop_is_a_generous_multiple_of_the_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []
    fake = types.ModuleType("resource")
    fake.RLIMIT_AS = 9  # type: ignore[attr-defined]
    fake.RLIM_INFINITY = -1  # type: ignore[attr-defined]
    fake.getrlimit = lambda which: (-1, -1)  # type: ignore[attr-defined]
    fake.setrlimit = lambda which, pair: calls.append(pair)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    assert supervisor.AS_FACTOR == 4 and supervisor.AS_FLOOR_BYTES == 16 << 30
    exec(supervisor.mem_prelude(256), {})  # noqa: S102 (our own prelude)
    exec(supervisor.mem_prelude(7466), {})  # noqa: S102 (our own prelude)
    assert calls == [(16 << 30, 16 << 30), (4 * 7466 * MB, 4 * 7466 * MB)]


# LOW-3: only the watchdog's kill or the prelude's own MemoryError handler means
# over the cap; a capped child that merely exits 86 is an ordinary exit.
def test_a_capped_child_exiting_86_on_its_own_is_not_over_memory() -> None:
    done = supervisor.run_capture(
        ["-I", "-c", supervisor.child_code("import sys\nsys.exit(86)\n", 512)],
        env=supervisor.child_env(),
        mem_cap_mb=512,
        timeout_s=30,
    )
    assert done.returncode == supervisor.MEM_EXIT


def test_the_preludes_memory_error_handler_is_over_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The handler's own exit (as on Linux past the backstop), on any platform: the
    # body raises MemoryError through the hook the prelude installs.
    body = (
        "import sys\n"
        "from b2p_api import supervisor as s\n"
        "exec(compile(s.mem_hook_code(), 'hook', 'exec'))\n"
        "raise MemoryError\n"
    )
    with pytest.raises(supervisor.ChildOverMemory) as over:
        supervisor.run_capture(
            ["-c", supervisor.child_code(body, 512)],
            env=supervisor.child_env(source={**os.environ}),
            mem_cap_mb=512,
            timeout_s=30,
        )
    assert over.value.rss is None


# HIGH-3: macOS counts phys_footprint (compressed pages included), read with
# proc_pid_rusage(RUSAGE_INFO_V2); layout checked against the SDK's sys/resource.h.
@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS footprint path")
def test_the_macos_footprint_struct_matches_the_sdk_header() -> None:
    import ctypes

    info = supervisor._RusageInfoV2
    assert ctypes.sizeof(info) == 16 + 18 * 8
    assert info.ri_phys_footprint.offset == 16 + 7 * 8
    assert info.ri_resident_size.offset == 16 + 6 * 8
    assert supervisor.process_rss(os.getpid()) > 0


def test_the_watchdog_stops_a_fast_allocator_close_to_its_cap() -> None:
    # Paced at 5 GB/s in 32 MB pieces (each written, so resident), up to 3 GB at most
    # (the 16 GB Mac reached 3.6 GB/s); a 512 MB cap must stop it close to the cap.
    body = (
        "import time\n"
        "keep = []\n"
        "start = time.perf_counter()\n"
        "for n in range(1, 97):\n"
        "    keep.append(b'x' * (32 << 20))\n"
        "    lag = n * (32 << 20) / 5e9 - (time.perf_counter() - start)\n"
        "    if lag > 0:\n"
        "        time.sleep(lag)\n"
        "print('never', flush=True)\n"
        "time.sleep(30)\n"
    )
    child = supervisor.spawn(
        ["-I", "-c", supervisor.child_code(body)],
        env=supervisor.child_env(),
        mem_cap_mb=512,
    )
    with pytest.raises(supervisor.ChildOverMemory) as over:
        supervisor.communicate(child, None, timeout_s=60)
    assert b"never" not in over.value.stdout
    peak = over.value.rss
    assert peak is not None
    print(f"fast allocator: cap 512 MB, watchdog saw {peak / MB:.0f} MB")
    # 5 GB/s for one MEM_SAMPLE_S interval plus a sample's own time.
    assert peak <= 512 * MB + 5e9 * supervisor.MEM_SAMPLE_S + 128 * MB
    assert supervisor.MEM_SAMPLE_S <= 0.05
