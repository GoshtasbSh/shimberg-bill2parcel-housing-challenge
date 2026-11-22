"""This module lets the same inputs give the same run (ARCH-4 FA2'): a run whose
folder <out>/<run_hash> already exists returns that folder after verifying it, and two
identical runs racing to publish end with one folder. Session V04 made it.

Each run builds in its own scratch folder .tmp-<run_hash>-<nonce> (the nonce is the
API job id, else a fresh uuid4), so a killed run's leftover never blocks a rerun.
verify_run_folder is the one check of an existing folder: manifest, run hash, every
output file's sha256, the ARCH-5 numeric fingerprint and the current store content;
any mismatch is a hard error and the folder is never written.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from b2p import retention

# A scratch nonce: lowercase hex, 8 to 64 characters (a job id and a uuid4 hex are
# 32). Checked with fullmatch before any path is built, so no "/", ".." or newline.
NONCE_RE = re.compile(r"[0-9a-f]{8,64}")
RUN_HASH_RE = re.compile(r"[0-9a-f]{64}")
# The current store content a caller already computed, by manifest input (role, key):
# ("parcels", "<chunk key>") and ("ceilings", "bebr_projections") for a simulation,
# ("parcels", None) for a deterministic run.
StoreHashes = Mapping[tuple[str, str | None], str]


# A store view the build wrote: SELECT * over a literal list of parquet files.
_VIEW_READ = re.compile(
    r"read_parquet\(main\.list_value\(((?:'(?:[^']|'')*'(?:, )?)+)\), "
    r"\(hive_partitioning = CAST\('f' AS BOOLEAN\)\)\)"
)
_LITERAL = re.compile(r"'((?:[^']|'')*)'")
# After those reads are taken out, a view naming any other way to read a file, or a
# string literal that looks like a path or URL, has inputs this check cannot list.
_OTHER_READ = re.compile(
    r"(?i)\b(\w*read\w*|\w*scan\w*|glob|attach|copy|install|load|import)\s*\("
)
_PATHLIKE = re.compile(
    r"(?i)'[^']*(?:[/\\]|://|\.(?:parquet|csv|tsv|json|ndjson|jsonl|gz|zst|xlsx|db"
    r"|duckdb|sqlite|txt|arrow|feather|ipc|shp|gpkg|geojson)\b)[^']*'"
)
STORE_PRINT = "sha256-store-v1"  # names how store_fingerprint digests


class ReuseError(ValueError):
    """An existing run folder with this run's name does not verify; never reused."""


