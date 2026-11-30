"""This module keeps the county checkpoints of a simulation run (ARCH-14, D-2.6): one
file per county chunk in out/.ckpt-<run_id>/, written whole through io.atomic_write,
holding what the chunk stage built from the parcels (the histogram piece, the 2.x atom
set, the near ties), so a run killed part way resumes to the same bytes.

Session V21 made it (WP3, lead decision "WP3 checkpoint design" 2026-11-16). A file is
read only when its run hash, its county fips, its format and the engine code id all
match and its body sha256 checks; anything else is never read and the chunk is built
again. The body is a NumPy .npz read with allow_pickle=False and a JSON tree whose
classes come from an allowlist: no pickle, so a file cannot run code.
"""

import base64
import contextlib
import dataclasses
import errno
import fcntl
import hashlib
import io as _io
import json
import logging
import math
import os
import shutil
import stat
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import numpy as np

from b2p.io import atomic_write
from b2p.treehash import package_tree_hash

log = logging.getLogger(__name__)

PREFIX = ".ckpt-"  # out/.ckpt-<run_id>: not a run id, so run listings skip it
FORMAT = 1  # the file layout below; change it when the layout changes
MAGIC = b"B2P-CKPT\n"
# Lead decision (b): a checkpoint folder older than this many days is swept at the
# next run start in the same runs folder (a live run touches its folder per chunk).
SWEEP_ENV = "B2P_CHECKPOINT_SWEEP_DAYS"
DEFAULT_SWEEP_DAYS = 7
_TREE = "tree"
# Speed (lead decision (c)): an array of at least this many items whose nonzero bit
# patterns are under 1/8 of it is stored as positions and values (exact bits).
_SPARSE_MIN = 4096


def code_id() -> str:
    """The engine code identity (ARCH-4 tree hash of the b2p package): a checkpoint
    made by other code is never read (lead decision (a))."""
    return package_tree_hash()


def folder(out: Path, run_id: str) -> Path:
    """Return the checkpoint folder of run run_id under out."""
    return out / f"{PREFIX}{run_id}"


def chunk_file(ck: Path, fips: Sequence[str]) -> Path:
    """Return the checkpoint file of a chunk: chunk-<fips,fips,...>.ckpt."""
    return ck / f"chunk-{','.join(fips)}.ckpt"


# --- the codec ----------------------------------------------------------------------


def _allowed() -> dict[str, type]:
    """The classes a checkpoint may hold, by qualified name."""
    from b2p.atoms import AtomSet, RowKey
    from b2p.hazard import Adu, Atoms, RDevTerms
    from b2p.histograms import FinanceTerms, GeoCell, Histograms, Stratum
    from b2p.rdev import RDevPath

    kinds = (AtomSet, RowKey, Adu, Atoms, RDevTerms, FinanceTerms, GeoCell,
             Histograms, Stratum, RDevPath)  # fmt: skip
    return {f"{k.__module__}.{k.__qualname__}": k for k in kinds}


def _is_namedtuple(x: object) -> bool:
    return isinstance(x, tuple) and hasattr(type(x), "_fields")


