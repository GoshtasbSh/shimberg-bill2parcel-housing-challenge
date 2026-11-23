"""This module builds the release folder (06-DESIGN D-4.9, RUNBOOK-v2 V34 WP1):
data.lock, its NOTICE, release.json, SHA256SUMS and one uncompressed tar per source
and county of each current data.lock row whose class ships (permissive, attribution).
Session V34 made it, with `b2p release build --out <dir>` and `make release`; it never
uploads.

Each asset holds exactly the Parquet files data.lock fingerprints (b2p.download
snapshot_of: sorted relative path, a zero byte, the size as eight bytes, the content),
in that order, with fixed tar headers, so its bytes are deterministic and its content
fingerprint is recomputed while it is written, in one read of every file; a fingerprint
other than the lock row's sha256 refuses the whole release. An asset must stay under
2 GiB; its tar size is computed from the file sizes before any byte is read. Fetch-only
rows (impact-fees, transit-gtfs, oir-premiums, bebr-projections), public-record rows,
lock-only rows (no layers/<source>/ manifest: vintage raw files, geo build rows, the
Flix GTFS row), layers outside the reviewed SHIPPABLE_LAYERS allowlist, assets with
an owner, parcel id, situs or mailing column, and the counsel-held sources (Florida
parcels, NAL and SDF rolls, atom tables, FHFC terms; RUNBOOK-v2 section 4 item 30)
never become assets. Lifting the
counsel hold is a code change after the team lead records counsel's answer.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tarfile
import uuid
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Literal

from pydantic import ValidationError

from b2p.datalock import (
    DataLock,
    LockError,
    LockRow,
    Pin,
    current_rows,
    layer_dir,
    pinned,
    row_problems,
)
from b2p.download import REPO
from b2p.io import move_dir_new
from b2p.manifests import ships
from b2p.notice import render_notice
from b2p.personal import personal_key

SIZE_CAP = 2 * 1024**3  # bytes; an asset must be under 2 GiB (RUNBOOK-v2 V34 WP1)
# RUNBOOK-v2 section 4 item 30 and the V34 prompt: no Florida parcel (FGIO, DOR map
# data, NAL and SDF rolls), atom-table or FHFC asset ships before counsel answers,
# whatever class its row carries. Matched on the data.lock source id.
COUNSEL_PREFIXES: tuple[str, ...] = (
    "parcels-",
    "nal-",
    "sdf-",
    "atom",
    "income-limits-fhfc",
)
# WP1 FIX (checker, 2026-11-22): fail closed. Only these layers, reviewed in the V34
# WP1 real build (13 assets, permissive or attribution, no parcel, NAL or owner
# column), may ship; any other layer is withheld even when its class ships. Adding a
# layer here is a reviewed code change.
SHIPPABLE_LAYERS: frozenset[str] = frozenset({
    "census-seq-vintages", "census-vintages", "construction-cost-bps",
    "counties-census", "fit-vintages", "housing-units-pep", "nfip-policies",
    "permits-bps", "places-census", "rents-acs", "roads-tiger", "transit-ntad",
    "zoning-proxy",
})  # fmt: skip
# A column whose name looks like an owner, parcel id, situs (physical) address or
# mailing address refuses the asset (checked on each file's Parquet schema only).
LAYERS = REPO / "layers"
_BLOCK = 512  # tar block
_RECORD = 20 * _BLOCK  # tarfile.RECORDSIZE: a tar file is padded to whole records
_NAME_MAX = 100  # a longer member name takes a GNU long name entry
_CHUNK = 1 << 20  # bytes copied at a time
# Gate 1.7 (R7d7, 2026-11-22): make release copies the offline SBOM (make sbom-local,
# tools/sbom_local.py) into sbom/ of the release, listed in release.json and SHA256SUMS.
SBOM_FILES: tuple[str, ...] = ("app.cdx.json", "licences.md", "python.cdx.json")
NOT_UPLOADED = "not uploaded: Zenodo upload is a team lead step after counsel answers"

Action = Literal["asset", "withheld", "missing"]


@dataclass(frozen=True)
class Decision:
    """What the release does with one current data.lock row, and why."""

    row: LockRow
    action: Action
    reason: str
    short: str = ""  # the word printed after "withheld:"
    scope: Path | None = None  # the folder an asset is made from


@dataclass
class Result:
    decisions: list[Decision]
    problems: list[str] = field(default_factory=list)


def label(row: LockRow) -> str:
    return f"{row.source} {row.county_fips or 'statewide'}"


def asset_name(row: LockRow) -> str:
    return f"{row.source}-{row.county_fips or 'statewide'}.tar"


def _scope(row: LockRow, root: Path, pin: Pin) -> Path:
    from b2p.store import COUNTY_FIPS  # store imports datalock

    folder = layer_dir(row.source, root, pin)
    if row.county_fips is None:
        return folder
    co_no = next((n for n, f in COUNTY_FIPS.items() if f == row.county_fips), None)
    if co_no is None:
        raise LockError(f"{label(row)}: county {row.county_fips} is not in the pack")
    return folder / f"co_no={co_no:02d}"


def withheld(row: LockRow) -> Decision | None:
    """Return the row's withheld decision from data.lock and the repo alone, else None.

    The order is counsel, class, lock-only, allowlist; no data folder is read, so
    tools/data_provenance.py can say what ships without the data (V34, 2026-11-22).
    """
    if row.source.startswith(COUNSEL_PREFIXES):
        return Decision(row, "withheld", "counsel", "counsel")
    if not ships(row.licence_class):
        cls = row.licence_class
        return Decision(row, "withheld", f"licence class {cls}", cls)
    if not (LAYERS / row.source / "manifest.yaml").is_file():
        why = "lock-only (no layer object; fetched from its URL)"
        return Decision(row, "withheld", why, "lock-only")
    if row.source not in SHIPPABLE_LAYERS:
        why = "not in the reviewed shippable allowlist (release.SHIPPABLE_LAYERS)"
        return Decision(row, "withheld", why, "not-allowlisted")
    return None


def decide(row: LockRow, root: Path, pin: Pin) -> Decision:
    """Return the row's decision: counsel, class, lock-only, allowlist, then data."""
    held = withheld(row)
    if held is not None:
        return held
    scope = _scope(row, root, pin)
    if not scope.is_dir() or not members(scope):
        why = f"its data.lock row ships but {scope} is missing"
        return Decision(row, "missing", why, scope=scope)
    return Decision(row, "asset", "ships", scope=scope)


