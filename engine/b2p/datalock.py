"""This module keeps data.lock and the immutable data generations readers pin (ARCH-3).

data.lock holds one row per source and county (06-DESIGN D-2.3), append only, in
canonical JSON; data/objects/<layer>/<sha>/ holds immutable layer data, data/gen/
<lock_sha>/ maps each layer to its object by relative symbolic links, and data/current
points at one generation and is swapped atomically. Session V03 made it, with b2p data
verify and b2p data adopt; b2p.retention uses replace_path and gen_lock for gc.
"""

from __future__ import annotations

import datetime as dt
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from b2p.download import REPO, data_dir, snapshot_of
from b2p.io import atomic_write, move_dir, spawn
from b2p.manifests import (
    CountyFips,
    LayerManifest,
    LicenceClass,
    Snapshot,
    classify_licence,
    error_lines,
)
from b2p.rules import Hex64, HttpsUrl, Slug

if TYPE_CHECKING:
    import duckdb

SCHEMA_VERSION: Literal[1] = 1
NOT_FOUND: Literal["NOT FOUND"] = "NOT FOUND"
CURRENT = "current"  # data/current -> gen/<lock_sha>
GEN = "gen"
OBJECTS = "objects"
_GEN_LOCK = ".gen.lock"  # held while a fetch or adopt changes gen and current
_REFUSED_CLASSES: frozenset[str] = frozenset({"refused", "unclassified"})
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_CURRENT_TARGET = re.compile(r"gen/([0-9a-f]{64})")
_OBJECT_TARGET = re.compile(r"\.\./\.\./objects/([a-z0-9][a-z0-9-]*)/([0-9a-f]{64})")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CHUNK = 1 << 20  # bytes read at a time while fingerprinting


class LockError(ValueError):
    """data.lock refused a write, or a data generation cannot be made or read."""


class LockRow(BaseModel):
    """One source and county as fetched; county_fips None is a statewide file."""

    model_config = _STRICT

    source: Slug
    county_fips: CountyFips | None
    url: HttpsUrl
    last_edit_date: dt.date | Literal["NOT FOUND"]
    rows: int = Field(ge=0)
    distinct_ids: int = Field(ge=0)
    sha256: Hex64
    licence_text: str = Field(min_length=1)
    licence_class: LicenceClass
    fetched_at: dt.datetime

    @field_validator("fetched_at")
    @classmethod
    def _utc(cls, value: dt.datetime) -> dt.datetime:
        if value.utcoffset() != dt.timedelta(0):
            raise ValueError("fetched_at must be a UTC time")
        return value


class DataLock(BaseModel):
    model_config = _STRICT

    schema_version: Literal[1]
    entries: list[LockRow]


def lock_path() -> Path:
    """Return data.lock: B2P_DATA_LOCK (tests set it), else <repo>/data.lock."""
    value = os.environ.get("B2P_DATA_LOCK", "").strip()
    return Path(value).expanduser() if value else REPO / "data.lock"


def canonical_bytes(lock: DataLock) -> bytes:
    """Return the one byte form of a lock: sorted keys, two space indent, rows in
    append order, UTF-8, a final newline."""
    text = json.dumps(
        lock.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=False
    )
    return (text + "\n").encode("utf-8")


def _empty() -> DataLock:
    return DataLock(schema_version=SCHEMA_VERSION, entries=[])


def _parse(body: bytes, name: str) -> DataLock:
    try:
        return DataLock.model_validate_json(body)
    except ValidationError as err:
        raise LockError(f"cannot read {name}: {'; '.join(error_lines(err))}") from None


def read_lock(path: Path) -> DataLock:
    """Return the lock in path, or an empty lock when the file does not exist."""
    try:
        body = path.read_bytes()
    except FileNotFoundError:
        return _empty()
    return _parse(body, str(path))


