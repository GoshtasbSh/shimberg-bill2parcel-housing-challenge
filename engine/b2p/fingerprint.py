"""This module fingerprints files by their full content, fast: each 64 MB piece is
hashed with SHA-256 on a thread of its own and the piece digests are hashed in order.
Session 03 made it for the parcels-fgio feature id cache; it imports only the standard
library, so a process spawned to run it starts at once. FingerprintApart runs it in
such a process and reports a process that ends without a result instead of waiting.
"""

import hashlib
import multiprocessing
import os
import pickle
from concurrent.futures import ThreadPoolExecutor
from multiprocessing.connection import Connection
from pathlib import Path
from types import TracebackType

PIECE = 64 << 20  # bytes per hashed piece
BUFFER = 8 << 20  # bytes read at a time
# The 11 GB parcels table hashed in 3.5 s on 8 threads and on 4 (2026-10-09, Apple
# M2): reading the file is the limit, not SHA-256. Beside the 14.6 s CO_NO pass over
# the same file, 8 threads slowed the pass to 17.2 s and 1 thread to 16.1 s.
THREADS = min(8, os.cpu_count() or 1)


def folder_files(folder: Path) -> list[Path]:
    """Return the regular files directly inside folder, sorted by name."""
    return sorted(p for p in folder.iterdir() if p.is_file())


def file_stats(files: list[Path]) -> list[tuple[str, int, int, int, int]]:
    """Return each file's name, inode, size, and modified and changed times in ns."""
    out = []
    for path in files:
        st = path.stat()
        out.append((path.name, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    return out


def _piece(path: Path, start: int, size: int) -> bytes:
    """Return the SHA-256 digest of size bytes of path from start."""
    hasher = hashlib.sha256()
    buffer = memoryview(bytearray(min(BUFFER, max(size, 1))))
    with path.open("rb", buffering=0) as file:
        file.seek(start)
        while size:
            got = file.readinto(buffer[: min(len(buffer), size)])
            if not got:
                raise ValueError(f"{path} got shorter while it was being hashed")
            hasher.update(buffer[:got])
            size -= got
    return hasher.digest()


def fingerprint(files: list[Path], salt: str, threads: int = THREADS) -> str:
    """Return a SHA-256 hex digest of salt and each file's name, size and content,
    hashing pieces on the given number of threads (the digest does not depend on it).

    Any change to a byte, a name, a size or the file list changes the digest.
    """
    sizes = [path.stat().st_size for path in files]
    pieces = [
        (path, start, min(PIECE, size - start))
        for path, size in zip(files, sizes, strict=True)
        for start in range(0, size, PIECE)
    ]
    with ThreadPoolExecutor(max_workers=max(1, threads)) as pool:
        digests = iter(list(pool.map(lambda p: _piece(*p), pieces)))
    outer = hashlib.sha256(salt.encode("utf-8") + b"\0")
    for path, size in zip(files, sizes, strict=True):
        outer.update(path.name.encode("utf-8") + b"\0" + size.to_bytes(8, "big"))
        for _ in range(0, size, PIECE):
            outer.update(next(digests))
    return outer.hexdigest()


def _send_fingerprint(
    send: Connection, files: list[Path], salt: str, threads: int
) -> None:
    """Send ("key", digest) or ("error", exception) back (in the spawned process)."""
    try:
        result: tuple[str, object] = ("key", fingerprint(files, salt, threads))
    except BaseException as exc:  # sent back and raised there, as a pool would
        result = ("error", exc)
    try:
        send.send(result)
    except (pickle.PicklingError, TypeError, AttributeError):  # an unpicklable error
        send.send(("error", RuntimeError(f"the fingerprint failed: {result[1]!r}")))
    finally:
        send.close()


class FingerprintApart:
    """Run fingerprint(files, salt, threads) in a spawned process from creation on.

    result() returns the digest, raises the error the hash raised, or returns None
    when the process ended without an answer: killed (kill -9, out of memory),
    crashed, or failed to start. It never waits on a process that is gone. Leaving
    the with block kills a process still running.
    """

    def __init__(self, files: list[Path], salt: str, threads: int = THREADS) -> None:
        ctx = multiprocessing.get_context("spawn")
        self._recv, send = ctx.Pipe(duplex=False)
        self.process = ctx.Process(
            target=_send_fingerprint, args=(send, files, salt, threads), daemon=True
        )
        try:
            self.process.start()
        except BaseException:
            self._recv.close()
            raise
        finally:
            send.close()  # so a process that dies leaves _recv at end of file

    def result(self) -> str | None:
        try:
            kind, value = self._recv.recv()
        except (EOFError, OSError, pickle.UnpicklingError):
            return None  # the process ended (or was ended) without an answer
        if kind == "error":
            raise value
        return str(value)

    def close(self) -> None:
        self._recv.close()
        if self.process.pid is not None:
            if self.process.is_alive():
                self.process.kill()
            self.process.join()

    def __enter__(self) -> "FingerprintApart":
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
