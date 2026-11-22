"""This module is the one place that puts files and folders in place on disk (ARCH-6).

Each writer goes through a temporary file in the target's own folder, fsyncs it,
renames it into place and fsyncs the folder, so a crash leaves the old file or the new
one, never a torn one, and no temporary file is left behind. tools/call_lint.py bans
os.replace, os.rename, Path.replace and Path.rename everywhere else. Session V05a made
it; it imports only the standard library, so b2p.public can export it cheaply.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import os
import secrets
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import ctypes

# fsync on a folder fails with these on file systems that cannot flush a folder
# entry (some network and FUSE mounts); the rename itself has still happened.
_NO_DIR_SYNC = frozenset({errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EBADF})


def sync_dir(folder: Path) -> None:
    """Flush a folder's entries (a rename into it) to disk; skip where unsupported."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError as exc:
        if exc.errno in _NO_DIR_SYNC or exc.errno == errno.EACCES:
            return
        raise
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in _NO_DIR_SYNC:
            raise
    finally:
        os.close(fd)


def sync_file(path: Path) -> None:
    """Flush a file's data to disk."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _temp_name(path: Path) -> Path:
    # The API skips ".tmp-" names when it lists or clears a folder.
    return path.with_name(f".tmp-{path.name}.{secrets.token_hex(6)}.tmp")


def atomic_write(
    path: Path, data: bytes | str, *, mode: int | None = None, encoding: str = "utf-8"
) -> None:
    """Write data (str is encoded) to path whole, or leave path as it was.

    mode None keeps the mode of the file it overwrites (V05b: a private file stays
    private), else gives a new file's usual mode (0o666 less the umask, as open()
    does); an int sets it exactly.
    """
    body = data.encode(encoding) if isinstance(data, str) else data
    if mode is None:
        with contextlib.suppress(OSError):
            old = os.stat(path)
            if stat.S_ISREG(old.st_mode):
                mode = stat.S_IMODE(old.st_mode)
    temp = _temp_name(path)
    fd = os.open(
        temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode
    )
    try:
        try:
            if mode is not None:
                os.fchmod(fd, mode)
            view = memoryview(body)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
        raise
    sync_dir(path.parent)


@contextlib.contextmanager
def atomic_path(path: Path, *, mode: int | None = None) -> Iterator[Path]:
    """Yield a not-yet-made path for a writer that makes the file itself (Parquet,
    DuckDB, np.savez); on a clean exit move it to path as atomic_write does.

    The yielded path has path's own name inside a private temporary folder next to
    path, so writers that add a suffix or a sidecar file (a .wal) stay inside it.
    """
    folder = Path(_temp_name(path))
    folder.mkdir()
    try:
        temp = folder / path.name
        yield temp
        if mode is not None:
            os.chmod(temp, mode)
        move_file(temp, path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def move_file(src: Path, dst: Path) -> None:
    """Move a finished file into place: fsync it, rename it, fsync dst's folder."""
    sync_file(src)
    os.replace(src, dst)
    sync_dir(dst.parent)


def move_dir(src: Path, dst: Path) -> None:
    """Rename a finished folder to dst (absent or empty) and fsync dst's parent.

    The files inside are not fsynced one by one: callers that need that write them
    with atomic_write first.
    """
    os.replace(src, dst)
    sync_dir(dst.parent)


_RENAME_EXCL = 0x00000004  # macOS sys/stdio.h: renamex_np fails when dst exists
_RENAME_NOREPLACE = 1  # Linux linux/fs.h: renameat2 fails when dst exists
_AT_FDCWD = -100  # Linux fcntl.h: paths relative to the working folder


@functools.cache
def _libc() -> ctypes.CDLL | None:
    import ctypes  # loaded on first publish only: b2p.io stays cheap to import

    try:
        return ctypes.CDLL(None, use_errno=True)
    except OSError:
        return None