def current_lock_sha(path: Path) -> str:
    """Return the sha256 of the lock file's bytes (of the empty lock when absent)."""
    try:
        body = path.read_bytes()
    except FileNotFoundError:
        body = canonical_bytes(_empty())
    return hashlib.sha256(body).hexdigest()


def _label(row: LockRow) -> str:
    return f"{row.source} {row.county_fips or 'statewide'}"


def row_problems(row: LockRow) -> list[str]:
    """Return why a row may not stand in data.lock: a class that is not the class of
    its licence text, or a refused or unclassified class (fail closed)."""
    problems = []
    found = classify_licence(row.licence_text)
    if found != row.licence_class:
        problems.append(
            f"licence_class {row.licence_class} but the licence text classes as {found}"
        )
    if row.licence_class in _REFUSED_CLASSES:
        problems.append(
            f"licence class {row.licence_class} is refused in data.lock (fail closed)"
        )
    return problems


def check_append_only(old: DataLock, new: DataLock) -> None:
    """Raise LockError when new does not start with every row of old, unchanged."""
    for i, was in enumerate(old.entries):
        if i >= len(new.entries) or new.entries[i] != was:
            raise LockError(
                f"row {i} ({_label(was)}) of the previous data.lock was edited or "
                "removed; data.lock is append only"
            )


def current_rows(lock: DataLock) -> dict[tuple[str, str | None], LockRow]:
    """Return the latest row of each (source, county) in append order."""
    return {(r.source, r.county_fips): r for r in lock.entries}


def replace_path(src: Path, dst: Path) -> None:
    """Rename src (a folder, a finished file or a new symbolic link) over dst in one
    step and fsync dst's folder. Every rename and swap of data, run and gc folders goes
    through here (datalock, retention, pipeline, runs); since the V05a merge
    (2026-11-07) it is b2p.io.move_dir, the ARCH-6 writer that tools/call_lint.py
    allows. move_dir, not move_file: move_file fsyncs src, which follows a symbolic
    link (the current swap) and fails on a folder."""
    move_dir(src, dst)


def write_atomic_bytes(path: Path, body: bytes) -> None:
    """Write body to path whole (b2p.io.atomic_write: temp file, fsync, rename, folder
    fsync), making path's folder first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, body)


def write_lock(path: Path, lock: DataLock) -> str:
    """Write lock to path atomically and return its sha256; refuse a row with a
    problem and any edit or removal of a row already in the file."""
    for row in lock.entries:
        if problems := row_problems(row):
            raise LockError(f"data.lock row {_label(row)}: {'; '.join(problems)}")
    check_append_only(read_lock(path), lock)
    body = canonical_bytes(lock)
    write_atomic_bytes(path, body)
    return hashlib.sha256(body).hexdigest()


def _same(a: LockRow | None, b: LockRow) -> bool:
    """Return True when two rows differ at most in fetched_at."""
    return a is not None and a.model_copy(update={"fetched_at": b.fetched_at}) == b


def _appended(
    path: Path, rows: Sequence[LockRow], forced: Sequence[LockRow] = ()
) -> tuple[DataLock | None, str]:
    """Return the lock with rows appended (None when every row is unchanged) and the
    sha256 it will have; nothing is written. forced rows are appended changed or not
    (a re-fetch that needs a new generation, see commit_fetch); the other rows only
    when they changed (V15: a vintage extra row is never forced)."""
    lock = read_lock(path)
    now = current_rows(lock)
    kept = [r for r in rows if not _same(now.get((r.source, r.county_fips)), r)]
    new = [*forced, *kept]
    for row in new:
        if problems := row_problems(row):
            raise LockError(f"data.lock row {_label(row)}: {'; '.join(problems)}")
    if not new:
        return None, current_lock_sha(path)
    grown = DataLock(schema_version=SCHEMA_VERSION, entries=[*lock.entries, *new])
    return grown, hashlib.sha256(canonical_bytes(grown)).hexdigest()


def append_rows(path: Path, rows: Sequence[LockRow]) -> str:
    """Append the rows that changed since the current row of their source and county
    and return the lock's sha256; an unchanged row adds nothing."""
    grown, sha = _appended(path, rows)
    return sha if grown is None else write_lock(path, grown)