def encode(value: Any) -> tuple[bytes, list[np.ndarray]]:
    """Return value as a canonical JSON tree (bytes) and its arrays, in order.

    Floats keep their exact bits (hex), dict keys of any kind and their order, tuples
    and NumPy scalar types; a dataclass or NamedTuple must be on the allowlist and an
    object array is refused (TypeError), so nothing needs a pickle to come back.
    """
    allowed = _allowed()
    arrays: list[np.ndarray] = []

    def enc(x: Any) -> Any:
        if x is None or isinstance(x, (bool, str)):
            return x
        if isinstance(x, np.ndarray):
            if x.dtype.hasobject:
                raise TypeError("checkpoint: an object array cannot be stored")
            x = np.ascontiguousarray(x)
            if x.size >= _SPARSE_MIN and x.dtype.itemsize in (1, 2, 4, 8):
                bits = x.reshape(-1).view(f"u{x.dtype.itemsize}")
                if np.count_nonzero(bits) * 8 < bits.size:
                    at = np.flatnonzero(bits)
                    arrays.append(at)
                    arrays.append(x.reshape(-1)[at])
                    return {"$z": [x.dtype.str, list(x.shape), len(arrays) - 2]}
            arrays.append(x)
            return {"$a": len(arrays) - 1}
        if isinstance(x, np.generic):
            if isinstance(x, np.bool_):
                return {"$s": "bool", "v": bool(x)}
            if x.dtype.hasobject:
                raise TypeError("checkpoint: an object scalar cannot be stored")
            raw = base64.b64encode(np.asarray(x).tobytes()).decode()
            return {"$s": x.dtype.str, "b": raw}
        if isinstance(x, int):
            return x
        if isinstance(x, float):
            return {"$f": x.hex()}
        name = f"{type(x).__module__}.{type(x).__qualname__}"
        if _is_namedtuple(x):
            if allowed.get(name) is not type(x):
                raise TypeError(f"checkpoint: class {name} is not on the allowlist")
            return {"$n": name, "v": [enc(v) for v in cast(tuple[Any, ...], x)]}
        if isinstance(x, tuple):
            return {"$t": [enc(v) for v in x]}
        if isinstance(x, list):
            return [enc(v) for v in x]
        if isinstance(x, dict):
            return {"$d": [[enc(k), enc(v)] for k, v in x.items()]}
        if dataclasses.is_dataclass(x) and not isinstance(x, type):
            if allowed.get(name) is not type(x):
                raise TypeError(f"checkpoint: class {name} is not on the allowlist")
            fields = {
                f.name: enc(getattr(x, f.name))
                for f in dataclasses.fields(x)
                if f.init  # init=False fields are caches, made fresh on read
            }
            return {"$c": name, "f": fields}
        raise TypeError(f"checkpoint: a {name} cannot be stored")

    tree = enc(value)
    body = json.dumps(tree, separators=(",", ":"), allow_nan=False).encode()
    return body, arrays


def decode(tree: bytes, arrays: Sequence[np.ndarray]) -> Any:
    """Return the value encode gave tree and arrays for; a class off the allowlist
    or a malformed tree raises ValueError."""
    allowed = _allowed()

    def cls_of(name: Any) -> type:
        if not isinstance(name, str) or name not in allowed:
            raise ValueError(f"checkpoint: class {name!r} is not on the allowlist")
        return allowed[name]

    def dec(x: Any) -> Any:
        if x is None or isinstance(x, (bool, str, int)):
            return x
        if isinstance(x, list):
            return [dec(v) for v in x]
        if not isinstance(x, dict) or len(x) not in (1, 2):
            raise ValueError("checkpoint: malformed tree")
        if "$a" in x:
            return arrays[int(x["$a"])]
        if "$z" in x:
            dtype_s, shape, at = x["$z"]
            dtype = np.dtype(str(dtype_s))
            if dtype.hasobject:
                raise ValueError("checkpoint: an object array")
            out = np.zeros(int(np.prod(shape, dtype=np.int64)), dtype=dtype)
            out[arrays[int(at)]] = arrays[int(at) + 1]
            return out.reshape([int(n) for n in shape])
        if "$f" in x:
            return float.fromhex(str(x["$f"]))
        if "$s" in x:
            if x["$s"] == "bool":
                return np.bool_(bool(x["v"]))
            dtype = np.dtype(str(x["$s"]))
            if dtype.hasobject:
                raise ValueError("checkpoint: an object scalar")
            return np.frombuffer(base64.b64decode(x["b"]), dtype=dtype)[0]
        if "$t" in x:
            return tuple(dec(v) for v in x["$t"])
        if "$d" in x:
            return {dec(k): dec(v) for k, v in x["$d"]}
        if "$n" in x:
            return cls_of(x["$n"])(*(dec(v) for v in x["v"]))
        if "$c" in x:
            cls = cls_of(x["$c"])
            got = {k: dec(v) for k, v in dict(x["f"]).items()}
            obj: Any = object.__new__(cls)
            for f in dataclasses.fields(cls):
                if f.name in got:
                    value = got[f.name]
                elif f.default_factory is not dataclasses.MISSING:
                    value = f.default_factory()
                elif f.default is not dataclasses.MISSING:
                    value = f.default
                else:
                    raise ValueError(f"checkpoint: {x['$c']} lacks {f.name}")
                object.__setattr__(obj, f.name, value)
            return obj
        raise ValueError("checkpoint: malformed tree")

    try:
        return dec(json.loads(tree))
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
        raise ValueError(f"checkpoint: malformed tree ({e})") from e