def _file_sha(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def store_files(con: Any, data: Path) -> list[Path] | None:
    """Return every file an open store's views can read (b2p.duckdb and its .wal
    first, then each parquet file named in a view's read_parquet list, sorted), or
    None when a view reads in a way this cannot list."""
    from b2p.store import STORE

    sqls = [
        str(r[0])
        for r in con.sql(
            "SELECT sql FROM duckdb_views() WHERE NOT internal ORDER BY view_name"
        ).fetchall()
    ]
    paths: set[str] = set()
    for sql in sqls:
        for group in _VIEW_READ.findall(sql):
            paths.update(m.replace("''", "'") for m in _LITERAL.findall(group))
        rest = _VIEW_READ.sub("", sql)
        if _OTHER_READ.search(rest) or _PATHLIKE.search(rest):
            return None
    db = data / STORE
    files = [db]
    wal = db.with_name(db.name + ".wal")
    if wal.exists():
        files.append(wal)
    return files + [Path(p) for p in sorted(paths)]


StoreStats = tuple[tuple[str, int, int, int], ...]


def store_stats(files: list[Path]) -> StoreStats | None:
    """Return (path, inode, size, modified time) of each file, or None when one is
    missing. The changed time is left out on purpose: macOS and Dropbox write extended
    attributes (com.apple.provenance, com.dropbox.attrs) onto freshly written files,
    which moves only the changed time, so it would refuse runs over unchanged data (V04
    merge-gate e2e finding). Any write through write() moves the modified time and a
    rebuild renames new files in (new inode); only a same-size rewrite in place that
    resets the modified time escapes, and that is no path the engine ever takes."""
    try:
        stats = [os.stat(f) for f in files]
    except OSError:
        return None
    return tuple(
        (str(f), st.st_ino, st.st_size, st.st_mtime_ns)
        for f, st in zip(files, stats, strict=True)
    )


def store_stamp(files: list[Path]) -> str | None:
    """Return a short digest of the files' store_stats (None when one is missing). It
    only bounds a time window: equal stamps before and after a content hash mean no
    write landed in between (any write moves the modified time); it is never the
    content check itself."""
    stats = store_stats(files)
    if stats is None:
        return None
    body = "\n".join("\t".join(str(v) for v in row) for row in stats)
    return hashlib.sha256(body.encode()).hexdigest()[:32]


def files_digest(files: list[Path], threads: int = 8) -> str | None:
    """Return the store fingerprint of these files: sha256 over each path and the
    sha256 of its bytes (8 threads: about 25 ms on the Alachua store, 72 MB, warm;
    a run passes fewer so the hash leaves the run's own threads their cores)."""
    from concurrent.futures import ThreadPoolExecutor

    try:
        with ThreadPoolExecutor(max_workers=max(1, min(threads, len(files)))) as pool:
            shas = list(pool.map(_file_sha, files))
    except OSError:
        return None
    body = "\n".join(f"{f}\t{h}" for f, h in zip(files, shas, strict=True))
    return f"{STORE_PRINT}:{hashlib.sha256(body.encode()).hexdigest()}"


# The last store digest a run hashed, by the stamp of the files it hashed: a later
# run whose files carry the same stamp (no write since) records it without hashing
# again. Only runs read it; the reuse check always hashes every byte itself.
DIGEST_CACHE = ".store-digest"


def cached_digest(data: Path, stamp: str) -> str | None:
    """Return the digest data/.store-digest holds for this stamp, else None."""
    try:
        line = (data / DIGEST_CACHE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    got, _, digest = line.partition("\t")
    ok = got == stamp and digest.startswith(STORE_PRINT + ":")
    return digest if ok else None


def remember_digest(data: Path, stamp: str, digest: str) -> None:
    """Keep this stamp's digest in data/.store-digest; a read-only data folder is
    left as it is."""
    from b2p.io import atomic_write

    try:
        atomic_write(data / DIGEST_CACHE, f"{stamp}\t{digest}\n")
    except OSError:
        return


def store_fingerprint(data: Path) -> str | None:
    """Return a content digest of every file the store's views read, or None when a
    view reads in a way this cannot list (callers then read the store itself).

    The digest covers b2p.duckdb (and its .wal when present) and each parquet file
    named in a view's read_parquet list, by path and sha256: a change of any byte any
    view can read changes it. A size or modified-time check alone could miss a change,
    so every byte is read.
    """
    from b2p.store import connect

    con = connect(data)
    try:
        files = store_files(con, data)
    finally:
        con.close()
    return None if files is None else files_digest(files)


def check_nonce(nonce: str | None) -> str:
    """Return nonce when it is 8 to 64 lowercase hex characters, a fresh uuid4 hex
    when it is None; raise ValueError for anything else."""
    if nonce is None:
        return uuid.uuid4().hex
    if not isinstance(nonce, str) or NONCE_RE.fullmatch(nonce) is None:
        raise ValueError(
            f"refused: the run nonce {nonce!r} is not 8 to 64 lowercase hex characters"
        )
    return nonce


def scratch_path(out: Path, run_id: str, nonce: str) -> Path:
    """Return out/.tmp-<run_id>-<nonce>, the folder one run builds in."""
    if RUN_HASH_RE.fullmatch(run_id) is None:
        raise ValueError(f"refused: run id {run_id!r} is not a 64 hex run hash")
    return out / f"{retention.TMP}{run_id}-{check_nonce(nonce)}"


def _refuse(final: Path, why: str) -> ReuseError:
    return ReuseError(
        f"refused: run folder {final} exists but {why}; it was left as it is "
        "(check it, or remove it to run again)"
    )


def _no_link(final: Path, rel: str) -> Path:
    """Return final/rel; raise ReuseError when rel is not a plain relative path or
    any part of it below final is a symbolic link."""
    parts = rel.split("/")
    if not rel or any(p in ("", ".", "..") for p in parts):
        raise _refuse(final, f"its manifest names the output {rel!r}")
    path = final
    for part in parts:
        path = path / part
        try:
            if stat.S_ISLNK(os.lstat(path).st_mode):
                raise _refuse(final, f"{rel} is a symbolic link")
        except FileNotFoundError:
            raise _refuse(final, f"the output {rel} is missing") from None
    return path


def _read_json(final: Path, name: str) -> Any:
    path = _no_link(final, name)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            return json.loads(handle.read())
    except (OSError, ValueError) as exc:
        raise _refuse(final, f"{name} cannot be read: {exc}") from None


def _sha256(path: Path) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _check_files(final: Path, files: Mapping[str, tuple[Path, str]]) -> None:
    """Raise ReuseError naming the first output whose sha256 differs."""
    for rel, (path, want) in sorted(files.items()):
        try:
            got = _sha256(path)
        except OSError as exc:
            raise _refuse(final, f"the output {rel} cannot be read: {exc}") from None
        if got != want:
            raise _refuse(final, f"the output {rel} differs from its recorded sha256")


def _check_fingerprint(
    final: Path, fp: Any, files: Mapping[str, Path], where: str = ""
) -> None:
    """Raise ReuseError unless fp is the ARCH-5 numeric fingerprint of these output
    files: well formed, its sha256 the digest of its records, one record per output,
    each Parquet record's rows and column names those of the file's footer, each JSON
    record equal to the record of the file's content."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    from b2p import numprint

    if not isinstance(fp, dict) or fp.get("version") != numprint.FINGERPRINT_VERSION:
        raise _refuse(final, f"{where}its run records no numeric fingerprint")
    records = fp.get("outputs")
    if not isinstance(records, dict) or fp.get("sha256") != numprint.digest(records):
        raise _refuse(
            final, f"{where}its numeric fingerprint does not match its digest"
        )
    if sorted(records) != sorted(files):
        raise _refuse(final, f"{where}its numeric fingerprint lists other outputs")
    for rel, path in sorted(files.items()):
        rec = records[rel]
        bad = _refuse(final, f"{where}the numeric fingerprint of {rel} does not match")
        if not isinstance(rec, dict):
            raise bad
        try:
            if rec.get("kind") == "table":
                meta = pq.read_metadata(path)
                cols = rec.get("columns")
                if (
                    not isinstance(cols, list)
                    or meta.num_rows != rec.get("rows")
                    or meta.schema.to_arrow_schema().names
                    != [c.get("name") if isinstance(c, dict) else None for c in cols]
                    or any(c.get("rows") != meta.num_rows for c in cols)
                ):
                    raise bad
            elif rec.get("kind") == "json":
                if (
                    numprint.json_print(_read_json(final, str(path.relative_to(final))))
                    != rec
                ):
                    raise bad
            else:
                raise bad
        except (OSError, ValueError) as exc:
            if isinstance(exc, ReuseError):
                raise
            raise _refuse(final, f"{where}{rel} cannot be checked: {exc}") from None


def _fast_store(data: Path, recorded: Any) -> bool:
    """Return True when the run recorded a store fingerprint and the store's content
    is that content now; False sends the caller to read the store itself."""
    if not isinstance(recorded, str):
        return False
    try:
        return store_fingerprint(data) == recorded
    except (OSError, ValueError):
        return False


def _check_store(final: Path, recorded: StoreHashes, now: StoreHashes) -> None:
    """Raise ReuseError when the store content the run recorded is not the store's
    content now (run_hash pins data.lock's sha, not the store bytes)."""
    if not recorded:
        raise _refuse(final, "it records no store content hash to check the store by")
    for (role, key), sha in sorted(recorded.items(), key=lambda kv: str(kv[0])):
        if now.get((role, key)) != sha:
            label = role + (f" of counties {key}" if key else "")
            raise _refuse(
                final, f"the store content ({label}) differs from what the run read"
            )


def _deterministic_files(final: Path, run: Mapping[str, Any]) -> dict[str, Any]:
    outputs = run.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        raise _refuse(final, "its run.json lists no outputs")
    files: dict[str, tuple[Path, str]] = {}
    for group, names in outputs.items():
        if not isinstance(names, dict):
            raise _refuse(final, f"its run.json outputs of {group!r} are no mapping")
        for name, sha in names.items():
            rel = name if group == "today" else f"{group}/{name}"
            files[rel] = (_no_link(final, rel), str(sha))
    return files


def _verify_deterministic(
    final: Path, run_id: str, data: Path, store: StoreHashes | None
) -> None:
    run = _read_json(final, "run.json")
    if not isinstance(run, dict) or run.get("kind") != "deterministic":
        raise _refuse(final, "its run.json is not a deterministic run")
    if run.get("run_hash") != run_id or run.get("run_id") != run_id:
        raise _refuse(final, f"its run.json run_hash is not {run_id}")
    files = _deterministic_files(final, run)
    _check_files(final, files)
    _check_fingerprint(
        final, run.get("fingerprint"), {k: p for k, (p, _) in files.items()}
    )
    parcels = run.get("parcels")
    recorded = parcels.get("hash") if isinstance(parcels, dict) else None
    if not isinstance(recorded, str):
        raise _refuse(final, "its run.json records no parcels hash")
    now = dict(store or {})
    if ("parcels", None) not in now and _fast_store(data, run.get("store_fingerprint")):
        return
    if ("parcels", None) not in now:
        from b2p.pipeline import read_parcels, table_hash

        counties = run.get("counties")
        if not isinstance(counties, list) or not all(
            isinstance(c, int) for c in counties
        ):
            raise _refuse(final, "its run.json records no county list")
        try:
            now[("parcels", None)] = table_hash(read_parcels(data, counties))
        except (OSError, ValueError) as exc:
            raise _refuse(final, f"the store cannot be checked: {exc}") from None
    _check_store(final, {("parcels", None): recorded}, now)


def _chunk_folders(final: Path, counties: list[int], size: int) -> list[Path]:
    """Return the deterministic folder of each chunk, in chunk order, matched by the
    counties its run.json records."""
    from b2p.runs import DETERMINISTIC

    chunks = [counties[i : i + size] for i in range(0, len(counties), size)]
    root = _no_link(final, DETERMINISTIC)
    found: dict[tuple[int, ...], Path] = {}
    for entry in sorted(os.scandir(root), key=lambda e: e.name):
        if entry.name.startswith("."):  # .DS_Store and the like, as numprint._load
            continue
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            raise _refuse(final, f"{DETERMINISTIC}/{entry.name} is not a run folder")
        run = _read_json(final, f"{DETERMINISTIC}/{entry.name}/run.json")
        raw = run.get("counties") if isinstance(run, dict) else None
        if not isinstance(raw, list) or not all(
            isinstance(c, int) and not isinstance(c, bool) for c in raw
        ):
            raise _refuse(
                final, f"{DETERMINISTIC}/{entry.name}/run.json has no county list"
            )
        got = tuple(raw)
        if got in found:
            raise _refuse(final, f"two chunk runs cover counties {got}")
        found[got] = Path(entry.path)
    if sorted(found) != sorted(tuple(c) for c in chunks):
        raise _refuse(final, "its chunk runs do not match its counties")
    return [found[tuple(c)] for c in chunks]


def _sha_only(key: str) -> bool:
    """True for a 2.x output the manifest pins by sha256 only, with no numeric
    fingerprint record: the per-place per-draw table (A2-10, V23) and the atom tables
    and replay file (D-4.9, B9). Session V25b WP2 found that the reuse check refused
    every existing 2.x folder because it wanted a record for them; their sha256 is
    still checked above, byte for byte."""
    from b2p import atomstore, places

    return key == places.PLACE_FILE or key.startswith(atomstore.ATOM_DIR + "/")


def _verify_simulation(
    final: Path, run_id: str, data: Path, store: StoreHashes | None
) -> None:
    from b2p.manifests import RunManifest
    from b2p.runs import DETERMINISTIC, current_store_hashes

    try:
        m = RunManifest.model_validate(_read_json(final, "manifest.json"))
    except ValueError as exc:
        if isinstance(exc, ReuseError):
            raise
        raise _refuse(final, f"manifest.json is not a run manifest: {exc}") from None
    if m.run_hash != run_id or m.run_id != run_id:
        raise _refuse(final, f"its manifest run_hash is not {run_id}")
    if not m.outputs or not m.counties or not m.counties_per_chunk:
        raise _refuse(final, "its manifest lists no outputs or counties")
    chunk_dirs = _chunk_folders(final, list(m.counties), m.counties_per_chunk)
    files: dict[str, tuple[Path, str]] = {}
    prefix = DETERMINISTIC + "/"
    for key, sha in m.outputs.items():
        if key.startswith(prefix):
            parts = key[len(prefix) :].split("/")
            if len(parts) != 3 or not parts[0].isdigit():
                raise _refuse(final, f"its manifest names the output {key!r}")
            index, group, name = int(parts[0]), parts[1], parts[2]
            if index >= len(chunk_dirs):
                raise _refuse(final, f"its manifest names the output {key!r}")
            det = chunk_dirs[index]
            rel = name if group == "today" else f"{group}/{name}"
            files[key] = (_no_link(det, rel), sha)
        else:
            files[key] = (_no_link(final, key), sha)
    _check_files(final, files)
    top = {
        k: p
        for k, (p, _) in files.items()
        if not k.startswith(prefix) and not _sha_only(k)
    }
    _check_fingerprint(final, m.fingerprint, top)
    for det in chunk_dirs:
        run = _read_json(det, "run.json")
        if not isinstance(run, dict):
            raise _refuse(final, f"{DETERMINISTIC}/{det.name}/run.json is no mapping")
        own = {k: p for k, (p, _) in _deterministic_files(det, run).items()}
        _check_fingerprint(
            final, run.get("fingerprint"), own, f"{DETERMINISTIC}/{det.name}: "
        )
    recorded: dict[tuple[str, str | None], str] = {
        (i.role, i.key): i.sha256 for i in m.inputs if i.role in ("parcels", "ceilings")
    }
    if not any(role == "parcels" for role, _ in recorded):
        raise _refuse(final, "its manifest records no parcels hash to check the store")
    now: StoreHashes
    if store is not None and set(recorded) <= set(store):
        now = store
    elif _fast_store(data, m.store_fingerprint):
        return
    else:
        try:
            now = current_store_hashes(m, data)
        except (OSError, ValueError) as exc:
            raise _refuse(final, f"the store cannot be checked: {exc}") from None
    _check_store(final, recorded, now)


def verify_run_folder(
    final: Path, run_id: str, data: Path, *, store: StoreHashes | None = None
) -> None:
    """Return when final is the finished run run_id over the current store; raise
    ReuseError (a ValueError starting "refused:") naming the first problem.

    Checked: final is a real folder (no symbolic link); its manifest.json (a
    simulation) or run.json (a deterministic run) parses and names run_id as its
    run_hash; every output file the manifest lists exists with its recorded sha256;
    and the store content the run recorded (parcels hash per chunk and, for a
    simulation, the demand ceilings hash) equals the store now, read from data
    unless the caller passes the hashes it computed this run (store); and the ARCH-5
    numeric fingerprint of every run in it (b2p.numprint) is present and matches its
    output files. The store is first checked by the store fingerprint the run
    recorded (store_fingerprint, every byte its views read); only when that is absent
    (runs before V04 WP3) or differs is the store read and hashed. final is only read.
    """
    try:
        mode = os.lstat(final).st_mode
    except FileNotFoundError:
        raise ReuseError(f"refused: run folder {final} does not exist") from None
    if stat.S_ISLNK(mode):
        raise _refuse(final, "it is a symbolic link")
    if not stat.S_ISDIR(mode):
        raise _refuse(final, "it is not a folder")
    if os.path.lexists(final / "manifest.json"):
        _verify_simulation(final, run_id, data, store)
    elif os.path.lexists(final / "run.json"):
        _verify_deterministic(final, run_id, data, store)
    else:
        raise _refuse(final, "it holds neither manifest.json nor run.json")


def publish_or_reuse(
    scratch: Path,
    final: Path,
    run_id: str,
    data: Path,
    *,
    lock_data: Path | None,
    drop_draft: bool,
    store: StoreHashes,
) -> None:
    """Publish scratch as final (retention.publish_once, under lock_data's generation
    lock held shared); when an identical run published final first, verify that
    folder instead. The caller removes scratch afterwards either way."""
    if retention.publish_once(scratch, final, lock_data, drop_draft=drop_draft):
        return
    verify_run_folder(final, run_id, data, store=store)