@dataclass(frozen=True)
class Pin:
    """The generation data/current named when it was read; None fields mean legacy."""

    lock_sha: str | None
    gen: Path | None


# Review round 5 (BUG-3): on APFS os.readlink(data/current) fails with EINVAL now and
# then while _swap_current renames a new link over it (the checkers saw 7840 of
# 886765 reads fail; one retry always read the new link in V03's probe). The rename
# is atomic, so ENOENT never shows a gap and is not retried: no data/current means
# legacy data. A link that still reads EINVAL after these tries is not a link.
_READLINK_TRIES = 50
_READLINK_SPIN = 10  # tries before each retry also sleeps _READLINK_SLEEP_S
_READLINK_SLEEP_S = 0.001


def _read_current(link: Path) -> str | None:
    """Return data/current's target, None when it does not exist; retry EINVAL."""
    for attempt in range(_READLINK_TRIES):
        try:
            return os.readlink(link)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno != errno.EINVAL or attempt == _READLINK_TRIES - 1:
                raise LockError(f"{link} is not a symbolic link: {exc}") from None
            if attempt >= _READLINK_SPIN:
                time.sleep(_READLINK_SLEEP_S)
    raise AssertionError("unreachable")  # the loop returns or raises


def pinned(data: Path | None = None) -> Pin:
    """Read data/current once; a reader resolves every layer through this pin."""
    root = data or data_dir()
    target = _read_current(root / CURRENT)
    if target is None:
        return Pin(None, None)
    match = _CURRENT_TARGET.fullmatch(target)
    if match is None:
        raise LockError(f"data/current points at {target!r}, not gen/<lock sha>")
    return Pin(match[1], root / GEN / match[1])


def layer_dir(layer_id: str, data: Path | None = None, pin: Pin | None = None) -> Path:
    """Return the folder to read a layer from: its immutable object when the pinned
    generation has the layer, else the legacy data/<layer> folder."""
    root = data or data_dir()
    if _SLUG.fullmatch(layer_id) is None:
        raise ValueError(f"{layer_id!r} is not a layer id (lowercase slug)")
    at = pinned(root) if pin is None else pin
    if at.gen is None:
        return root / layer_id
    try:
        target = os.readlink(at.gen / layer_id)
    except FileNotFoundError:
        if not at.gen.is_dir():
            raise LockError(f"data/current points at a missing {at.gen}") from None
        return root / layer_id
    match = _OBJECT_TARGET.fullmatch(target)
    if match is None or match[1] != layer_id:
        raise LockError(f"{at.gen / layer_id} points at {target!r}, not its object")
    return root / OBJECTS / layer_id / match[2]


def gen_entries(gen: Path | None) -> dict[str, str]:
    """Return layer id -> object sha256 of a generation folder ({} for None)."""
    if gen is None:
        return {}
    found: dict[str, str] = {}
    for entry in os.scandir(gen):
        match = _OBJECT_TARGET.fullmatch(os.readlink(entry.path))
        if match is None or match[1] != entry.name:
            raise LockError(f"{entry.path} does not point at an object of its layer")
        found[entry.name] = match[2]
    return found


@contextmanager
def gen_lock(root: Path, shared: bool = False) -> Iterator[None]:
    """Hold the data folder's generation lock; fetch, adopt and gc take it exclusive
    and wait for each other, so gc never sees a generation half made or swapped.
    build_store takes it shared while it pins data/current and swaps in the store,
    so gc cannot free the generation the new store names (review round 4, F5)."""
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / _GEN_LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _link(entries: dict[str, str], folder: Path, names: Sequence[str]) -> None:
    for name in names:
        os.symlink(f"../../{OBJECTS}/{name}/{entries[name]}", folder / name)