# --- the file -----------------------------------------------------------------------


def _body(payload: Any) -> bytes:
    tree, arrays = encode(payload)
    buf = _io.BytesIO()
    named: dict[str, Any] = {_TREE: np.frombuffer(tree, dtype=np.uint8)}
    named |= {f"a{i}": a for i, a in enumerate(arrays)}
    np.savez(buf, allow_pickle=False, **named)  # uncompressed (lead (c))
    return buf.getvalue()


def write(ck: Path, run_id: str, fips: Sequence[str], payload: Any) -> Path:
    """Write the chunk's checkpoint whole (io.atomic_write) and return its path."""
    body = _body(payload)
    head = {
        "format": FORMAT,
        "run_hash": run_id,
        "fips": list(fips),
        "code_id": code_id(),
        "body_sha256": hashlib.sha256(body).hexdigest(),
        "body_bytes": len(body),
    }
    raw = json.dumps(head, sort_keys=True, separators=(",", ":")).encode()
    path = chunk_file(ck, fips)
    atomic_write(path, MAGIC + len(raw).to_bytes(8, "big") + raw + body)
    return path


def _split(data: bytes) -> tuple[dict[str, Any], bytes]:
    if not data.startswith(MAGIC) or len(data) < len(MAGIC) + 8:
        raise ValueError("not a checkpoint file")
    at = len(MAGIC)
    n = int.from_bytes(data[at : at + 8], "big")
    head = json.loads(data[at + 8 : at + 8 + n])
    if not isinstance(head, dict):
        raise ValueError("bad header")
    return head, data[at + 8 + n :]


def header(path: Path) -> dict[str, Any]:
    """Return a checkpoint file's header (no checks)."""
    return _split(path.read_bytes())[0]


def read(ck: Path, run_id: str, fips: Sequence[str]) -> Any | None:
    """Return the chunk's payload, or None when there is no whole checkpoint of this
    run, these fips and this engine code (a missing, partial, foreign or corrupt
    file is never read; the reason is logged)."""
    path = chunk_file(ck, fips)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as e:
        log.warning("checkpoint %s not read: %s", path.name, e)
        return None
    try:
        head, body = _split(data)
        why = None
        if head.get("format") != FORMAT:
            why = f"format {head.get('format')!r}"
        elif head.get("run_hash") != run_id:
            why = "another run hash"
        elif head.get("fips") != list(fips):
            why = f"fips {head.get('fips')!r}"
        elif head.get("code_id") != code_id():
            why = "other engine code"
        elif head.get("body_bytes") != len(body):
            why = "partial body"
        elif head.get("body_sha256") != hashlib.sha256(body).hexdigest():
            why = "body sha256 differs"
        if why is not None:
            log.warning("checkpoint %s ignored: %s", path.name, why)
            return None
        with np.load(_io.BytesIO(body), allow_pickle=False) as z:
            tree = z[_TREE].tobytes()
            arrays = [z[f"a{i}"] for i in range(len(z.files) - 1)]
        return decode(tree, arrays)
    except (ValueError, OSError, KeyError, EOFError) as e:
        log.warning("checkpoint %s ignored: %s", path.name, e)
        return None


def file_shas(root: Path) -> dict[str, str]:
    """Return the sha256 of every file under root by relative path (a checkpoint
    names the deterministic folder it was built from with these)."""
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            out[p.relative_to(root).as_posix()] = hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
    return out


def link_tree(src: Path, dst: Path) -> None:
    """Make dst a copy of folder src by hard links (a copy where links fail)."""
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        target = dst / rel
        if p.is_symlink():
            raise ValueError(f"refused: {p} is a symbolic link")
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(p, target)
        except OSError:
            shutil.copy2(p, target)


# --- the shared folder: identical runs hold it, the last one out removes it ---------

INUSE = ".inuse"  # every live run of the folder holds a shared flock on this file


