"""This module starts and supervises every child process of the API (ARCH-16).

Session V08 made it. Each child starts with os.posix_spawn (never fork: fork after
DuckDB or pyarrow threads start can crash the child on macOS) as this Python, in its
own process group, with an allowlisted environment; one reaper thread per child waits
on that pid only, and a cancel or a timeout kills the whole group (SIGTERM, then
SIGKILL after a grace period) and waits until the group is empty. At API start,
stop_orphan finds a stopped server's children by leader start time or argv token.
A child may get a memory cap (D-2.5): on every platform a watchdog thread sums its
process group's memory (phys_footprint on macOS, resident pages on Linux) and kills
the group over the cap; on Linux its first lines also set RLIMIT_AS, only as a
backstop far above the cap. communicate then raises ChildOverMemory, but only for the
watchdog's kill or the prelude's own MemoryError exit (V08 review round 1).
"""

from __future__ import annotations

import contextlib
import ctypes
import fcntl
import functools
import logging
import os
import selectors
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("b2p_api.supervisor")

# The only variables a child gets (each only when the parent has it); proxies, CA
# bundles and model keys stay in the API process, which alone fetches from the web.
BASE_ENV = ("PATH", "HOME", "LANG", "TMPDIR", "B2P_DATA_DIR", "B2P_LAYERS_DIR")
# Team lead 2026-11-07 (ARCH-16 amended): the run child, the seed-store child and the
# live worker also get these non-secret engine settings when the API has them, so a
# run reads the same state pack, data.lock, DuckDB limits, chunk size and workspace as
# the API (engine/b2p/states.py, datalock.py, store.py, retention.py read them). The
# ingest child stays at BASE_ENV. Never B2P_LLM_*, proxy or CA variables, keys or
# tokens; never B2P_STATEWIDE (a CLI-only A3 gate the run path does not read).
ENGINE_ENV = (
    "B2P_STATE",
    "B2P_DATA_LOCK",
    "B2P_DUCKDB_MEMORY_LIMIT",
    "B2P_DUCKDB_THREADS",
    "B2P_PARCELS_PER_CHUNK",
    "B2P_COUNTIES_PER_CHUNK",  # 2026-12-19: a memory setting, as the line above
    "B2P_WORKSPACE",
)
# Session V05c (A1-2): a deny step after the allowlists, so a model variable or a name
# that reads as a secret never reaches a child even if a later edit lists it above.
_SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH")