def _make_gen(root: Path, lock_sha: str, entries: dict[str, str]) -> None:
    """Make data/gen/<lock_sha> for entries. An existing generation is never changed
    for a layer it has; only a layer it lacks (read from its legacy folder until
    then, with the same bytes) may be added."""
    final = root / GEN / lock_sha
    if final.is_dir():
        have = gen_entries(final)
        clash = sorted(k for k, v in have.items() if entries.get(k, v) != v)
        if clash or set(have) - set(entries):
            raise LockError(
                f"{final} already maps {', '.join(clash or sorted(have))} to other "
                "objects; a generation never changes"
            )
        _link(entries, final, sorted(set(entries) - set(have)))
        return
    (root / GEN).mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".tmp-", dir=root / GEN))
    try:
        _link(entries, tmp, sorted(entries))
        replace_path(tmp, final)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _swap_current(root: Path, lock_sha: str) -> None:
    """Point data/current at gen/<lock_sha> with one rename of a new link."""
    link, target = root / CURRENT, f"{GEN}/{lock_sha}"
    with suppress(FileNotFoundError):
        if os.readlink(link) == target:
            return
    tmp = root / f".current-{uuid.uuid4().hex}"
    os.symlink(target, tmp)
    try:
        replace_path(tmp, link)  # fsyncs root
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def publish_generation(
    root: Path, lock_sha: str, folders: dict[str, tuple[Path, str]]
) -> None:
    """Publish each finished layer folder as data/objects/<layer>/<sha>, make
    data/gen/<lock_sha> naming them and point data/current at it. Session V20 WP3b
    made it for the derived fit-year data folder (b2p.fit_year), whose data.lock is
    its own file; the folders are moved, an object already there is kept."""
    with gen_lock(root):
        entries = {}
        for layer_id, (folder, sha) in folders.items():
            _publish_object(root, layer_id, folder, sha)
            entries[layer_id] = sha
        _make_gen(root, lock_sha, entries)
        _swap_current(root, lock_sha)


def _publish_object(root: Path, layer_id: str, folder: Path, sha: str) -> Path:
    """Move folder to data/objects/<layer>/<sha>; an object with that sha already
    holds the same bytes, so folder is then dropped."""
    dest = root / OBJECTS / layer_id / sha
    if dest.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    replace_path(folder, dest)
    return dest


def _id_columns(join_key: str, names: Sequence[str]) -> list[str]:
    """Return the columns a join key text names, in order, without geometry."""
    found: list[str] = []
    for word in _IDENTIFIER.findall(join_key):
        if word in names and word != "geometry" and word not in found:
            found.append(word)
    return found


def distinct_ids(files: Sequence[Path], join_key: str) -> int:
    """Return the number of distinct join keys (rows without a null key part) in the
    files; when the join key text names no column of the files, every row counts."""
    import pyarrow as pa  # type: ignore[import-untyped]  # loaded when used
    import pyarrow.compute as pc  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    columns = _id_columns(join_key, pq.read_schema(files[0]).names)
    if not columns:
        return sum(int(pq.read_metadata(f).num_rows) for f in files)
    table = pa.concat_tables(pq.read_table(f, columns=columns) for f in files)
    if len(columns) == 1:
        return int(pc.count_distinct(table[columns[0]], mode="only_valid").as_py())
    return int(table.drop_null().group_by(columns).aggregate([]).num_rows)


def _county_scopes(folder: Path, layer_id: str) -> list[tuple[str | None, Path]]:
    """Return (county FIPS or None for statewide, folder to fingerprint) per county."""
    from b2p.store import COUNTY_FIPS, partitions  # store imports this module

    if (folder / f"{layer_id}.parquet").is_file():
        return [(None, folder)]
    scopes: list[tuple[str | None, Path]] = []
    for part in partitions(folder):
        co_no = int(part.parent.name.removeprefix("co_no="))
        scopes.append((COUNTY_FIPS[co_no], part.parent))
    return scopes


