"""This module keeps the list of transient files this process wrote (raw downloads,
their .part files, a half-written cache file) and the folders made for them, so a
fetch process that is stopped can delete them before it ends: it ends by os._exit,
which runs no finally block. Session 03 made it after a review found stopped fetches
left downloads in data/tmp.

Every file named here is made under one lock that also marks the process as
stopping, so once remove_all has run no new transient file can appear.
"""

import os
import threading
from contextlib import suppress
from pathlib import Path
from typing import IO

from b2p.io import sync_dir, sync_file

# The list is pruned of files already gone (their fetcher deleted them) once it grows
# past this many, so a long-lived process that downloads a lot keeps it small.
PRUNE_AT = 4096


class Stopping(OSError):
    """This process is stopping; no new transient file is made."""


class _Transient:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.files: set[Path] = set()
        self.folders: set[Path] = set()
        self.stopped = False
        self.prune_at = PRUNE_AT

    def check(self) -> None:
        if self.stopped:
            raise Stopping("this fetch is stopping; no new file is written")

    def note(self, path: Path) -> None:
        self.files.add(path)
        if len(self.files) > self.prune_at:
            self.files = {p for p in self.files if os.path.lexists(p)}
            self.prune_at = max(PRUNE_AT, 2 * len(self.files))


_STATE = _Transient()


def open_new(path: Path, mode: str) -> IO[bytes]:
    """Open path for binary writing ("wb" or "ab") as a transient file."""
    if mode not in ("wb", "ab"):
        raise ValueError(f"mode {mode!r} is not wb or ab")
    state = _STATE
    with state.lock:
        state.check()
        state.note(path)
        return path.open(mode)


def replace(src: Path, dst: Path) -> None:
    """Move src to dst durably as b2p.io does, dst then a transient file (src already
    is one). The rename runs under the lock so a stopping process tracks dst."""
    sync_file(src)  # outside the lock: flushing a large download may take a while
    state = _STATE
    with state.lock:
        state.check()
        os.replace(src, dst)  # io-lint: allow transient-replace
        state.note(dst)
    sync_dir(dst.parent)


def make_folder(folder: Path, keep: Path) -> None:
    """Make folder and its missing parents; those below keep's own subfolders are
    transient (removed by remove_all when empty). keep and its direct subfolders,
    data/ and data/tmp for a download, may be shared, so they are never removed."""
    state = _STATE
    with state.lock:
        state.check()
        missing = []
        here = folder
        while not here.is_dir():
            missing.append(here)
            here = here.parent
        folder.mkdir(parents=True, exist_ok=True)
        inside = [m for m in missing if m.is_relative_to(keep) and m != keep]
        state.folders.update(m for m in inside if m.parent != keep)


def remove_all() -> None:
    """Mark this process as stopping and delete every transient file it wrote that
    is still there, then every folder made for them that is empty."""
    state = _STATE
    with state.lock:
        state.stopped = True
        for path in state.files:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        for folder in sorted(state.folders, key=lambda p: len(p.parts), reverse=True):
            with suppress(OSError):  # not empty, or already gone
                folder.rmdir()
        state.files.clear()
        state.folders.clear()
