"""This module starts and supervises every child process of the API (ARCH-16).

Session V08 made it. Each child starts with os.posix_spawn (never fork: fork after
DuckDB or pyarrow threads start can crash the child on macOS) as this Python, in its
own process group, with an allowlisted environment; one reaper thread per child waits
on that pid only, and a cancel or a timeout kills the whole group (SIGTERM, then
SIGKILL after a grace period) and waits until the group is empty. At API start,
stop_orphan finds a stopped server's children by leader start time or argv token.
A child may get a memory cap (D-2.5): on Linux its first lines set RLIMIT_AS, and on
every platform a watchdog thread sums its process group's resident memory and kills
the group over the cap; communicate then raises ChildOverMemory.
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
# A child with a memory cap exits with this status when Python raises MemoryError
# (Linux, RLIMIT_AS reached); the supervisor reads it as over the cap.
MEM_EXIT = 86
# The watchdog's sample interval. estimate: a group sample costs about 7 us
# on macOS (V08 WP3 bench), so 4 samples a second cost far under 1% of a core
# while a run allocating 1 GB/s overshoots its cap by at most about 250 MB.
MEM_SAMPLE_S = 0.25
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
) -> dict[str, str]:
    """Return the base environment of a child: BASE_ENV names present in source
    (default os.environ), with the engine folders from the settings when given."""
    source = os.environ if source is None else source
    env = {k: source[k] for k in BASE_ENV if source.get(k)}
    if data_dir is not None:
        env["B2P_DATA_DIR"] = str(data_dir)
    if layers_dir is not None:
        env["B2P_LAYERS_DIR"] = str(layers_dir)
    return env


def mem_prelude(cap_mb: int) -> str:
    """Return the first lines of a capped child's -c code: on Linux they set
    RLIMIT_AS to cap_mb (never above the inherited hard limit) and make an uncaught
    MemoryError exit with MEM_EXIT. Elsewhere they do nothing (macOS refuses
    RLIMIT_AS with ValueError), and the supervisor's RSS watchdog alone holds the cap.
    """
    if cap_mb <= 0:
        raise ValueError(f"a memory cap must be positive, not {cap_mb}")
    return (
        "import sys as _b2p_msys\n"
        "if _b2p_msys.platform.startswith('linux'):\n"
        "    import os as _b2p_os, resource as _b2p_res\n"
        f"    _b2p_cap = {cap_mb * 1024 * 1024}\n"
        "    _b2p_hard = _b2p_res.getrlimit(_b2p_res.RLIMIT_AS)[1]\n"
        "    if _b2p_hard != _b2p_res.RLIM_INFINITY:\n"
        "        _b2p_cap = min(_b2p_cap, _b2p_hard)\n"
        "    _b2p_res.setrlimit(_b2p_res.RLIMIT_AS, (_b2p_cap, _b2p_cap))\n"
        "    def _b2p_memhook(kind, value, tb, _old=_b2p_msys.excepthook):\n"
        "        if issubclass(kind, MemoryError):\n"
        "            try:\n"
        "                _b2p_os.write(2, b'b2p: the memory cap was reached\\n')\n"
        "            finally:\n"
        f"                _b2p_os._exit({MEM_EXIT})\n"
        "        _old(kind, value, tb)\n"
        "    _b2p_msys.excepthook = _b2p_memhook\n"
    )


def child_code(body: str, mem_cap_mb: int | None = None) -> str:
    """Return body behind the SIGTERM prelude, as the -c code of a child; with
    mem_cap_mb the memory prelude comes first (spawn it with the same cap)."""
    head = "" if mem_cap_mb is None else mem_prelude(mem_cap_mb)
    return head + TERM_PRELUDE + body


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
    a watchdog thread kills its group over that many MB of resident memory (build
    its code with child_code(body, mem_cap_mb) so Linux also sets RLIMIT_AS)."""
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
        os.close(fd)
    from b2p.public import process_start  # lazy: API startup loads no engine module

    child = Child(
        pid=pid,
        pgid=pid,
        start=process_start(pid),
        token=token,
        stdin=parent["stdin"],
        stdout=parent["stdout"],
        stderr=parent["stderr"],
    )
    threading.Thread(
        target=_reap, args=(child,), name=f"b2p-reap-{pid}", daemon=True
    ).start()
    if mem_cap_mb is not None:
        watch_memory(child, mem_cap_mb)
    return child


def watch_memory(
    child: Child, cap_mb: int, sample_s: float = MEM_SAMPLE_S
) -> threading.Thread:
    """Start the watchdog of a child: every sample_s it sums the resident memory of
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


_PROC_PIDTASKINFO = 4  # libproc proc_pidinfo flavor: struct proc_taskinfo


class _TaskInfo(ctypes.Structure):
    """struct proc_taskinfo of <sys/proc_info.h> (macOS)."""

    _fields_ = [  # noqa: RUF012 (the ctypes layout)
        ("pti_virtual_size", ctypes.c_uint64),
        ("pti_resident_size", ctypes.c_uint64),
        ("pti_total_user", ctypes.c_uint64),
        ("pti_total_system", ctypes.c_uint64),
        ("pti_threads_user", ctypes.c_uint64),
        ("pti_threads_system", ctypes.c_uint64),
        ("pti_policy", ctypes.c_int32),
        ("pti_faults", ctypes.c_int32),
        ("pti_pageins", ctypes.c_int32),
        ("pti_cow_faults", ctypes.c_int32),
        ("pti_messages_sent", ctypes.c_int32),
        ("pti_messages_received", ctypes.c_int32),
        ("pti_syscalls_mach", ctypes.c_int32),
        ("pti_syscalls_unix", ctypes.c_int32),
        ("pti_csw", ctypes.c_int32),
        ("pti_threadnum", ctypes.c_int32),
        ("pti_numrunning", ctypes.c_int32),
        ("pti_priority", ctypes.c_int32),
    ]


@functools.cache
def _page_size() -> int:
    return os.sysconf("SC_PAGE_SIZE")


def process_rss(pid: int) -> int:
    """Return the resident memory of process pid in bytes; 0 when it is gone, a
    zombie or unreadable (proc_pidinfo PROC_PIDTASKINFO on macOS, /proc/<pid>/statm
    on Linux); never starts a process."""
    if pid <= 0:
        return 0
    if sys.platform == "darwin":
        info = _TaskInfo()
        size = ctypes.sizeof(info)
        got = _libproc().proc_pidinfo(
            pid, _PROC_PIDTASKINFO, ctypes.c_uint64(0), ctypes.byref(info), size
        )
        return int(info.pti_resident_size) if got == size else 0
    try:
        with open(f"/proc/{pid}/statm", "rb") as fh:
            return int(fh.read().split()[1]) * _page_size()
    except (OSError, IndexError, ValueError):
        return 0


def group_rss(pgid: int) -> int:
    """Return the summed resident memory of process group pgid's members in bytes."""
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
    if cap is not None and (child.mem_over is not None or code == MEM_EXIT):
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