def _fingerprint(
    folder: Path, scopes: Sequence[Path], date: dt.date
) -> tuple[Snapshot, dict[Path, Snapshot]]:
    """Return snapshot_of(folder) and snapshot_of(scope) for each scope inside it,
    reading every Parquet file once (the same scheme as download.snapshot_of)."""
    import pyarrow.parquet as pq  # loaded when used

    whole, rows = hashlib.sha256(), 0
    parts = {scope: (hashlib.sha256(), [0]) for scope in scopes}
    files = sorted(
        (p.relative_to(folder).as_posix(), p) for p in folder.rglob("*.parquet")
    )
    for rel, path in files:
        if not path.is_file():
            continue
        mine = [
            (h, c, path.relative_to(s).as_posix())
            for s, (h, c) in parts.items()
            if path.is_relative_to(s)
        ]
        head = path.stat().st_size.to_bytes(8, "big")
        whole.update(rel.encode("utf-8") + b"\0" + head)
        for hasher, _, own in mine:
            hasher.update(own.encode("utf-8") + b"\0" + head)
        with path.open("rb") as handle:
            while chunk := handle.read(_CHUNK):
                whole.update(chunk)
                for hasher, _, _ in mine:
                    hasher.update(chunk)
        count = int(pq.read_metadata(path).num_rows)
        rows += count
        for _, counter, _ in mine:
            counter[0] += count
    made = {
        s: Snapshot(date=date, sha256=h.hexdigest(), rows=c[0])
        for s, (h, c) in parts.items()
    }
    return Snapshot(date=date, sha256=whole.hexdigest(), rows=rows), made


def _lock_rows(
    layer_id: str,
    manifest: LayerManifest,
    date: dt.date | None,
    scopes: Sequence[tuple[str | None, Path]],
    prints: dict[Path, Snapshot],
) -> list[LockRow]:
    """Return one lock row per county the fetch wrote."""
    if manifest.source_url is None:
        raise LockError(
            f"the {layer_id} manifest has no source_url; a data.lock row needs one"
        )
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    rows = []
    for fips, scope in scopes:
        files = sorted(scope.rglob("*.parquet"))
        rows.append(
            LockRow(
                source=layer_id,
                county_fips=fips,
                url=manifest.source_url,
                last_edit_date=NOT_FOUND if date is None else date,
                rows=prints[scope].rows,
                distinct_ids=distinct_ids(files, manifest.join_key) if files else 0,
                sha256=prints[scope].sha256,
                licence_text=manifest.license,
                licence_class=classify_licence(manifest.license),
                fetched_at=now,
            )
        )
    return rows


def refuse_licence(layer_id: str, licence: str) -> None:
    """Raise LockError before a fetch commits when data.lock would refuse its rows."""
    found = classify_licence(licence)
    if found in _REFUSED_CLASSES:
        raise LockError(
            f"refused: the {layer_id} licence text classes as {found}; data.lock "
            "takes no refused or unclassified licence (fail closed)"
        )


