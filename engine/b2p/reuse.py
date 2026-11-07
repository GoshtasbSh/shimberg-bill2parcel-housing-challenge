"""This module lets the same inputs give the same run (ARCH-4 FA2'): a run whose
folder <out>/<run_hash> already exists returns that folder after verifying it, and two
identical runs racing to publish end with one folder. Session V04 made it.

Each run builds in its own scratch folder .tmp-<run_hash>-<nonce> (the nonce is the
API job id, else a fresh uuid4), so a killed run's leftover never blocks a rerun.
verify_run_folder is the one check of an existing folder: manifest, run hash, every
output file's sha256 and the current store content; any mismatch is a hard error and
the folder is never written. WP3 extends it with the ARCH-5 numeric fingerprint.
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


class ReuseError(ValueError):
    """An existing run folder with this run's name does not verify; never reused."""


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
    _check_files(final, _deterministic_files(final, run))
    parcels = run.get("parcels")
    recorded = parcels.get("hash") if isinstance(parcels, dict) else None
    if not isinstance(recorded, str):
        raise _refuse(final, "its run.json records no parcels hash")
    now = dict(store or {})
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
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            raise _refuse(final, f"{DETERMINISTIC}/{entry.name} is not a run folder")
        run = _read_json(final, f"{DETERMINISTIC}/{entry.name}/run.json")
        got = tuple(run.get("counties", ())) if isinstance(run, dict) else ()
        if got in found:
            raise _refuse(final, f"two chunk runs cover counties {got}")
        found[got] = Path(entry.path)
    if sorted(found) != sorted(tuple(c) for c in chunks):
        raise _refuse(final, "its chunk runs do not match its counties")
    return [found[tuple(c)] for c in chunks]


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
    recorded: dict[tuple[str, str | None], str] = {
        (i.role, i.key): i.sha256 for i in m.inputs if i.role in ("parcels", "ceilings")
    }
    if not any(role == "parcels" for role, _ in recorded):
        raise _refuse(final, "its manifest records no parcels hash to check the store")
    now: StoreHashes
    if store is not None and set(recorded) <= set(store):
        now = store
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
    unless the caller passes the hashes it computed this run (store). final is only
    read. WP3 adds the ARCH-5 numeric fingerprint here.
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