def plan(lock_file: Path, root: Path) -> list[Decision]:
    """Return one decision per current data.lock row (latest per source and county)."""
    lock = _lock_of(lock_file.read_bytes(), lock_file)
    pin = pinned(root)
    return [decide(row, root, pin) for row in current_rows(lock).values()]


def _lock_of(body: bytes, path: Path) -> DataLock:
    """Parse data.lock bytes once (the bytes the release decides on and copies)."""
    try:
        return DataLock.model_validate_json(body)
    except ValidationError as err:
        raise LockError(f"cannot read {path}: {err.error_count()} errors") from None


def _real_file(path: Path, top: Path) -> bool:
    """True for a regular file reached through no symbolic link below top."""
    here = path
    while here != top:
        if here.is_symlink():
            return False
        here = here.parent
    return path.is_file()


def members(scope: Path) -> list[tuple[str, Path, int]]:
    """Return (relative name, path, size) of the Parquet files the lock fingerprints,
    in snapshot_of's order; a symbolic link (file or folder) is never followed, so a
    linked file is neither read nor packed (its absence then fails the sha check if
    the lock counted it)."""
    found = sorted(
        (p.relative_to(scope).as_posix(), p) for p in scope.rglob("*.parquet")
    )
    return [(rel, p, p.stat().st_size) for rel, p in found if _real_file(p, scope)]


def personal_columns(files: Sequence[tuple[str, Path, int]]) -> list[str]:
    """Return 'file: column' for each owner, parcel id, situs or mail column (by
    token, b2p.personal.personal_key: the publish gate's rule, lead 2026-11-22)."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    return [
        f"{rel}: {name}"
        for rel, path, _ in files
        for name in pq.read_schema(path).names
        if personal_key(name)
    ]


def _blocks(n: int) -> int:
    return -(-n // _BLOCK) * _BLOCK


def tar_size(files: Sequence[tuple[str, Path, int]]) -> int:
    """Return the exact bytes _write_asset writes for files (GNU format, no folders)."""
    total = 2 * _BLOCK  # the end-of-archive blocks
    for rel, _, size in files:
        name = len(rel.encode("utf-8"))
        if name > _NAME_MAX:
            total += _BLOCK + _blocks(name + 1)  # the GNU long name entry
        total += _BLOCK + _blocks(size)
    return -(-total // _RECORD) * _RECORD


class _Tee:
    """A reader that feeds every byte it returns to a hasher."""

    def __init__(self, handle: IO[bytes], hasher: Any) -> None:
        self._handle, self._hasher = handle, hasher

    def read(self, n: int = -1) -> bytes:
        data = self._handle.read(n)
        self._hasher.update(data)
        return data


class _Counted:
    """A writer that hashes and counts the asset's bytes as tarfile writes them."""

    def __init__(self, handle: IO[bytes]) -> None:
        self._handle, self.sha, self.size = handle, hashlib.sha256(), 0

    def write(self, data: bytes) -> int:
        self.sha.update(data)
        self.size += len(data)
        return self._handle.write(data)

    def tell(self) -> int:
        return self.size