def _secret_name(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("B2P_LLM_") or any(w in upper for w in _SECRET_WORDS)


JOB_FLAG = "--b2p-job="  # the last argv item of a job's child: --b2p-job=<job id>
TERM_EXIT = 143  # the exit status child_code gives a child stopped by SIGTERM
# First lines of every child's -c code: SIGTERM raises SystemExit, so finally blocks
# run (a run child removes its scratch folder) before the child exits.
TERM_PRELUDE = (
    "import signal as _b2p_signal, sys as _b2p_sys\n"
    "def _b2p_term(signum, frame):\n"
    f"    raise SystemExit({TERM_EXIT})\n"
    "_b2p_signal.signal(_b2p_signal.SIGTERM, _b2p_term)\n"
)
# A capped child's prelude makes an uncaught MemoryError (Linux, past the RLIMIT_AS
# backstop) write MEM_MARKER as its last stderr bytes and exit MEM_EXIT; the
# supervisor reads over the cap only from both together (a child that merely exits
# 86 is an ordinary exit, review round 1 LOW-3).
MEM_EXIT = 86
MEM_MARKER = b"b2p: the memory cap was reached\n"
# Linux RLIMIT_AS limits address space, not resident memory: glibc arenas (64 MB of
# reserve per thread), 8 MB thread stacks, OpenBLAS buffers and DuckDB threads make it
# several times the RSS on a many-core server. So it is only a backstop against
# runaway allocation, never the cap. estimate: AS_FACTOR times the cap and never under
# AS_FLOOR_BYTES (16 GiB), so a run at its cap on a 64-core server (64 arenas = 4 GiB
# of reserve alone) stays far below it; the RSS watchdog is the cap (review HIGH-2).
AS_FACTOR = 4  # estimate, see above
AS_FLOOR_BYTES = 16 << 30  # estimate, see above
# The watchdog's sample interval. Measured (V08 review round 1, 16 GB Mac, load about
# 3.5): a sample of a one-process group costs 7.3 us (median of 5 x 20,000), so 20
# samples a second cost about 0.015% of a core. A planted allocator paced at 5 GB/s
# (it reached 3.6 GB/s on this Mac) against a 512 MB cap was seen at 515 to 616 MB in
# 8 runs (at most 104 MB over); at the old 0.25 s it was seen at 1,012 MB. An unpaced
# memset allocator (about 10 GB/s) was seen at 971 to 1,126 MB (460 to 614 MB over) in
# 8 runs (V08 final checker). The bound is the allocation rate times this interval
# (10 GB/s x 0.05 s = 500 MB) plus one sample, so overshoot grows with the rate.
MEM_SAMPLE_S = 0.05
# Over the cap the group gets SIGTERM and then SIGKILL at once: waiting lets it grow.
# The supervisor then removes a run's scratch (SIGKILL skips the child's finally).
MEM_KILL_GRACE_S = 0.0
KILL_GRACE_S = 5.0  # SIGTERM to SIGKILL
GONE_WAIT_S = 10.0  # SIGKILL to an empty group; past it the group is logged
_POLL_S = 0.005
_CHUNK = 1 << 16  # bytes per pipe read or write


class ChildTimeout(Exception):
    """A child ran past its time limit; its whole group was killed."""

    def __init__(self, pgid: int, timeout_s: float, stdout: bytes, stderr: bytes):
        super().__init__(f"the child ran over {timeout_s:g} s")
        self.pgid = pgid
        self.timeout_s = timeout_s
        self.stdout = stdout
        self.stderr = stderr


class ChildOverMemory(Exception):
    """A child's process group used more memory than its cap; the group was killed
    (watchdog) or the child stopped on MemoryError under RLIMIT_AS (Linux)."""

    def __init__(
        self, pgid: int, cap_mb: int, rss: int | None, stdout: bytes, stderr: bytes
    ):
        super().__init__(f"the child used more than its {cap_mb} MB memory cap")
        self.pgid = pgid
        self.cap_mb = cap_mb
        self.rss = rss  # bytes the watchdog saw; None when RLIMIT_AS stopped it
        self.stdout = stdout
        self.stderr = stderr


@dataclass
class Captured:
    """What a finished child gave: its exit status (minus the signal number when a
    signal ended it), standard output and standard error."""

    returncode: int
    stdout: bytes
    stderr: bytes


@dataclass(eq=False)
class Child:
    """A started child: pid, process group (equal to pid), start-time token, the job
    token on its argv, and the parent's ends of its pipes (None when not piped)."""

    pid: int
    pgid: int
    start: str | None
    token: str | None
    stdin: int | None
    stdout: int | None
    stderr: int | None
    _done: threading.Event = field(default_factory=threading.Event, repr=False)
    returncode: int | None = None
    mem_cap_mb: int | None = None  # the cap its code and watchdog enforce
    mem_over: int | None = None  # group RSS in bytes when the watchdog killed it

    def wait(self, timeout_s: float | None = None) -> int | None:
        """Return the exit status once the reaper saw the exit, None on timeout."""
        self._done.wait(timeout_s)
        return self.returncode

    def close(self) -> None:
        """Close the parent's pipe ends that are still open."""
        for name in ("stdin", "stdout", "stderr"):
            fd = getattr(self, name)
            if fd is not None:
                setattr(self, name, None)
                with contextlib.suppress(OSError):
                    os.close(fd)


def child_env(
    data_dir: Path | None = None,
    layers_dir: Path | None = None,
    source: Mapping[str, str] | None = None,
    *,
    engine: bool = False,
) -> dict[str, str]:
    """Return the environment of a child: BASE_ENV names present in source (default
    os.environ), plus the ENGINE_ENV names present there when engine is True (run,
    seed-store and live children), with the engine folders from the settings. A
    B2P_LLM_* name or one naming a key, token, secret or password is never passed
    (V05c, A1-2), and a per-request model key is never in os.environ at all."""
    source = os.environ if source is None else source
    names = BASE_ENV + ENGINE_ENV if engine else BASE_ENV
    env = {k: source[k] for k in names if source.get(k) and not _secret_name(k)}
    if data_dir is not None:
        env["B2P_DATA_DIR"] = str(data_dir)
    if layers_dir is not None:
        env["B2P_LAYERS_DIR"] = str(layers_dir)
    return env


def mem_prelude(cap_mb: int) -> str:
    """Return the first lines of a capped child's -c code: on Linux they set the
    RLIMIT_AS backstop (AS_FACTOR times cap_mb, at least AS_FLOOR_BYTES, never above
    the inherited hard limit) and install mem_hook_code. Elsewhere they do nothing
    (macOS refuses RLIMIT_AS with ValueError). The watchdog holds the cap everywhere.
    """
    if cap_mb <= 0:
        raise ValueError(f"a memory cap must be positive, not {cap_mb}")
    limit = max(cap_mb * 1024 * 1024 * AS_FACTOR, AS_FLOOR_BYTES)
    hook = "".join(f"    {line}\n" for line in mem_hook_code().splitlines())
    return (
        "import sys as _b2p_msys\n"
        "if _b2p_msys.platform.startswith('linux'):\n"
        "    import resource as _b2p_res\n"
        f"    _b2p_cap = {limit}\n"
        "    _b2p_hard = _b2p_res.getrlimit(_b2p_res.RLIMIT_AS)[1]\n"
        "    if _b2p_hard != _b2p_res.RLIM_INFINITY:\n"
        "        _b2p_cap = min(_b2p_cap, _b2p_hard)\n"
        "    _b2p_res.setrlimit(_b2p_res.RLIMIT_AS, (_b2p_cap, _b2p_cap))\n"
        f"{hook}"
    )


def mem_hook_code() -> str:
    """Return the code that makes an uncaught MemoryError write MEM_MARKER to stderr
    and exit MEM_EXIT at once (the prelude's own handler; self-contained)."""
    return (
        "import os as _b2p_os, sys as _b2p_hsys\n"
        "def _b2p_memhook(kind, value, tb, _old=_b2p_hsys.excepthook):\n"
        "    if issubclass(kind, MemoryError):\n"
        "        try:\n"
        f"            _b2p_os.write(2, {MEM_MARKER!r})\n"
        "        finally:\n"
        f"            _b2p_os._exit({MEM_EXIT})\n"
        "    _old(kind, value, tb)\n"
        "_b2p_hsys.excepthook = _b2p_memhook\n"
    )


@functools.cache
def _engine_folder() -> str:
    import b2p.public  # the facade (ARCH-1); its folder is the b2p package's

    return str(Path(b2p.public.__file__).resolve().parents[1])


def engine_root() -> Path:
    """The folder that holds the API's own b2p package (V28b, lead checker
    2026-11-22): every child runs python -I, which ignores PYTHONPATH, so without it a
    worktree or checker copy could import another tree's engine (another run hash)."""
    return Path(_engine_folder())


def child_code(body: str, mem_cap_mb: int | None = None) -> str:
    """Return body behind the SIGTERM prelude, as the -c code of a child; with
    mem_cap_mb the memory prelude comes first (spawn it with the same cap). The
    API's own engine folder goes first on sys.path before the body imports b2p,
    unless it is an installed (site-packages) engine."""
    head = "" if mem_cap_mb is None else mem_prelude(mem_cap_mb)
    root = engine_root()
    # A source tree (worktree, checker copy) goes first; an installed engine
    # (site-packages) is the interpreter's own and needs no insert.
    engine = (
        ""
        if "site-packages" in root.parts
        else f"_b2p_sys.path.insert(0, {str(root)!r})\n"
    )
    return head + TERM_PRELUDE + engine + body


def _high_pipe() -> tuple[int, int]:
    """os.pipe with both ends above 2, so a dup2 onto 0, 1 or 2 always moves them."""
    ends = []
    for fd in os.pipe():
        if fd <= 2:
            high = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 3)
            os.close(fd)
            fd = high
        ends.append(fd)
    return ends[0], ends[1]