def commit_fetch(
    layer_id: str,
    scratch: Path,
    counties: list[int] | None,
    manifest: LayerManifest,
    date: dt.date | None,
    data: Path | None = None,
    extra_rows: Sequence[LockRow] = (),
) -> tuple[Path, Snapshot]:
    """Turn a finished fetch in scratch into the layer's new object; return the
    object folder and its snapshot (dated date, else today).

    extra_rows (Session V11b) are the rows of the vintage objects inside the layer
    (b2p.vintage.lock_rows), each sourced <layer>-<vintage>; they are appended in the
    same one write as the layer's own rows, so both are there or neither is.

    With counties given, the other counties' partitions of the current folder are hard
    linked in, never copied. Then the object is published, the lock rows of the
    fetched counties are appended, a generation for the new lock sha is made (other
    layers keep their objects) and data/current is swapped to it. date is the source's
    last edit date (None: NOT FOUND). A reader that pinned the old generation keeps
    reading its old objects, which this never changes.
    """
    root = data or data_dir()
    refuse_licence(layer_id, manifest.license)
    if manifest.source_url is None:
        raise LockError(
            f"the {layer_id} manifest has no source_url; a data.lock row needs one"
        )
    for extra in extra_rows:
        if not extra.source.startswith(f"{layer_id}-"):
            raise LockError(f"row {extra.source} is not a vintage of {layer_id}")
    path = lock_path()
    with gen_lock(root):
        pin = pinned(root)
        scopes = _county_scopes(scratch, layer_id)
        if counties is not None:
            old = layer_dir(layer_id, root, pin)
            for part in sorted(old.glob("co_no=*")) if old.is_dir() else []:
                if not (scratch / part.name).exists():
                    shutil.copytree(part, scratch / part.name, copy_function=os.link)
        snap, prints = _fingerprint(
            scratch, [s for _, s in scopes], date or dt.date.today()
        )
        own = _lock_rows(layer_id, manifest, date, scopes, prints)
        rows = [*own, *extra_rows]
        grown, lock_sha = _appended(path, rows)
        final = root / GEN / lock_sha
        if (
            grown is None
            and final.is_dir()
            and gen_entries(final).get(layer_id) != snap.sha256
        ):
            # The rows are unchanged but gen/<lock_sha> maps another object for this
            # layer (an adopt of stale legacy data) or none (pinned readers then read
            # the legacy folder). A generation never changes, so record the re-fetch
            # as new rows: the lock sha and the generation are new (V11a-fix). Only
            # the layer's own rows are forced; unchanged vintage extras keep the
            # dedupe, so a re-fetch adds no duplicate vintage rows (V15).
            grown, lock_sha = _appended(path, extra_rows, forced=own)
        entries = gen_entries(pin.gen) | {layer_id: snap.sha256}
        obj = _publish_object(root, layer_id, scratch, snap.sha256)
        _make_gen(root, lock_sha, entries)
        if grown is not None:
            write_lock(path, grown)
        _swap_current(root, lock_sha)
    return obj, snap


def append_lock_only(rows: Sequence[LockRow], data: Path | None = None) -> str:
    """Append rows of lock-only sources (D-2.3: no layer object, nothing shipped) and
    return the lock sha. Session V11a made it. When data/current names a generation,
    a generation for the new lock sha with the same layer objects is made first and
    data/current is swapped to it after the write, so verify_lock still agrees."""
    root = data or data_dir()
    path = lock_path()
    with gen_lock(root):
        pin = pinned(root)
        grown, lock_sha = _appended(path, rows)
        if grown is None:
            # The rows are in data.lock already. If data/current still names an
            # older lock (rows once appended without a generation, V07b), make the
            # generation of this lock with the same objects and move current to it.
            if pin.gen is not None and pin.lock_sha != lock_sha:
                _make_gen(root, lock_sha, gen_entries(pin.gen))
                _swap_current(root, lock_sha)
            return lock_sha
        if pin.gen is not None:
            _make_gen(root, lock_sha, gen_entries(pin.gen))
        write_lock(path, grown)
        if pin.gen is not None:
            _swap_current(root, lock_sha)
    return lock_sha