def _write_asset(
    path: Path, files: Sequence[tuple[str, Path, int]]
) -> tuple[str, str, int]:
    """Write the tar; return (content fingerprint, file sha256, bytes) in one read."""
    fingerprint = hashlib.sha256()
    with path.open("wb") as raw:
        out = _Counted(raw)
        with tarfile.TarFile(
            fileobj=out,  # type: ignore[arg-type]  # a "w" TarFile uses write, tell
            mode="w",
            format=tarfile.GNU_FORMAT,
            copybufsize=_CHUNK,
        ) as tar:
            for rel, src, size in files:
                info = tarfile.TarInfo(rel)
                info.size, info.mtime, info.mode = size, 0, 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                fingerprint.update(
                    rel.encode("utf-8") + b"\0" + size.to_bytes(8, "big")
                )
                with src.open("rb") as handle:
                    tar.addfile(info, _Tee(handle, fingerprint))
    return fingerprint.hexdigest(), out.sha.hexdigest(), out.size


def read_sbom(folder: Path) -> tuple[dict[str, bytes], list[str]]:
    """Return the SBOM files by release path, or the problems (missing file, a .cdx.json
    that is not CycloneDX JSON); fail closed, nothing is partly copied."""
    out: dict[str, bytes] = {}
    problems: list[str] = []
    for name in SBOM_FILES:
        try:
            body = (folder / name).read_bytes()
        except OSError:
            why = f"refused: sbom {folder / name} is missing; run make sbom-local"
            problems.append(why)
            continue
        if name.endswith(".cdx.json"):
            try:
                ok = json.loads(body).get("bomFormat") == "CycloneDX"
            except (ValueError, AttributeError):
                ok = False
            if not ok:
                problems.append(f"refused: sbom {folder / name} is not CycloneDX JSON")
                continue
        out[f"sbom/{name}"] = body
    return out, problems