def _reap(child: Child) -> None:
    """Wait for this child's pid only (never -1, which would steal other waits)."""
    while True:
        try:
            _, status = os.waitpid(child.pid, 0)
        except InterruptedError:
            continue
        except ChildProcessError:
            status = None
        break
    child.returncode = -1 if status is None else os.waitstatus_to_exitcode(status)
    child._done.set()


def _reap_within(pid: int, seconds: float) -> bool:
    """Reap pid with WNOHANG polls until seconds pass; True once it is reaped (or
    was never ours to reap), False at the deadline (V25: a bounded reap)."""
    end = time.monotonic() + seconds
    while True:
        try:
            done, _ = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return True
        except InterruptedError:
            continue
        if done == pid:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(_POLL_S)


def spawn(
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    stdin: bool = False,
    stdout: bool = True,
    stderr: bool = True,
    job: str | None = None,
    mem_cap_mb: int | None = None,
) -> Child:
    """Start sys.executable with args in a new process group, env as given and no
    other variable. Unpiped streams read or write /dev/null; job adds the argv token
    --b2p-job=<job> at the end. A reaper thread waits for the child; with mem_cap_mb
    a watchdog thread kills its group over that many MB of memory (process_rss; build
    its code with child_code(body, mem_cap_mb) so Linux also sets its backstop)."""
    token = None if job is None else f"{JOB_FLAG}{job}"
    argv = [sys.executable, *args, *([token] if token else [])]
    actions: list[tuple[int, ...] | tuple[int, int, str, int, int]] = []
    child_ends: list[int] = []
    parent: dict[str, int | None] = {}
    try:
        for target, name, piped, mode in (
            (0, "stdin", stdin, os.O_RDONLY),
            (1, "stdout", stdout, os.O_WRONLY),
            (2, "stderr", stderr, os.O_WRONLY),
        ):
            if not piped:
                parent[name] = None
                actions.append((os.POSIX_SPAWN_OPEN, target, os.devnull, mode, 0))
                continue
            read, write = _high_pipe()
            mine, theirs = (write, read) if target == 0 else (read, write)
            parent[name] = mine
            child_ends.append(theirs)
            actions.append((os.POSIX_SPAWN_DUP2, theirs, target))
        # An absolute interpreter: posix_spawn does not search PATH.
        pid = os.posix_spawn(
            sys.executable, argv, dict(env), file_actions=actions, setpgroup=0
        )
    except BaseException:
        for fd in (*child_ends, *(f for f in parent.values() if f is not None)):
            with contextlib.suppress(OSError):
                os.close(fd)
        raise
    for fd in child_ends:
        with contextlib.suppress(OSError):
            os.close(fd)
    reaper: threading.Thread | None = None
    try:
        from b2p.public import process_start  # lazy: API startup loads no engine

        child = Child(
            pid=pid,
            pgid=pid,
            start=process_start(pid),
            token=token,
            stdin=parent["stdin"],
            stdout=parent["stdout"],
            stderr=parent["stderr"],
        )
        reaper = threading.Thread(
            target=_reap, args=(child,), name=f"b2p-reap-{pid}", daemon=True
        )
        reaper.start()
        if mem_cap_mb is not None:
            watch_memory(child, mem_cap_mb)
    except BaseException:
        # V25 (lead item A): the child runs but its setup failed (a thread that
        # cannot start, a failed start-time read). Kill its group, reap it here when
        # no reaper runs, and close the parent's pipe ends, then re-raise: no orphan
        # waits on stdin and no fd leaks.
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGKILL)
        if reaper is not None and reaper.is_alive():
            reaper.join(GONE_WAIT_S)
        elif not _reap_within(pid, GONE_WAIT_S):
            # Never block the API forever on a child that outlived SIGKILL.
            log.error("child %d outlived SIGKILL after a failed spawn setup", pid)
        for end in parent.values():
            if end is not None:
                with contextlib.suppress(OSError):
                    os.close(end)
        raise
    return child