def hold(ck: Path) -> int:
    """Make ck if needed and hold it for this run: a shared flock on ck/.inuse (an
    open file descriptor, released when it closes or the process dies). Identical
    runs share ck; a holder is never left holding a folder another removed."""
    while True:
        ck.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(ck / INUSE, os.O_RDWR | os.O_CREAT, 0o644)
        except FileNotFoundError:  # removed between the mkdir and the open
            continue
        fcntl.flock(fd, fcntl.LOCK_SH)
        try:
            if os.stat(ck / INUSE).st_ino == os.fstat(fd).st_ino:
                return fd
        except FileNotFoundError:
            pass
        os.close(fd)  # the folder went before the lock: make it again


def _remove_if_alone(ck: Path, fd: int) -> bool:
    """Remove ck when no other run holds it (a non-blocking exclusive flock on the
    held .inuse); True when removed."""
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
            return False  # another identical run still works in it
        raise
    return _rmtree(ck)


# Live test 2026-11-30 BUG-32 item 6: a sync client (Dropbox) can make one rmtree
# fail (a file appears or is held while the folder is removed). Waits between tries
# only after a failure, so a removal that works costs nothing more.
_RM_WAITS = (0.05, 0.2, 0.5)


def _rmtree(ck: Path) -> bool:
    """Remove ck, trying again briefly after a failure; True when it is gone. A folder
    still there after the last try is logged as a warning naming its path (the next
    run start sweeps it, see sweep)."""
    err: OSError | None = None
    for wait in (0.0, *_RM_WAITS):
        if wait:
            time.sleep(wait)
        try:
            shutil.rmtree(ck)
        except FileNotFoundError:
            return True
        except OSError as e:
            err = e
            continue
        if not os.path.lexists(ck):
            return True
    if not os.path.lexists(ck):
        return True
    log.warning("checkpoint folder %s not removed: %s", ck, err)
    return False


def release(ck: Path, fd: int, remove: bool) -> None:
    """Let go of ck; with remove (the run published), remove it unless another
    identical run still holds it (that run removes it when it ends)."""
    try:
        if remove:
            _remove_if_alone(ck, fd)
    finally:
        os.close(fd)


# --- the sweep (lead decision (b)) --------------------------------------------------


def sweep_days(env: Mapping[str, str] | None = None) -> float:
    """Return the sweep age in days: B2P_CHECKPOINT_SWEEP_DAYS, default 7; a value
    that is not a positive finite number raises ValueError naming the variable."""
    text = (os.environ if env is None else env).get(SWEEP_ENV, "").strip()
    if not text:
        return float(DEFAULT_SWEEP_DAYS)
    try:
        days = float(text)
    except ValueError:
        days = math.nan
    if not (math.isfinite(days) and days > 0):
        raise ValueError(f"{SWEEP_ENV} must be a positive number of days: {text!r}")
    return days


def _newest(path: Path) -> float:
    newest = path.lstat().st_mtime
    for p in path.rglob("*"):
        newest = max(newest, p.lstat().st_mtime)
    return newest


def sweep(
    out: Path, env: Mapping[str, str] | None = None,
    now: Callable[[], float] = time.time,
) -> list[str]:  # fmt: skip
    """Remove the checkpoint folders in out whose newest file is older than the
    sweep age, and at any age the folder of a run that finished (its run folder
    out/<run_id> exists, the rule release uses; live test 2026-11-30 BUG-32 item 6);
    return their names. A folder a live run holds is never removed. Nothing else in
    out is touched."""
    limit = now() - sweep_days(env) * 86400.0
    removed: list[str] = []
    try:
        entries = sorted(os.scandir(out), key=lambda e: e.name)
    except FileNotFoundError:
        return removed
    for e in entries:
        if not e.name.startswith(PREFIX):
            continue
        st = e.stat(follow_symlinks=False)
        if not stat.S_ISDIR(st.st_mode):
            continue
        path = Path(e.path)
        try:
            finished = os.path.isdir(out / e.name[len(PREFIX) :])
            if not finished and _newest(path) >= limit:
                continue
            fd = os.open(path / INUSE, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                if _remove_if_alone(path, fd):  # never a folder a live run holds
                    removed.append(e.name)
            finally:
                with contextlib.suppress(OSError):
                    os.close(fd)
        except OSError as err:
            log.warning("checkpoint folder %s not swept: %s", e.name, err)
    return removed
