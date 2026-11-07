"""This module computes the engine tree hash (ARCH-4): a sha256 over every file of the
b2p package (each .py file and the package data the wheel ships, uv_lock.sha256 among
them), so a run's identity names the exact engine code and locked dependencies.

Session V04 made it. Identity never comes from git HEAD: a wheel and a source checkout
of the same code give the same hash. __pycache__ folders, .pyc and .pyo files and every
path with a part starting with "." are left out. uv_lock.sha256 embeds the sha256 of the
repo-root uv.lock (a wheel has no uv.lock); make lint fails when it is stale.
"""

import functools
import hashlib
import os
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
UV_LOCK_DIGEST = "uv_lock.sha256"  # package data file holding the uv.lock sha256
_DOMAIN = b"b2p-tree-v1\0"  # names the framing below; change it if the framing changes
_SKIP_SUFFIXES = (".pyc", ".pyo")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_DIGEST_HEADER = (
    "# The sha256 of the repo-root uv.lock, embedded so the engine tree hash\n"
    "# covers the locked dependencies in a wheel too (ARCH-4). Session V04 made it;\n"
    "# make uv-lock-digest rewrites it and make lint fails when it is stale.\n"
)


def _link_refusal(path: Path) -> str:
    # Session V04 hardening (WP1 checker L1): a link would make the hash depend on
    # content outside the package, so it is refused, never followed or skipped.
    return f"refused: {path} is a symbolic link; the engine tree hash covers no link"


def _files(pkg_root: Path) -> list[tuple[bytes, Path]]:
    """Return (POSIX relative path as UTF-8, path) of every hashed file, sorted."""
    out: list[tuple[bytes, Path]] = []
    for folder, dirs, names in os.walk(pkg_root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        base = Path(folder)
        rel = base.relative_to(pkg_root)
        for name in dirs:  # os.walk lists a linked folder here but never enters it
            if (base / name).is_symlink():
                raise ValueError(_link_refusal(base / name))
        for name in names:
            if name.startswith(".") or name.endswith(_SKIP_SUFFIXES):
                continue
            path = base / name
            if path.is_symlink():
                raise ValueError(_link_refusal(path))
            if not path.is_file():
                continue  # a socket or fifo is no package file
            out.append(((rel / name).as_posix().encode("utf-8"), path))
    out.sort(key=lambda item: item[0])
    return out


def tree_hash(pkg_root: Path) -> str:
    """Return the sha256 hex digest of the package tree at pkg_root.

    Each file adds its 8-byte path length, path, 8-byte content length and content,
    in path order, so no two different trees frame to the same bytes. Raise
    ValueError (starting "refused:") when the tree lacks uv_lock.sha256.
    """
    if not (pkg_root / UV_LOCK_DIGEST).is_file():
        raise ValueError(
            f"refused: {pkg_root} has no {UV_LOCK_DIGEST}, so the tree hash would not "
            "cover the locked dependencies"
        )
    digest = hashlib.sha256(_DOMAIN)
    for rel, path in _files(pkg_root):
        body = path.read_bytes()
        digest.update(len(rel).to_bytes(8, "big"))
        digest.update(rel)
        digest.update(len(body).to_bytes(8, "big"))
        digest.update(body)
    return digest.hexdigest()


@functools.cache
def package_tree_hash() -> str:
    """Return the tree hash of the installed b2p package, computed once per process."""
    return tree_hash(PACKAGE)


def render_uv_lock_digest(sha: str) -> str:
    """Return the uv_lock.sha256 file text for a uv.lock sha256."""
    if _HEX64.fullmatch(sha) is None:
        raise ValueError(f"{sha!r} is not a sha256")
    return _DIGEST_HEADER + sha + "\n"


def read_uv_lock_digest(path: Path) -> str:
    """Return the sha256 a uv_lock.sha256 file holds; raise ValueError if malformed."""
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if len(lines) != 1 or _HEX64.fullmatch(lines[0]) is None:
        raise ValueError(f"{path} does not hold exactly one lowercase sha256 line")
    return lines[0]


def uv_lock_sha(lock: Path) -> str:
    """Return the sha256 of a uv.lock file's bytes."""
    return hashlib.sha256(lock.read_bytes()).hexdigest()


def check_uv_lock_digest(lock: Path, digest: Path) -> str | None:
    """Return None when digest holds uv.lock's sha256, else one line saying why not."""
    try:
        want = uv_lock_sha(lock)
    except OSError as exc:
        return f"cannot read {lock}: {exc}"
    try:
        have = read_uv_lock_digest(digest)
    except (OSError, ValueError) as exc:
        return f"{digest} cannot be read for the uv.lock sha256: {exc}"
    if have != want:
        return (
            f"{digest} holds {have[:12]}, but uv.lock is {want[:12]}; "
            "run make uv-lock-digest"
        )
    return None