def watch_memory(
    child: Child, cap_mb: int, sample_s: float = MEM_SAMPLE_S
) -> threading.Thread:
    """Start the watchdog of a child: every sample_s it sums the memory (process_rss) of
    the child's process group (grandchildren included) and, over cap_mb, records
    the sum on child.mem_over and kills the group. It ends when the child exits.
    The live worker (not built yet) is meant to use this alone, without RLIMIT_AS."""
    if cap_mb <= 0:
        raise ValueError(f"a memory cap must be positive, not {cap_mb}")
    child.mem_cap_mb = cap_mb
    thread = threading.Thread(
        target=_watch,
        args=(child, cap_mb * 1024 * 1024, sample_s),
        name=f"b2p-mem-{child.pid}",
        daemon=True,
    )
    thread.start()
    return thread


def _watch(child: Child, cap: int, sample_s: float) -> None:
    while not child._done.wait(sample_s):
        try:
            rss = group_rss(child.pgid)
        except OSError:
            continue
        if rss > cap:
            child.mem_over = rss  # set before the kill: communicate reads it after
            log.warning(
                "child group %d used %d MB, over its %d MB cap; killed",
                child.pgid,
                rss >> 20,
                cap >> 20,
            )
            kill_group(child.pgid, MEM_KILL_GRACE_S)
            return


