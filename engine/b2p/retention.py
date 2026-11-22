"""This module keeps data generations alive while anything still needs them, and frees
the rest (ARCH-3, FA10, WA-11).

A run writes one draft run.json into its out/.tmp-<run_id>-<nonce>/ folder at start
(owner pid, process start time, host, start time, the lock sha it reads, and since V04
the run id and the folder's exact path); b2p runs sweep removes
.tmp run folders whose owner is gone and whose draft is older than SWEEP_TTL; b2p data
gc deletes data/gen/<sha> folders no pin names, then the objects no remaining
generation links. Session V03 made it. SWEEP_TTL is an estimate (see SWEEP_TTL_NOTE).
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import functools
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from b2p.datalock import (
    GEN,
    OBJECTS,
    LockError,
    gen_entries,
    gen_lock,
    lock_sha_of,
    pinned,
    replace_path,
)
from b2p.io import move_dir_new, spawn

SWEEP_TTL = dt.timedelta(hours=24)
SWEEP_TTL_NOTE = (
    "estimate: no official source sets this. 24 hours is far longer than any run "
    "takes (a statewide simulation runs in minutes), so a slow live run on another "
    "host is never swept, and short enough that a crashed run's generation is freed "
    "the next day."
)
DRAFT = "run.json"  # the draft is replaced by the final run.json (deterministic runs)
TMP = ".tmp-"  # run folders being built: out/.tmp-<run_id>-<nonce> (V04)
# A .tmp folder renamed by sweep before it is removed; it keeps the .tmp- prefix so
# every reader that skips .tmp- folders (the API's run counts) skips it too.
SWEPT = ".tmp-swept-"
GC = ".gc-"  # a generation or object renamed by gc before it is removed
GIT = "git"
_STORE = "b2p.duckdb"  # b2p.store.STORE; not imported so the run path stays light
_HEX64 = re.compile(r"[0-9a-f]{64}")
# A published run folder's name: its 64 hex run hash (V04, ARCH-4), or the timestamp
# id runs had before V04. gc reads both, so a run named before V04 keeps its pin.
_RUN_ID = re.compile(r"[0-9a-f]{64}|[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}")
_DRAFT_TMP = ".run.json.draft"
_GIT_TIMEOUT_S = 60


class DraftError(ValueError):
    """A run draft exists but cannot be read as one."""


class PinError(RuntimeError):
    """A pin source (git, a run, a checkout) cannot be read; gc then deletes nothing."""


# -- owner identity ----------------------------------------------------------------


@functools.cache
def _host() -> str:
    return socket.gethostname()


def _darwin_start(pid: int) -> str | None:
    """Read p_starttime of kinfo_proc by sysctl(KERN_PROC_PID); None when no process."""
    mib = (ctypes.c_int * 4)(1, 14, 1, pid)  # CTL_KERN, KERN_PROC, KERN_PROC_PID
    buf = ctypes.create_string_buffer(1024)
    size = ctypes.c_size_t(len(buf))
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.sysctl(mib, 4, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) != 0:
        return None
    if size.value < 16:
        return None
    sec, usec = struct.unpack_from("<qi", buf, 0)
    return f"darwin:{sec}.{usec:06d}"


def process_start(pid: int) -> str | None:
    """Return a token for when process pid started (equal tokens: same process), or
    None when it cannot be read cheaply on this system or there is no such process."""
    try:
        if sys.platform.startswith("linux"):
            text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
            return "linux:" + text.rsplit(")", 1)[1].split()[19]
        if sys.platform == "darwin":
            return _darwin_start(pid)
    except (OSError, IndexError, ValueError, AttributeError):
        return None
    return None


@functools.cache
def _own_start(pid: int) -> str | None:
    return process_start(pid)


def pid_alive(pid: int) -> bool:
    """Return True when a process with this pid exists (any owner)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# -- drafts ------------------------------------------------------------------------


@dataclass(frozen=True)
class Draft:
    """A run folder's draft: who builds it, since when, and which generations it
    reads (pins holds lock_sha and any other generation the run touched)."""

    run_id: str | None
    lock_sha: str | None
    pins: tuple[str, ...]
    pid: int | None
    pid_start: str | None
    host: str | None
    started_at: dt.datetime | None
    # V04: the exact absolute scratch path the run built in (None in older drafts);
    # sweep and cancel use it, never a run id parsed from the folder name.
    scratch: str | None = None