def adopt(
    data: Path | None = None,
    layers: Path | None = None,
    skipped: list[str] | None = None,
) -> list[str]:
    """Move every known layer's legacy data/<layer> folder into an object by hard
    links (no copy, legacy folder kept) and point data/current at a generation that
    holds them; data.lock gets no row (rows come from fetches). Return the adopted
    layer ids; a layer already in the current generation is left alone. A legacy
    folder whose data disagrees with the layer's current data.lock rows (other
    sha256 or row count, or a county missing) is not adopted, since the generation
    is named for that lock; it stays legacy, `b2p data verify` keeps reporting it,
    and a line "<layer>: <problems>; ..." is appended to skipped (V11a-fix). When
    data/current names an older lock than data.lock (lock-only rows appended without
    a generation), the generation of the current lock is made with the same objects
    and data/current moved to it, even if no layer is adopted (V07b)."""
    from b2p.registry import scan  # registry imports this module
    from b2p.store import scratch_folder

    root = data or data_dir()
    with gen_lock(root):
        pin = pinned(root)
        entries = gen_entries(pin.gen)
        current = current_rows(read_lock(lock_path())).values()
        adopted = []
        for state in scan(layers):
            legacy = root / state.id
            if state.id in entries or legacy.is_symlink() or not legacy.is_dir():
                continue
            if not any(legacy.rglob("*.parquet")):
                continue
            work = scratch_folder(root, f"adopt-{state.id}-")
            try:
                copy = work / state.id
                shutil.copytree(legacy, copy, copy_function=os.link, symlinks=True)
                # One read: the object sha and every county print together.
                scopes = _county_scopes(copy, state.id)
                snap, prints = _fingerprint(
                    copy, [s for _, s in scopes], dt.date.today()
                )
                by_fips = {fips: prints[scope] for fips, scope in scopes}
                stale = [
                    p
                    for row in current
                    if row.source == state.id
                    for p in _print_problems(row, by_fips, legacy)
                ]
                if not stale:
                    _publish_object(root, state.id, copy, snap.sha256)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            if stale:
                if skipped is not None:
                    skipped.append(
                        f"{state.id}: {'; '.join(stale)}; not adopted, run "
                        f"b2p data fetch {state.id}"
                    )
                continue
            sha = snap.sha256
            entries[state.id] = sha
            adopted.append(state.id)
        lock_sha = current_lock_sha(lock_path())
        # Also when nothing is adopted: data/current may name an older lock because
        # lock-only rows were appended without a generation (V07b, the V06/V07 geo
        # rows); the generation of the current lock then gets the same objects.
        if adopted or (pin.gen is not None and pin.lock_sha != lock_sha):
            _make_gen(root, lock_sha, entries)
            _swap_current(root, lock_sha)
    return adopted


def _print_problems(
    row: LockRow, by_fips: dict[str | None, Snapshot], folder: Path
) -> list[str]:
    """Return mismatches between a current row and the print of its scope (None:
    statewide) taken from folder; a scope with no print is missing."""
    label = _label(row)
    snap = by_fips.get(row.county_fips)
    if snap is None:
        return [f"{label}: data.lock has a row but {folder} has no data for it"]
    problems = []
    if snap.sha256 != row.sha256:
        problems.append(
            f"{label}: sha256 {snap.sha256[:12]} on disk but data.lock says "
            f"{row.sha256[:12]}"
        )
    if snap.rows != row.rows:
        problems.append(
            f"{label}: rows {snap.rows} on disk but data.lock says {row.rows}"
        )
    return problems


def lock_sha_of(con: duckdb.DuckDBPyConnection) -> str | None:
    """Return the lock sha in an open store's b2p_lock table; None for a legacy
    store (no table or a NULL row)."""
    import duckdb

    from b2p.store import LOCK_TABLE

    try:
        row = con.sql(f"SELECT lock_sha FROM {LOCK_TABLE}").fetchone()  # noqa: S608
    except duckdb.CatalogException:
        return None
    return None if row is None or row[0] is None else str(row[0])


def store_lock_sha(data: Path | None = None) -> str | None:
    """Return the lock sha the store was built from; None for a legacy store."""
    from b2p.store import connect

    con = connect(data)
    try:
        return lock_sha_of(con)
    finally:
        con.close()