def group_alive(pgid: int) -> bool:
    """Return True while any process of group pgid exists."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_group(pgid: int, signum: int) -> bool:
    """Send signum to group pgid; return False when the group no longer exists.

    macOS answers EPERM for a group whose members all exited but are not reaped yet
    (zombies): the group still exists, so the caller waits for its reaper (WP1 checker
    bug A: that EPERM reached the cancel route as a 500)."""
    try:
        os.killpg(pgid, signum)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_gone(pgid: int, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while group_alive(pgid):
        if time.monotonic() >= end:
            return False
        time.sleep(_POLL_S)
    return True


def kill_group(
    pgid: int, grace_s: float = KILL_GRACE_S, gone_s: float = GONE_WAIT_S
) -> bool:
    """SIGTERM group pgid, SIGKILL it after grace_s, then wait until it is empty.

    Return True when the group is empty (or was already), False when members still
    exist gone_s after SIGKILL (logged)."""
    if pgid <= 1:
        raise ValueError(f"refused: process group {pgid} is not a child's group")
    if not _signal_group(pgid, signal.SIGTERM):
        return True
    if _wait_gone(pgid, grace_s):
        return True
    if not _signal_group(pgid, signal.SIGKILL):
        return True
    if _wait_gone(pgid, gone_s):
        return True
    log.error("process group %d still has members after SIGKILL", pgid)
    return False


def stop_child(
    child: Child, grace_s: float = KILL_GRACE_S, gone_s: float = GONE_WAIT_S
) -> bool:
    """kill_group for a child's group, skipped when it cannot be ours any more.

    Once the reaper has seen the leader exit, its pid (the pgid) may be reused. The
    group is then signalled only when members are left and none of them leads the group
    (a member with pid == pgid is a new process that reused the id: never ours). An
    empty group is already gone (V08 checker LOW: pgid reuse window). gone_s bounds
    the wait for an empty group after SIGKILL (V25: a bounded live close)."""
    if child.returncode is not None:
        members = group_pids(child.pgid)
        if not members or child.pgid in members:
            return True
    return kill_group(child.pgid, grace_s, gone_s)


# -- finding a stopped server's children (ARCH-16 restore) --------------------------

_PROC_PGRP_ONLY = 2  # libproc proc_listpids type: the pids of one process group
_KERN_PROCARGS2 = (1, 49)  # CTL_KERN, KERN_PROCARGS2: argc, exec path, argv


@functools.cache
def _libc() -> ctypes.CDLL:
    return ctypes.CDLL(None, use_errno=True)


@functools.cache
def _libproc() -> ctypes.CDLL:
    return ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)


def group_pids(pgid: int) -> list[int]:
    """Return the pids of the processes in group pgid (zombies included), read from
    the kernel (libproc on macOS, /proc on Linux); never starts a process."""
    if pgid <= 0:
        return []
    if sys.platform == "darwin":
        lib = _libproc()
        need = lib.proc_listpids(_PROC_PGRP_ONLY, ctypes.c_uint32(pgid), None, 0)
        if need <= 0:
            return []
        count = need // ctypes.sizeof(ctypes.c_int) + 16  # room for a late member
        buf = (ctypes.c_int * count)()
        got = lib.proc_listpids(
            _PROC_PGRP_ONLY, ctypes.c_uint32(pgid), buf, ctypes.sizeof(buf)
        )
        return sorted(p for p in buf[: max(got, 0) // ctypes.sizeof(ctypes.c_int)] if p)
    found = []
    with contextlib.suppress(FileNotFoundError):
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                text = Path(entry.path, "stat").read_text(encoding="ascii")
                if int(text.rsplit(")", 1)[1].split()[2]) == pgid:
                    found.append(int(entry.name))
            except (OSError, IndexError, ValueError):
                continue
    return sorted(found)


_RUSAGE_INFO_V2 = 2  # <sys/resource.h>: proc_pid_rusage flavor RUSAGE_INFO_V2


class _RusageInfoV2(ctypes.Structure):
    """struct rusage_info_v2 of the macOS SDK's <sys/resource.h> (160 bytes; checked
    against MacOSX.sdk/usr/include/sys/resource.h, V08 review round 1)."""

    _fields_ = [  # noqa: RUF012 (the ctypes layout)
        ("ri_uuid", ctypes.c_uint8 * 16),
        ("ri_user_time", ctypes.c_uint64),
        ("ri_system_time", ctypes.c_uint64),
        ("ri_pkg_idle_wkups", ctypes.c_uint64),
        ("ri_interrupt_wkups", ctypes.c_uint64),
        ("ri_pageins", ctypes.c_uint64),
        ("ri_wired_size", ctypes.c_uint64),
        ("ri_resident_size", ctypes.c_uint64),
        ("ri_phys_footprint", ctypes.c_uint64),
        ("ri_proc_start_abstime", ctypes.c_uint64),
        ("ri_proc_exit_abstime", ctypes.c_uint64),
        ("ri_child_user_time", ctypes.c_uint64),
        ("ri_child_system_time", ctypes.c_uint64),
        ("ri_child_pkg_idle_wkups", ctypes.c_uint64),
        ("ri_child_interrupt_wkups", ctypes.c_uint64),
        ("ri_child_pageins", ctypes.c_uint64),
        ("ri_child_elapsed_abstime", ctypes.c_uint64),
        ("ri_diskio_bytesread", ctypes.c_uint64),
        ("ri_diskio_byteswritten", ctypes.c_uint64),
    ]


@functools.cache
def _page_size() -> int:
    return os.sysconf("SC_PAGE_SIZE")


def process_rss(pid: int) -> int:
    """Return the memory process pid uses in bytes; 0 when it is gone or unreadable.

    macOS: phys_footprint (proc_pid_rusage RUSAGE_INFO_V2), the number Activity
    Monitor and the kernel's memory limits use; unlike resident size it keeps
    counting pages the kernel compressed. Linux: resident pages (/proc/<pid>/statm).
    Never starts a process."""
    if pid <= 0:
        return 0
    if sys.platform == "darwin":
        info = _RusageInfoV2()
        got = _libproc().proc_pid_rusage(pid, _RUSAGE_INFO_V2, ctypes.byref(info))
        return int(info.ri_phys_footprint) if got == 0 else 0
    try:
        with open(f"/proc/{pid}/statm", "rb") as fh:
            return int(fh.read().split()[1]) * _page_size()
    except (OSError, IndexError, ValueError):
        return 0


def group_rss(pgid: int) -> int:
    """Return the summed memory (process_rss) of process group pgid's members, bytes."""
    return sum(process_rss(pid) for pid in group_pids(pgid))