def _sha_or_none(value: object, what: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or _HEX64.fullmatch(value) is None:
        raise DraftError(f"{what} {value!r} is not a sha256")
    return value


def write_draft(
    scratch: Path,
    lock_sha: str | None,
    pins: Iterable[str] = (),
    started: dt.datetime | None = None,
    run_id: str | None = None,
) -> None:
    """Write scratch/run.json as this process's run draft, atomically (temp file and
    one rename). No fsync: the draft only has to outlive this process, not the host;
    a draft lost to a power cut leaves a folder that ages out by its time stamp.
    run_id is the run's hash as the caller computed it (V04: never parsed from the
    scratch name, which also holds a nonce); the draft records scratch's exact
    absolute path."""
    shas = {s for s in (lock_sha, *pins) if s is not None}
    for s in shas:
        _sha_or_none(s, "pin")
    when = started or dt.datetime.now(dt.UTC)
    pid = os.getpid()
    body = json.dumps(
        {
            "draft": True,
            "run_id": run_id,
            "scratch": os.path.abspath(scratch),
            "lock_sha": _sha_or_none(lock_sha, "lock_sha"),
            "pins": sorted(shas),
            "pid": pid,
            "pid_start": _own_start(pid),
            "host": _host(),
            "started_at": when.astimezone(dt.UTC).isoformat(),
        },
        sort_keys=True,
    ).encode("utf-8")
    tmp = scratch / _DRAFT_TMP
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    try:
        os.write(fd, body + b"\n")
    finally:
        os.close(fd)
    replace_path(tmp, scratch / DRAFT)


def begin_run(scratch: Path, data: Path, run_id: str | None = None) -> str | None:
    """Write the run's draft pinning the generation data/current names now; return
    that lock sha (None for legacy data or an unreadable data/current)."""
    try:
        start = pinned(data).lock_sha
    except LockError:
        start = None
    write_draft(scratch, start, run_id=run_id)
    return start


def note_store_lock(
    scratch: Path, start: str | None, store: str | None, run_id: str | None = None
) -> None:
    """Rewrite the draft when the store was built from another generation than the
    one data/current named at start, so both stay pinned (rare: no write otherwise)."""
    if store is not None and store != start:
        write_draft(
            scratch, store, pins=[] if start is None else [start], run_id=run_id
        )


# Review round 5 (BUG-1): on APFS a readdir that runs while a folder is renamed in the
# same folder can miss that folder under both its old and its new name, so gc could
# list a runs folder, see neither .tmp-<id> nor <id> and free the generation the run
# pins. Every step that creates, drafts or publishes a run folder (the .tmp mkdir and
# first draft, then the draft removal and the rename to <id>) therefore holds the
# run's data folder generation lock shared, and gc holds it exclusive from its first
# pin read to its last delete, so the two never overlap. The lock is the one of the
# data folder whose generations the run pins, wherever the runs folder is. It is held
# only for those few file operations, never across the run's reads of the store (which
# take the same lock shared in build_store: one process never nests the two, so a
# waiting fetch or gc cannot deadlock it). A data folder that does not exist has no
# generation to free (legacy data), so then no lock is taken and none is made.
@contextlib.contextmanager
def _run_guard(data: Path | None) -> Iterator[None]:
    if data is None or not data.is_dir():
        yield
        return
    with gen_lock(data, shared=True):
        yield


# Team lead review (2026-11-07): a run published with `b2p run --out <dir>` outside
# every runs folder gc knew was never pinned, so gc freed its generation and
# `b2p reproduce` broke. Every run that writes a draft therefore records its out
# folder in data/.run-roots before it starts, under the same shared lock, and gc reads
# that registry as one more pin source under its exclusive lock. One JSON string per
# line (an absolute path; JSON so a newline in a folder name cannot split a line),
# appended once per folder with O_APPEND. gc fails closed on any line it cannot read,
# a relative path, a missing final newline (a torn append) or a symlinked registry. A
# folder that no longer exists lists as empty, so stale lines cost one failed scandir.
RUN_ROOTS = ".run-roots"


def _read_run_roots(data: Path) -> list[Path]:
    """Return the out folders recorded in data/.run-roots ([] when there is none)."""
    try:
        body = _read_nofollow(data / RUN_ROOTS)
    except FileNotFoundError:
        return []
    except OSError as exc:  # ELOOP for a symlinked registry
        raise PinError(f"{RUN_ROOTS}: cannot read it: {exc}") from None
    if body and not body.endswith(b"\n"):
        raise PinError(f"{RUN_ROOTS}: the last line is torn (no final newline)")
    roots: list[Path] = []
    for number, raw in enumerate(body.splitlines(), 1):
        try:
            value = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise PinError(f"{RUN_ROOTS} line {number} is not a JSON string") from None
        if not isinstance(value, str) or not os.path.isabs(value):
            raise PinError(f"{RUN_ROOTS} line {number} is not an absolute path")
        roots.append(Path(value))
    return roots


def _note_run_root(data: Path, out: Path) -> None:
    """Record out (a run's runs folder) in data/.run-roots unless it is there."""
    line = (json.dumps(os.path.abspath(out)) + "\n").encode()
    path = data / RUN_ROOTS
    try:
        if line in _read_nofollow(path).splitlines(keepends=True):
            return
    except FileNotFoundError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def start_run(
    scratch: Path, data: Path | None, draft: bool = True, run_id: str | None = None
) -> str | None:
    """Make the run's out/.tmp-<run_id>-<nonce> folder and, with draft, write its draft
    pinning the generation data/current names now, all under the data folder's
    generation lock held shared (BUG-1); return that lock sha (None without a draft,
    for legacy data or an unreadable data/current). With draft and an existing data
    folder, first record out in data/.run-roots so gc scans it. Raise FileExistsError
    when the folder exists (another run holds the name)."""
    with _run_guard(data if draft else None):
        if draft and data is not None and data.is_dir():
            _note_run_root(data, scratch.parent)
        scratch.mkdir()
        try:
            if draft and data is not None:
                return begin_run(scratch, data, run_id)
            return None
        except BaseException:
            shutil.rmtree(scratch, ignore_errors=True)  # the folder is this run's own
            raise


def publish_run(
    scratch: Path, final: Path, data: Path | None, drop_draft: bool = True
) -> None:
    """Publish a finished run: remove its draft (with drop_draft) and rename
    out/.tmp-<run_id> to out/<run_id>, under the data folder's generation lock held
    shared, so gc never lists the runs folder during the rename (BUG-1)."""
    with _run_guard(data):
        if drop_draft:
            (scratch / DRAFT).unlink()  # a published run holds no draft
        replace_path(scratch, final)


def publish_once(
    scratch: Path, final: Path, data: Path | None, drop_draft: bool = True
) -> bool:
    """Publish a finished run as publish_run does, but never over an existing final,
    not even an empty folder; return False (scratch and its draft untouched, for the
    caller to remove) when final already exists, True when published.

    Session V04 (ARCH-4 FA2'): two identical runs share one final name; the one that
    renames first wins and the other reuses its folder after verifying it. The check
    and the rename run under the generation lock held shared, like publish_run (BUG-1);
    a shared lock keeps gc out but not another publisher, so the exclusive rename of
    b2p.io.move_dir_new (FileExistsError for the loser) is what decides the race.
    """
    with _run_guard(data):
        if os.path.lexists(final):
            return False
        if drop_draft:
            (scratch / DRAFT).unlink()  # a published run holds no draft
        try:
            move_dir_new(scratch, final)
        except FileExistsError:
            # Another publisher won between the check and the rename. The draft is
            # gone; the caller removes scratch at once (a gc meanwhile fails closed
            # on a young .tmp folder without a draft and retries).
            return False
    return True


def _read_nofollow(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        with os.fdopen(fd, "rb", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(fd)


def read_draft(folder: Path) -> Draft | None:
    """Return folder/run.json as a draft (None when absent). A final run.json left in
    a .tmp folder reads too, without an owner. Raise DraftError when unreadable."""
    try:
        body = _read_nofollow(folder / DRAFT)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise DraftError(f"cannot read {folder / DRAFT}: {exc}") from None
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise DraftError(f"{folder / DRAFT} is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise DraftError(f"{folder / DRAFT} is not a JSON object")
    lock_sha = _sha_or_none(data.get("lock_sha"), "lock_sha")
    raw_pins = data.get("pins", [])
    if not isinstance(raw_pins, list):
        raise DraftError(f"{folder / DRAFT}: pins is not a list")
    shas = {_sha_or_none(p, "pin") for p in raw_pins} | {lock_sha}
    pid = data.get("pid")
    if pid is not None and (not isinstance(pid, int) or isinstance(pid, bool)):
        raise DraftError(f"{folder / DRAFT}: pid {pid!r} is not a whole number")
    started = data.get("started_at")
    when = None
    if started is not None:
        try:
            when = dt.datetime.fromisoformat(str(started))
        except ValueError:
            raise DraftError(f"{folder / DRAFT}: started_at {started!r}") from None
        if when.tzinfo is None:
            raise DraftError(f"{folder / DRAFT}: started_at has no time zone")
    texts = {k: data.get(k) for k in ("run_id", "pid_start", "host", "scratch")}
    for key, value in texts.items():
        if value is not None and not isinstance(value, str):
            raise DraftError(f"{folder / DRAFT}: {key} is not text")
    return Draft(
        run_id=texts["run_id"],
        lock_sha=lock_sha,
        pins=tuple(sorted(s for s in shas if s is not None)),
        pid=pid,
        pid_start=texts["pid_start"],
        host=texts["host"],
        started_at=when,
        scratch=texts["scratch"],
    )


def _folder_time(folder: Path) -> dt.datetime | None:
    try:
        return dt.datetime.fromtimestamp(os.lstat(folder).st_mtime, dt.UTC)
    except FileNotFoundError:
        return None


def owner_alive(draft: Draft) -> bool:
    """Return True when the draft's owner process still runs on this host: its pid
    exists and, when a start time was recorded and can be read, it matches (a reused
    pid has another start time)."""
    if draft.pid is None or draft.host != _host() or not pid_alive(draft.pid):
        return False
    if draft.pid_start is None:
        return True
    now_start = process_start(draft.pid)
    return now_start is None or now_start == draft.pid_start


def is_live(
    draft: Draft | None,
    folder: Path,
    now: dt.datetime | None = None,
    ttl: dt.timedelta = SWEEP_TTL,
) -> bool:
    """LIVE: the owner process is alive (same pid start time when recorded), else the
    draft (or, without one, the folder) is younger than ttl."""
    if draft is not None and owner_alive(draft):
        return True
    since = draft.started_at if draft is not None else None
    since = since or _folder_time(folder)
    if since is None:
        return False
    return (now or dt.datetime.now(dt.UTC)) - since < ttl


# -- sweep -------------------------------------------------------------------------


@dataclass
class SweepReport:
    removed: list[str] = field(default_factory=list)
    live: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


def _discard(path: Path, parking: Path) -> None:
    """Rename path to parking (one step, so no half folder keeps its name), then
    remove it; rmtree unlinks symbolic links inside, never follows them."""
    replace_path(path, parking)
    shutil.rmtree(parking)


def _is_recorded(draft: Draft, path: Path) -> bool:
    """Return True when the draft records no scratch path (written before V04) or
    records path itself: the same folder, also when reached through a linked parent
    such as /tmp and /private/tmp on macOS."""
    if draft.scratch is None:
        return True
    try:
        return os.path.samefile(draft.scratch, path)
    except OSError:
        return False


def _dead_here(draft: Draft) -> bool:
    """Return True when the draft's owner ran on this host and is gone now (its pid
    is free or carries another start time)."""
    return draft.pid is not None and draft.host == _host() and not owner_alive(draft)


def sweep(
    out: Path,
    now: dt.datetime | None = None,
    ttl: dt.timedelta = SWEEP_TTL,
    dry_run: bool = False,
    *,
    dead_now: bool = False,
    owned: Iterable[str] = (),
) -> SweepReport:
    """Remove out/.tmp-* run folders that are not live, and leftovers of an earlier
    sweep. Published runs are never touched; a symbolic link is refused.

    Session V08 (ARCH-16) added the API's startup sweep: owned holds the exact scratch
    paths live jobs record (kept, never a prefix match), and dead_now removes a folder
    whose draft names it and whose owner ran on this host and is gone, whatever its
    age. A folder without a readable draft still follows the TTL rule (it may be a run
    between its mkdir and its draft)."""
    report = SweepReport()
    now = now or dt.datetime.now(dt.UTC)
    keep = {os.path.realpath(p) for p in owned}
    try:
        entries = sorted(os.scandir(out), key=lambda e: e.name)
    except FileNotFoundError:
        return report
    for entry in entries:
        name = entry.name
        if not name.startswith(TMP):
            continue
        if entry.is_symlink():
            report.refused.append(name)
            continue
        if not entry.is_dir(follow_symlinks=False):
            continue
        path = Path(entry.path)
        if not name.startswith(SWEPT):
            try:
                draft = read_draft(path)
            except DraftError:
                draft = None  # unreadable: the folder's own age decides
            if draft is not None and not _is_recorded(draft, path):
                # V04: the draft names another folder (a copied or moved runs folder):
                # sweep acts only on the exact path a draft records, so it leaves it.
                report.refused.append(name)
                continue
            if keep and os.path.realpath(path) in keep:
                report.live.append(name)
                continue
            gone = dead_now and draft is not None and _dead_here(draft)
            if not gone and is_live(draft, path, now, ttl):
                report.live.append(name)
                continue
            if not dry_run:
                parking = out / f"{SWEPT}{name.removeprefix(TMP)}-{os.getpid()}"
                _discard(path, parking)
        elif not dry_run:
            shutil.rmtree(path)
        report.removed.append(name)
    return report


def discard_scratch(scratch: str | Path, out: str | Path) -> bool:
    """Remove the run scratch folder at exactly the path scratch (a path a job or a
    draft recorded; never a prefix, never a name rebuilt from a run hash). Return True
    when it was removed, False when it was already gone.

    Session V08 (ARCH-16): the API supervisor calls it once a cancelled or killed
    run's process group is empty, since SIGKILL skips the run's own finally block.
    Raise ValueError, touching nothing, when scratch is not directly under out, is not
    named .tmp-<run hash>-<nonce> or is not a real folder (a symbolic link). The
    folder is renamed aside first (one step, as sweep does), so of two callers only
    one removes it and no half folder keeps the name."""
    path = Path(os.path.abspath(scratch))
    name = path.name
    if not name.startswith(TMP) or name.startswith(SWEPT):
        raise ValueError(f"refused: {name} is not a run scratch folder")
    try:
        parent_same = os.path.samefile(path.parent, out)
    except FileNotFoundError:
        return False
    if not parent_same:
        raise ValueError(f"refused: {path} is not directly under {out}")
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError(f"refused: {path} is not a real folder")
    parking = (
        path.parent
        / f"{SWEPT}{name.removeprefix(TMP)}-{os.getpid()}-{os.urandom(4).hex()}"
    )
    try:
        _discard(path, parking)
    except FileNotFoundError:
        return False  # another caller moved it first
    return True


# -- gc ----------------------------------------------------------------------------


@dataclass
class GcReport:
    refused: str | None = None
    problems: list[str] = field(default_factory=list)
    pins: dict[str, list[str]] = field(default_factory=dict)
    deleted_gens: list[str] = field(default_factory=list)
    deleted_objects: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    dry_run: bool = False


# V08 (ARCH-16, the V03 carry): the API saves each job as <workspace>/jobs/<32 hex
# id>.json (b2p_api.jobs.Job) with a "state" and a "pins" list: the lock sha that
# data/current named when a run was submitted, plus the shas its draft pins once it
# exists. A queued or running job pins those generations, so gc never frees one a job
# is about to read.
# gc reads the jobs folder of every API workspace it already scans for runs, under its
# exclusive lock; any record it cannot read makes gc delete nothing (fail closed).
_JOB_FILE = re.compile(r"[0-9a-f]{32}\.json")
_PINNING_STATES = frozenset({"queued", "running"})


def _job_pins(jobs: Path, pins: _Pins) -> None:
    for entry in _list_dir(jobs):
        if not _JOB_FILE.fullmatch(entry.name):
            continue  # atomic-write temps, quarantined .unreadable files
        path = Path(entry.path)
        try:
            record = json.loads(_read_nofollow(path))
        except FileNotFoundError:
            continue  # pruned by the API while gc listed: an ended job
        except ValueError:
            raise PinError(f"job record {path} is not JSON") from None
        state = record.get("state") if isinstance(record, dict) else None
        if not isinstance(state, str):
            raise PinError(f"job record {path} has no state")
        if state not in _PINNING_STATES:
            continue
        shas = record.get("pins")
        if not isinstance(shas, list):
            raise PinError(f"job record {path} has no pins list")
        for sha in shas:
            pins.add(sha, f"job record {path}")


def job_record_pins(jobs: Path) -> set[str]:
    """Return the lock shas the queued or running job records in jobs pin (V08);
    raise PinError when a record cannot be read."""
    pins = _Pins()
    _job_pins(jobs, pins)
    if pins.problems:
        raise PinError("; ".join(pins.problems))
    return set(pins.found)


def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(
    repo: Path, *args: str, stdin: bytes | None = None, strict: bool = False
) -> bytes:
    """Return git's stdout; raise PinError when it fails or, with strict, when it
    writes anything to stderr (a warning such as "ignoring broken ref" means the
    answer left something out: review round 5, BUG-2)."""
    exe = shutil.which(GIT)
    if exe is None:
        raise PinError(f"git ({GIT}) is not on PATH")
    try:
        got = subprocess.run(  # noqa: S603 - fixed git arguments, no shell
            [exe, "-C", str(repo), *args],
            input=stdin,
            capture_output=True,
            check=False,
            timeout=_GIT_TIMEOUT_S,
            # posix_spawn instead of fork (it needs the absolute path above): on
            # macOS a fork of a process that loaded the engine's native libraries can
            # crash the child before exec. env: Python's own copy of the environment
            # without any GIT_* variable, so GIT_DIR, GIT_WORK_TREE and the like
            # cannot point the scan at another repository (review round 4, F4).
            close_fds=False,
            env=_git_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PinError(f"git {args[0]} failed in {repo}: {exc}") from None
    if got.returncode != 0:
        err = got.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PinError(f"git {args[0]} failed in {repo}: {err[-1] if err else ''}")
    if strict and got.stderr.strip():
        err = got.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PinError(f"git {args[0]} warned in {repo}: {err[0]}")
    return got.stdout


def main_checkout_problem(repo: Path, data: Path) -> str | None:
    """Return a one-line refusal unless repo is the main checkout (not a linked
    worktree) and data is its data folder; None when gc may run."""
    if (repo / ".git").is_file():
        return f"refused: {repo} is a linked git worktree; run gc in the main checkout"
    if not (repo / ".git").is_dir():
        return f"refused: {repo} has no .git folder, so it is not the main checkout"
    try:
        lines = _git(
            repo, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"
        )
    except PinError as exc:
        return f"refused: {exc}"
    got = lines.decode("utf-8", "replace").splitlines()
    if len(got) != 2 or Path(got[0]).resolve() != Path(got[1]).resolve():
        return f"refused: {repo} is a linked git worktree; run gc in the main checkout"
    if data.resolve() != (repo / "data").resolve():
        return (
            f"refused: the data folder {data} is not the main checkout's data folder "
            f"{repo / 'data'}"
        )
    return None


class _Pins:
    """Collects pins with where each came from, and every unreadable source."""

    def __init__(self) -> None:
        self.found: dict[str, set[str]] = {}
        self.problems: list[str] = []
        self.skipped: list[str] = []

    def add(self, sha: object, label: str) -> None:
        if sha is None:
            return
        if not isinstance(sha, str) or _HEX64.fullmatch(sha) is None:
            self.problems.append(f"{label}: lock_sha {sha!r} is not a sha256")
            return
        self.found.setdefault(sha, set()).add(label)

    def guard(self, label: str, read: Callable[[], None]) -> None:
        try:
            read()
        except (PinError, DraftError, LockError, OSError, ValueError) as exc:
            self.problems.append(f"{label}: {exc}")


def _checkouts(repo: Path, worktrees: Path, pins: _Pins) -> list[Path]:
    """Return the main checkout, every git worktree and every folder in worktrees."""
    found = [repo]
    listing = _git(repo, "worktree", "list", "--porcelain").decode("utf-8", "replace")
    found += [Path(x[9:]) for x in listing.splitlines() if x.startswith("worktree ")]
    try:
        found += sorted(p for p in worktrees.iterdir() if p.is_dir())
    except FileNotFoundError:
        pins.skipped.append(f"{worktrees}: no worktrees folder")
    unique: dict[Path, Path] = {}
    for path in found:
        unique.setdefault(path.resolve(), path)
    return list(unique.values())


def _working_tree_pins(checkouts: Sequence[Path], pins: _Pins) -> None:
    for checkout in checkouts:
        if not checkout.is_dir():
            pins.skipped.append(f"{checkout}: worktree folder is missing; no pin")
            continue
        path = checkout / "data.lock"
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            continue
        pins.add(hashlib.sha256(body).hexdigest(), f"working tree {path}")


def _raise(exc: OSError) -> None:
    raise exc


def _disk_branches(common: Path) -> set[bytes]:
    """Return every local branch ref name on disk: each loose file under
    <git-common-dir>/refs/heads (a folder that cannot be read raises) plus each
    refs/heads line of packed-refs. A name ending in .lock is git's own lock file
    while it updates a ref; git never allows it as a branch name."""
    heads = os.fsencode(common / "refs" / "heads")
    found: set[bytes] = set()
    for folder, _, files in os.walk(heads, onerror=_raise):
        rel = os.path.relpath(folder, heads)
        for name in files:
            if not name.endswith(b".lock"):
                ref = name if rel == b"." else rel + b"/" + name
                found.add(b"refs/heads/" + ref.replace(os.sep.encode(), b"/"))
    try:
        packed = (common / "packed-refs").read_bytes()
    except FileNotFoundError:
        packed = b""
    for line in packed.splitlines():
        if line[:1] in (b"#", b"^") or not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2:
            raise PinError(f"{common / 'packed-refs'} has an odd line {line[:80]!r}")
        if parts[1].startswith(b"refs/heads/"):
            found.add(parts[1])
    return found


def _branch_pins(repo: Path, pins: _Pins) -> None:
    """Pin the data.lock of every local branch: one git cat-file call for all.

    Review round 5 (BUG-2): git hid broken refs from gc. An unreadable refs/heads
    folder gave for-each-ref rc 0 and no refs, a garbage ref file gave rc 0 and a
    stderr warning, and a deleted data.lock blob gave cat-file "missing" (read as
    "no data.lock"), so the branch pin dropped silently. Now any for-each-ref stderr
    fails closed, the ref list must equal the refs found on disk (loose files and
    packed-refs), and a "missing" answer is checked with git ls-tree: a data.lock path
    in the branch tree whose blob cannot be read fails closed."""
    refs = _git(
        repo, "for-each-ref", "--format=%(refname)", "refs/heads", strict=True
    ).split()
    common = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    disk = _disk_branches(Path(os.fsdecode(common.strip())))
    if disk != set(refs):
        odd = sorted(disk.symmetric_difference(refs))
        shown = ", ".join(r.decode("utf-8", "replace") for r in odd[:5])
        raise PinError(f"git lists other local branches than {repo} holds: {shown}")
    if not refs:
        return
    asks = b"".join(ref + b":data.lock\n" for ref in refs)
    out = _git(repo, "cat-file", "--batch", stdin=asks)
    pos = 0
    for ref in refs:
        label = f"{ref.decode('utf-8', 'replace')}:data.lock"
        end = out.index(b"\n", pos)
        head = out[pos:end].decode("utf-8", "replace").split()
        pos = end + 1
        if head[-1:] == ["missing"]:
            # The branch has no data.lock (no pin), unless its tree names one whose
            # blob is gone (BUG-2).
            if _git(repo, "ls-tree", "--name-only", ref.decode(), "--", "data.lock"):
                raise PinError(f"{label} is in the branch tree but cannot be read")
            continue
        if len(head) != 3 or head[1] != "blob":
            raise PinError(f"git cat-file answered {' '.join(head)!r} for {label}")
        size = int(head[2])
        pins.add(hashlib.sha256(out[pos : pos + size]).hexdigest(), label)
        pos += size + 1


def _store_pin(data: Path, pins: _Pins) -> None:
    """Pin the generation the store was built from: its views read that generation's
    objects by absolute path."""
    path = data / _STORE
    if not os.path.lexists(path):
        return
    import duckdb

    from b2p.store import open_duckdb

    try:
        con = open_duckdb(str(path), read_only=True)
    except duckdb.Error as exc:
        raise PinError(f"cannot open the store {path}: {exc}") from None
    try:
        pins.add(lock_sha_of(con), f"store {path}")
    except duckdb.Error as exc:
        raise PinError(f"cannot read the store {path}: {exc}") from None
    finally:
        con.close()


def _all_workspaces(
    repo: Path, checkouts: Sequence[Path], workspaces: Sequence[Path]
) -> list[Path]:
    """Return the main checkout's workspace and sample workspace, each checkout's,
    and each API workspace, without repeats (V08: their jobs folders pin too)."""
    unique: dict[Path, Path] = {}
    for space in (
        repo / "workspace",
        repo / "workspace" / "sample",
        *(c / "workspace" for c in checkouts),
        *(c / "workspace" / "sample" for c in checkouts),
        *workspaces,
    ):
        unique.setdefault(space.resolve(), space)
    return list(unique.values())


def _run_roots(
    repo: Path,
    checkouts: Sequence[Path],
    workspaces: Sequence[Path],
    extra: Sequence[Path],
) -> list[Path]:
    """Return every runs folder: <workspace>/runs and <workspace>/projects/*/runs of
    the main checkout, each checkout, each checkout's API sample workspace
    (workspace/sample, review round 4, F2) and each API workspace, plus extra."""
    roots: list[Path] = []
    for space in _all_workspaces(repo, checkouts, workspaces):
        roots.append(space / "runs")
        projects = space / "projects"
        if projects.is_dir():
            roots += sorted(p / "runs" for p in projects.iterdir() if p.is_dir())
    unique: dict[Path, Path] = {}
    for root in [*roots, *extra]:
        unique.setdefault(root.resolve(), root)
    return list(unique.values())


def _published_pin(path: Path, pins: _Pins) -> None:
    for name in ("manifest.json", "run.json"):
        try:
            body = _read_nofollow(path / name)
        except FileNotFoundError:
            continue
        data = json.loads(body)
        if not isinstance(data, dict):
            raise PinError(f"{path / name} is not a JSON object")
        pins.add(data.get("lock_sha"), f"run {path}")
        return
    raise PinError(f"{path} is a run folder with neither manifest.json nor run.json")


def _list_dir(root: Path) -> list[os.DirEntry[str]]:
    """Return root's entries sorted by name ([] when root does not exist)."""
    try:
        return sorted(os.scandir(root), key=lambda e: e.name)
    except FileNotFoundError:
        return []


def _runs_pins(
    root: Path,
    pins: _Pins,
    now: dt.datetime,
    ttl: dt.timedelta,
    seen: dict[Path, set[str]],
) -> None:
    """Pin every published run's lock sha and every live draft's pins under root;
    record the run ids listed in seen[root] for the re-list check."""
    entries = _list_dir(root)
    seen[root] = {e.name for e in entries if _holds_pin(e.name)}
    for entry in entries:
        path = Path(entry.path)
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            continue
        if entry.name.startswith(SWEPT):
            continue  # being removed by sweep: pins nothing
        if entry.name.startswith(TMP):
            draft = read_draft(path)
            if draft is None and not os.path.lexists(path):
                # Listed, then gone before its draft was read: the run published
                # (renamed to a name this listing lacks) or was swept. Its pin may
                # now live only under that new name, so fail closed (review round 4,
                # F1); a later gc lists the published run and retries.
                raise PinError(f"{path} was renamed or removed while gc read it")
            if draft is None and is_live(None, path, now, ttl):
                raise PinError(f"{path} has no draft yet; run gc again in a moment")
            if draft is not None and is_live(draft, path, now, ttl):
                for sha in draft.pins:
                    pins.add(sha, f"live run {path}")
        elif _RUN_ID.fullmatch(entry.name):
            pins.guard(str(path), functools.partial(_published_pin, path, pins))


def _holds_pin(name: str) -> bool:
    """Return True for a runs-folder entry that can pin a generation: a published run
    id or a .tmp run folder that sweep is not removing."""
    if name.startswith(TMP):
        return not name.startswith(SWEPT)
    return _RUN_ID.fullmatch(name) is not None


def _relist(root: Path, names: set[str]) -> None:
    """Review round 5 (BUG-1 belt): list root again after every pin was read; a run id
    the first listing lacked was published while gc listed (by a publisher without the
    generation lock, such as older code) and readdir may have missed it under both
    names, so its pin may be lost: fail closed. A later gc reads it.

    V03b (main CI 42cfe1e): new .tmp run folders count too. Such a publisher can be
    missed under both names, then start its next run (a new .tmp draft pinning the
    same generation) and remove the published folder before this re-list, which then
    shows no new run id at all; the pin lives only in the new draft."""
    new = sorted({e.name for e in _list_dir(root) if _holds_pin(e.name)} - names)
    if new:
        raise PinError(
            f"run folder {root / new[0]} appeared while gc read {root}; run gc again"
        )


def api_workspaces(repo: Path) -> list[Path]:
    """Return the API's workspace folders: B2P_WORKSPACE when set, and the sample
    workspace the API uses without it (b2p_api.app.load_settings)."""
    found = [repo / "workspace" / "sample"]
    if value := os.environ.get("B2P_WORKSPACE", "").strip():
        found.append(Path(value).expanduser())
    return found


def collect_pins(
    repo: Path,
    data: Path,
    *,
    runs: Sequence[Path] = (),
    worktrees: Path | None = None,
    workspaces: Sequence[Path] | None = None,
    now: dt.datetime | None = None,
    ttl: dt.timedelta = SWEEP_TTL,
) -> _Pins:
    """Return every lock sha something still needs, and each source that failed."""
    pins = _Pins()
    now = now or dt.datetime.now(dt.UTC)
    pins.guard("data/current", lambda: pins.add(pinned(data).lock_sha, "data/current"))
    pins.guard("store", lambda: _store_pin(data, pins))
    checkouts: list[Path] = [repo]
    folder = worktrees or repo.resolve().parent / "worktrees"

    def list_checkouts() -> None:
        checkouts[:] = _checkouts(repo, folder, pins)

    pins.guard("git worktree list", list_checkouts)
    pins.guard("working trees", lambda: _working_tree_pins(checkouts, pins))
    pins.guard("local branches", lambda: _branch_pins(repo, pins))
    spaces = api_workspaces(repo) if workspaces is None else list(workspaces)
    roots: list[Path] = []

    def list_roots() -> None:
        recorded = _read_run_roots(data)  # PinError fails gc closed
        roots[:] = _run_roots(repo, checkouts, spaces, [*runs, *recorded])

    pins.guard("runs folders", list_roots)
    seen: dict[Path, set[str]] = {}
    for root in roots:
        pins.guard(str(root), functools.partial(_runs_pins, root, pins, now, ttl, seen))
    for root, names in seen.items():
        pins.guard(str(root), functools.partial(_relist, root, names))
    for space in _all_workspaces(repo, checkouts, spaces):
        jobs = space / "jobs"
        pins.guard(str(jobs), functools.partial(_job_pins, jobs, pins))
    return pins


def _doomed(
    data: Path, keep: set[str], report: GcReport
) -> tuple[list[str], set[tuple[str, str]]]:
    """Return the unpinned generations and the (layer, sha) objects kept ones link."""
    gens: list[str] = []
    linked: set[tuple[str, str]] = set()
    try:
        entries = sorted(os.scandir(data / GEN), key=lambda e: e.name)
    except FileNotFoundError:
        entries = []
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            report.skipped.append(f"{entry.path}: not a real folder; left alone")
            continue
        if _HEX64.fullmatch(entry.name) is None:
            if entry.name.startswith(".tmp-"):
                gens.append(entry.name)  # left by a crashed generation build
            continue
        if entry.name not in keep:
            gens.append(entry.name)
            continue
        try:
            linked |= set(gen_entries(Path(entry.path)).items())
        except (LockError, OSError) as exc:
            report.problems.append(f"kept generation {entry.name}: {exc}")
    return gens, linked


def _doomed_objects(
    data: Path, linked: set[tuple[str, str]], report: GcReport
) -> list[str]:
    doomed = []
    try:
        layers = sorted(os.scandir(data / OBJECTS), key=lambda e: e.name)
    except FileNotFoundError:
        return []
    for layer in layers:
        if layer.is_symlink() or not layer.is_dir(follow_symlinks=False):
            report.skipped.append(f"{layer.path}: not a real folder; left alone")
            continue
        for obj in sorted(os.scandir(layer.path), key=lambda e: e.name):
            if obj.is_symlink() or not obj.is_dir(follow_symlinks=False):
                report.skipped.append(f"{obj.path}: not a real folder; left alone")
                continue
            if _HEX64.fullmatch(obj.name) and (layer.name, obj.name) not in linked:
                doomed.append(f"{layer.name}/{obj.name}")
    return doomed


def gc(
    repo: Path,
    data: Path,
    *,
    runs: Sequence[Path] = (),
    worktrees: Path | None = None,
    workspaces: Sequence[Path] | None = None,
    dry_run: bool = False,
    now: dt.datetime | None = None,
    ttl: dt.timedelta = SWEEP_TTL,
) -> GcReport:
    """Delete every data generation no pin names, then the objects no remaining
    generation links. Runs only in the main checkout on its own data folder; holds
    data/.gen.lock throughout; deletes nothing when any pin source cannot be read."""
    report = GcReport(dry_run=dry_run)
    if refusal := main_checkout_problem(repo, data):
        report.refused = refusal
        return report
    with gen_lock(data):
        pins = collect_pins(
            repo,
            data,
            runs=runs,
            worktrees=worktrees,
            workspaces=workspaces,
            now=now,
            ttl=ttl,
        )
        report.pins = {k: sorted(v) for k, v in sorted(pins.found.items())}
        report.problems += pins.problems
        report.skipped += pins.skipped
        gens, linked = _doomed(data, set(pins.found), report)
        objects = _doomed_objects(data, linked, report)
        if report.problems:
            return report  # fail closed: nothing is deleted
        report.deleted_gens = [g for g in gens if _HEX64.fullmatch(g)]
        report.deleted_objects = objects
        if dry_run:
            return report
        pid = os.getpid()
        for leftover in sorted(data.glob(f"{GC}*")):
            if leftover.is_dir() and not leftover.is_symlink():
                shutil.rmtree(leftover)  # an earlier gc stopped part way
        for name in gens:
            _discard(data / GEN / name, data / f"{GC}{name}-{pid}")
        for item in objects:
            layer, sha = item.split("/")
            _discard(data / OBJECTS / layer / sha, data / f"{GC}{layer}-{sha}-{pid}")
            with contextlib.suppress(OSError):
                (data / OBJECTS / layer).rmdir()  # only when now empty
    return report