def _head_lock() -> bytes | None:
    """Return git HEAD's copy of the repo data.lock, or None when there is none."""
    exe = shutil.which("git")
    if exe is None:
        return None
    try:
        # b2p.io.spawn: posix_spawn, not fork (V21, found by V23)
        got = spawn([exe, "-C", str(REPO), "show", "HEAD:data.lock"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return got.stdout if got.returncode == 0 else None


def _county_number(fips: str) -> int | None:
    from b2p.store import COUNTY_FIPS

    return next((n for n, f in COUNTY_FIPS.items() if f == fips), None)


def _local_problems(row: LockRow, root: Path, pin: Pin) -> list[str]:
    """Return mismatches between a current row and its local data (none when the
    layer's data is not here)."""
    folder = layer_dir(row.source, root, pin)
    if not folder.is_dir():
        return []
    return _folder_problems(row, folder)


def _folder_problems(row: LockRow, folder: Path) -> list[str]:
    """Return mismatches between a current row and the layer data in folder."""
    scope = folder
    if row.county_fips is not None:
        co_no = _county_number(row.county_fips)
        if co_no is None:
            return []
        scope = folder / f"co_no={co_no:02d}"
    label = _label(row)
    if not scope.is_dir():
        return [f"{label}: data.lock has a row but {scope} is missing"]
    try:
        snap = snapshot_of(scope, dt.date.today())
    except (OSError, ValueError) as exc:
        return [f"{label}: cannot read {scope}: {exc}"]
    problems = []
    if snap.sha256 != row.sha256:
        problems.append(
            f"{label}: sha256 {snap.sha256[:12]} on disk but data.lock says "
            f"{row.sha256[:12]}"
        )
    if snap.rows != row.rows:
        problems.append(
            f"{label}: rows {snap.rows} on disk but data.lock says {row.rows}"
        )
    return problems


def verify_lock(
    path: Path | None = None,
    data: Path | None = None,
    previous: Path | bytes | None = None,
    counties: Collection[str] | None = None,
) -> list[str]:
    """Return one plain line per problem of data.lock: unreadable, not canonical, a
    class that is not its text's class, a refused or unclassified row, an old row
    edited or removed against previous, data/current naming another lock, and every
    current row whose local data has another sha256 or row count.

    counties (county FIPS codes) limits the local data check to those counties'
    rows and the statewide rows: a statewide run of some counties keeps the committed
    rows of the other counties (Alachua's) in data.lock without their data. Every row
    is still checked for form, class and append only."""
    path = path or lock_path()
    root = data or data_dir()
    try:
        body = path.read_bytes()
        lock = _parse(body, str(path))
    except (OSError, LockError) as exc:
        text = str(exc) if isinstance(exc, LockError) else f"cannot read {path}: {exc}"
        return [text]
    problems = []
    if canonical_bytes(lock) != body:
        problems.append(
            f"{path.name} is not in canonical form (sorted keys, two space indent, "
            "final newline)"
        )
    for i, row in enumerate(lock.entries):
        problems += [f"row {i} ({_label(row)}): {p}" for p in row_problems(row)]
    if previous is not None:
        old = previous if isinstance(previous, bytes) else previous.read_bytes()
        try:
            check_append_only(_parse(old, "the previous data.lock"), lock)
        except LockError as exc:
            problems.append(str(exc))
    try:
        pin = pinned(root)
    except LockError as exc:
        return [*problems, str(exc)]
    sha = hashlib.sha256(body).hexdigest()
    if pin.lock_sha is not None and pin.lock_sha != sha:
        problems.append(
            f"data/current points at gen/{pin.lock_sha[:12]} but {path.name} has sha "
            f"{sha[:12]}; fetch or adopt again"
        )
    for row in current_rows(lock).values():
        if counties is not None and row.county_fips not in (None, *counties):
            continue
        try:
            problems += _local_problems(row, root, pin)
        except LockError as exc:
            problems.append(str(exc))
    from b2p.vintage import verify_rows  # vintage imports this module

    try:
        problems += verify_rows(lock, root, pin)
    except (LockError, ValueError, OSError) as exc:
        problems.append(f"vintage rows: {exc}")
    return problems


def head_previous() -> bytes | None:
    """Return git HEAD's data.lock when lock_path() is the repo's data.lock."""
    return _head_lock() if lock_path() == REPO / "data.lock" else None