def _json(data: object) -> bytes:
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _assemble(
    tmp: Path,
    body: bytes,
    lock: DataLock,
    decisions: list[Decision],
    sbom: dict[str, bytes] | None = None,
) -> list[str]:
    """Write the release into tmp; return the problems (none: the folder is whole)."""
    problems: list[str] = []
    ready: list[tuple[Decision, list[tuple[str, Path, int]]]] = []
    for d in decisions:
        if d.action != "asset" or d.scope is None:
            continue
        files = members(d.scope)
        size = tar_size(files)
        if size >= SIZE_CAP:
            problems.append(
                f"{label(d.row)}: {size} bytes is not under the 2 GiB asset cap"
            )
        elif found := personal_columns(files):
            problems.append(
                f"{label(d.row)}: refused, personal columns {', '.join(found)}"
            )
        ready.append((d, files))
    if problems:
        return problems
    assets = []
    (tmp / "assets").mkdir()
    for d, files in ready:
        name = asset_name(d.row)
        got, file_sha, size = _write_asset(tmp / "assets" / name, files)
        if got != d.row.sha256:
            problems.append(
                f"{label(d.row)}: sha256 {got[:12]} of the files but data.lock says "
                f"{d.row.sha256[:12]}"
            )
            continue
        assets.append({
            "bytes": size, "county_fips": d.row.county_fips, "file": f"assets/{name}",
            "file_sha256": file_sha, "licence_class": d.row.licence_class,
            "lock_sha256": d.row.sha256, "members": len(files), "source": d.row.source,
        })  # fmt: skip
    if problems:
        return problems
    withheld = [
        {"county_fips": d.row.county_fips, "reason": d.reason, "source": d.row.source}
        for d in decisions
        if d.action == "withheld"
    ]
    manifest = {
        "assets": assets,
        "data_lock_sha256": hashlib.sha256(body).hexdigest(),
        "note": NOT_UPLOADED,
        "sbom": [
            {"bytes": len(b), "file": name, "sha256": hashlib.sha256(b).hexdigest()}
            for name, b in sorted((sbom or {}).items())
        ],
        "schema_version": 1,
        "size_cap_bytes": SIZE_CAP,
        "withheld": withheld,
    }
    files_out = {
        "data.lock": body,
        "NOTICE": render_notice(lock),
        "release.json": _json(manifest),
        **(sbom or {}),
    }
    if sbom:
        (tmp / "sbom").mkdir()
    for name, data in files_out.items():
        (tmp / name).write_bytes(data)
    sums = {name: hashlib.sha256(data).hexdigest() for name, data in files_out.items()}
    sums |= {str(a["file"]): str(a["file_sha256"]) for a in assets}
    lines = [f"{sums[name]}  {name}" for name in sorted(sums)]
    (tmp / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return []


def build(out: Path, lock_file: Path, root: Path, sbom: Path | None = None) -> Result:
    """Build the release in a temporary sibling of out and move it to out only when
    every asset is whole and matches data.lock (fail closed: nothing on a problem).
    sbom is the make sbom-local folder; its files ship in sbom/ (None: no SBOM)."""
    if out.exists() or out.is_symlink():
        return Result([], [f"refused: {out} exists; give a new folder"])
    try:
        body = lock_file.read_bytes()
        lock = _lock_of(body, lock_file)
        pin = pinned(root)
    except (OSError, LockError) as exc:
        return Result([], [f"refused: {exc}"])
    problems = []
    sha = hashlib.sha256(body).hexdigest()
    if pin.lock_sha is not None and pin.lock_sha != sha:
        problems.append(
            f"refused: data/current points at gen/{pin.lock_sha[:12]} but "
            f"{lock_file.name} has sha {sha[:12]}; fetch or adopt again"
        )
    for row in lock.entries:
        problems += [f"{label(row)}: {p}" for p in row_problems(row)]
    sbom_files: dict[str, bytes] | None = None
    if sbom is not None:
        sbom_files, sbom_problems = read_sbom(sbom)
        problems += sbom_problems
    if problems:
        return Result([], problems)
    try:
        decisions = [decide(row, root, pin) for row in current_rows(lock).values()]
    except (OSError, LockError) as exc:
        return Result([], [f"refused: {exc}"])
    for d in decisions:
        if d.action == "withheld":
            print(f"withheld: {d.short} {label(d.row)}")
        elif d.action == "missing":
            problems.append(f"{label(d.row)}: {d.reason}")
    if problems:
        return Result(decisions, problems)
    made = [p for p in (out.parent, *out.parent.parents) if not p.exists()]
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / f".{out.name}.tmp-{uuid.uuid4().hex}"
    tmp.mkdir()
    problems = ["refused: the build stopped before it finished"]  # until it returns
    try:
        problems = _assemble(tmp, body, lock, decisions, sbom_files)
        if not problems:
            move_dir_new(tmp, out)
    except FileExistsError:
        problems = [f"refused: {out} exists; give a new folder"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if problems:  # leave no parent folder this build made
            for folder in made:  # deepest first
                with suppress(OSError):
                    folder.rmdir()
    if not problems:
        for d in decisions:
            if d.action == "asset":
                print(f"asset: {label(d.row)} -> {out / 'assets' / asset_name(d.row)}")
    return Result(decisions, problems)


def cli(out: Path, sbom: Path | None = None) -> int:
    """b2p release build --out <dir> --sbom <dir>: one line per row; exit 1 on any
    problem. A release always carries its SBOM (gate 1.7), so no sbom refuses."""
    if sbom is None:
        print(
            "release refused: no SBOM folder; run make sbom-local and pass --sbom "
            "(make release does both); nothing was written",
            file=sys.stderr,
        )
        return 1
    from b2p.datalock import lock_path
    from b2p.download import data_dir

    result = build(out, lock_path(), data_dir(), sbom)
    if result.problems:
        for line in result.problems:
            print(line, file=sys.stderr)
        print("release refused; nothing was written", file=sys.stderr)
        return 1
    n = sum(d.action == "asset" for d in result.decisions)
    print(f"release written to {out}: {n} assets ({NOT_UPLOADED})")
    return 0