def process_argv(pid: int) -> list[str] | None:
    """Return the argv of process pid, or None when it is gone, a zombie or
    unreadable (KERN_PROCARGS2 on macOS, /proc/<pid>/cmdline on Linux)."""
    if pid <= 0:
        return None
    if sys.platform != "darwin":
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return None
        if not raw:
            return None
        return [a.decode("utf-8", "surrogateescape") for a in raw.split(b"\0")[:-1]]
    libc = _libc()
    mib = (ctypes.c_int * 3)(*_KERN_PROCARGS2, pid)
    size = ctypes.c_size_t(0)
    if libc.sysctl(mib, 3, None, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if libc.sysctl(mib, 3, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
        return None
    raw = buf.raw[: size.value]
    if len(raw) < 4:
        return None
    argc = int.from_bytes(raw[:4], sys.byteorder, signed=True)
    rest = raw[4:]
    end = rest.find(b"\0")  # the exec path, then NUL padding, then argv
    if end < 0 or argc <= 0:
        return None
    items = rest[end:].lstrip(b"\0").split(b"\0")
    if len(items) < argc:
        return None
    return [a.decode("utf-8", "surrogateescape") for a in items[:argc]]


def group_has_token(pgid: int, token: str) -> bool:
    """Return True when a process of group pgid has token as a whole argv item (the
    --b2p-job=<id> item spawn puts last; never a prefix or substring match)."""
    if not token.startswith(JOB_FLAG) or token == JOB_FLAG:
        return False
    for pid in group_pids(pgid):
        argv = process_argv(pid)
        if argv is not None and token in argv:
            return True
    return False


def stop_orphan(
    pid: int,
    pgid: int,
    start: str | None,
    token: str,
    grace_s: float | None = None,
    gone_s: float = GONE_WAIT_S,
) -> str:
    """Stop the process group a stopped server's job record names (ARCH-16 restore).

    The group is ours when its leader pid is alive with the recorded start time, or
    a member carries the job's argv token; then it is killed (SIGTERM, SIGKILL after
    grace_s) and this waits until it is empty. A group that exists but is not
    provably ours (a reused pid) is never signalled. Return "killed", "stuck"
    (members left after SIGKILL, logged), "gone" (no group) or "foreign"."""
    if pgid <= 1:
        raise ValueError(f"refused: process group {pgid} is not a child's group")
    from b2p.public import process_start  # lazy: API startup loads no engine module

    same = start is not None and process_start(pid) == start
    if not same and not group_has_token(pgid, token):
        return "foreign" if group_alive(pgid) else "gone"
    grace = KILL_GRACE_S if grace_s is None else grace_s  # read now: tests lower it
    return "killed" if kill_group(pgid, grace, gone_s) else "stuck"


def communicate(
    child: Child,
    data: bytes | None,
    timeout_s: float | None = None,
    on_line: Callable[[bytes], None] | None = None,
    kill_grace_s: float = KILL_GRACE_S,
    stderr_tail: int | None = None,
) -> Captured:
    """Write data to the child's stdin while draining its stdout and stderr in one
    selector loop (no pipe can fill and stall the other), then wait for its exit.

    on_line gets each stdout line (without the newline) as it arrives, a last
    unfinished line at the end, and the returned stdout is then empty. Past
    timeout_s the whole group is killed and ChildTimeout raised. stderr_tail keeps
    only the last that many bytes of stderr (a long run's log). The parent's pipe
    ends are closed on return."""
    end = None if timeout_s is None else time.monotonic() + timeout_s
    out = bytearray()
    err = bytearray()
    view = memoryview(data or b"")
    sent = 0
    sel = selectors.DefaultSelector()
    try:
        if child.stdin is not None:
            if view:
                os.set_blocking(child.stdin, False)
                sel.register(child.stdin, selectors.EVENT_WRITE, "in")
            else:
                os.close(child.stdin)
                child.stdin = None
        for fd, name in ((child.stdout, "out"), (child.stderr, "err")):
            if fd is not None:
                sel.register(fd, selectors.EVENT_READ, name)
        while sel.get_map():
            left = None if end is None else end - time.monotonic()
            if left is not None and left <= 0:
                raise TimeoutError
            for key, _ in sel.select(left):
                fd = int(key.fd)
                if key.data == "in":
                    try:
                        sent += os.write(fd, view[sent : sent + _CHUNK])
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        sent = len(view)  # the child stopped reading; not an error
                    if sent >= len(view):
                        sel.unregister(fd)
                        os.close(fd)
                        child.stdin = None
                    continue
                chunk = os.read(fd, _CHUNK)
                if not chunk:
                    sel.unregister(fd)
                    os.close(fd)
                    setattr(child, "stdout" if key.data == "out" else "stderr", None)
                    continue
                if key.data == "err":
                    err += chunk
                    if stderr_tail is not None and len(err) > 2 * stderr_tail:
                        del err[:-stderr_tail]
                    continue
                out += chunk
                if on_line is not None and b"\n" in chunk:
                    *lines, rest = bytes(out).split(b"\n")
                    out = bytearray(rest)
                    for line in lines:
                        on_line(line)
        left = None if end is None else max(0.0, end - time.monotonic())
        code = child.wait(left)
        if code is None:
            raise TimeoutError
    except TimeoutError:
        kill_group(child.pgid, kill_grace_s)
        child.wait(GONE_WAIT_S)
        timed_out = ChildTimeout(child.pgid, timeout_s or 0.0, bytes(out), bytes(err))
        raise timed_out from None
    finally:
        sel.close()
        view.release()
        child.close()
    if on_line is not None and out:
        on_line(bytes(out))
        out = bytearray()
    if stderr_tail is not None:
        del err[:-stderr_tail]
    cap = child.mem_cap_mb
    # Over the cap only by the watchdog's kill or the prelude's own MemoryError exit
    # (its marker is the last stderr bytes); any other exit 86 is the child's own.
    handler = code == MEM_EXIT and err.endswith(MEM_MARKER)
    if cap is not None and (child.mem_over is not None or handler):
        raise ChildOverMemory(child.pgid, cap, child.mem_over, bytes(out), bytes(err))
    return Captured(code, bytes(out), bytes(err))


def run_capture(
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    stdin: bytes | None = None,
    timeout_s: float | None = None,
    job: str | None = None,
    mem_cap_mb: int | None = None,
) -> Captured:
    """subprocess.run(input=, capture_output=True, timeout=) on the supervisor: start
    the child, feed stdin, capture both outputs; past timeout_s the whole group is
    killed and ChildTimeout raised; over mem_cap_mb it is killed and ChildOverMemory
    raised (build the -c code with child_code(body, mem_cap_mb))."""
    child = spawn(
        args, env=env, stdin=stdin is not None, job=job, mem_cap_mb=mem_cap_mb
    )
    return communicate(child, stdin, timeout_s)