def _rename_no_replace(src: Path, dst: Path) -> bool:
    """Rename src to dst in one system call that fails with EEXIST when dst exists
    (renamex_np RENAME_EXCL on macOS, renameat2 RENAME_NOREPLACE on Linux). Return
    False when this system or file system has no such call."""
    import ctypes

    libc = _libc()
    a, b = os.fsencode(src), os.fsencode(dst)
    if sys.platform == "darwin" and libc is not None and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(a, b, ctypes.c_uint(_RENAME_EXCL))
    elif (
        sys.platform.startswith("linux")
        and libc is not None
        and hasattr(libc, "renameat2")
    ):
        result = libc.renameat2(
            _AT_FDCWD, a, _AT_FDCWD, b, ctypes.c_uint(_RENAME_NOREPLACE)
        )
    else:
        return False
    if result == 0:
        return True
    err = ctypes.get_errno()
    if err in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP):
        return False  # the file system cannot do it; the caller falls back
    raise OSError(err, os.strerror(err), str(src), None, str(dst))


def move_dir_new(src: Path, dst: Path) -> None:
    """Rename a finished folder to dst only when nothing is named dst, not even an
    empty folder (os.replace silently takes an empty one on POSIX), and fsync dst's
    parent. Raise FileExistsError when dst exists; src is then untouched.

    Session V04 (ARCH-4 FA2'): two identical runs race to publish one run folder; the
    loser must see the winner, never replace it. Where the system has no exclusive
    rename, a check for dst runs just before os.replace. That fallback is not atomic:
    another publisher may fill dst between the two, and os.replace then fails with
    ENOTEMPTY or EEXIST, raised here as FileExistsError so the loser reuses the
    winner's folder. (An empty dst made in that gap would still be taken; the shared
    generation lock of b2p.retention.publish_once does not keep publishers apart.)
    """
    if not _rename_no_replace(src, dst):
        if os.path.lexists(dst):
            raise FileExistsError(errno.EEXIST, "File exists", str(dst))
        try:
            os.replace(src, dst)
        except OSError as exc:
            if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
                raise FileExistsError(errno.EEXIST, "File exists", str(dst)) from exc
            raise
    sync_dir(dst.parent)


def swap_dir(new: Path, final: Path) -> None:
    """Put folder new in final's place by two renames; on a failed second rename the
    old final is put back and new is left for its caller to remove."""
    old = new.with_name(new.name + "-old")
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        os.replace(final, old)
    try:
        os.replace(new, final)
    except OSError:
        if old.exists():
            os.replace(old, final)
        raise
    sync_dir(final.parent)
    shutil.rmtree(old, ignore_errors=True)


def write_once(path: Path, data: bytes | str, *, mode: int = 0o444) -> None:
    """Write path whole and never over an existing file (FileExistsError if taken).

    The data goes to a fsynced temporary file that is hard-linked to path, so the
    file appears whole or not at all.
    """
    body = data.encode("utf-8") if isinstance(data, str) else data
    temp = _temp_name(path)
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode | 0o200)
        try:
            view = memoryview(body)
            while view:
                view = view[os.write(fd, view) :]
            os.fsync(fd)
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
        os.link(temp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
    sync_dir(path.parent)


def spawn(
    args: Sequence[str],
    *,
    timeout: float,
    input: bytes | None = None,  # noqa: A002 - subprocess.run's own name
    env: Mapping[str, str] | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[bytes]:
    """Run a program to its end and return its CompletedProcess (stdout and stderr
    captured as bytes): the one way engine and API code starts a process (V21; make
    lint's spawn rules). It always takes posix_spawn, never fork (an absolute
    executable, close_fds=False, no cwd, no preexec_fn, no shell): on macOS a fork
    of a process that ran the engine's native libraries can crash before exec (found
    by V23). A relative executable is looked up on PATH; a missing one raises
    FileNotFoundError naming it. timeout and check act as in subprocess.run."""
    argv = [str(a) for a in args]
    if not argv:
        raise ValueError("spawn needs a program to run")
    if not os.path.isabs(argv[0]):
        exe = shutil.which(argv[0])
        if exe is None:
            raise FileNotFoundError(f"{argv[0]} is not on PATH")
        argv[0] = exe
    return subprocess.run(  # noqa: S603 - list argv, absolute program, no shell
        argv,
        input=input,
        capture_output=True,
        check=check,
        timeout=timeout,
        env=None if env is None else dict(env),
        close_fds=False,
        shell=False,
    )
