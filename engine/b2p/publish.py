"""Write the static judged site (WD-4, ARCH-19, 06-DESIGN D-2.3): each project's
published_run_id only, plus the published-bills list. While k is null in
assumptions/publish.yaml every publish is refused before anything is read or
written. Session V27 (WP1b core) made it; WP1c adds the run payload: each published
run goes out as runs/<run_id>/run.json, the run part of the export (methods map,
Figures, Variants run ledger) built from the job's own Figures, so the site serves
byte for byte what the job computed, with the run's fit notes (V21: classes that add
0 units in some draws) beside them; a 2.x run without its beta sweep is refused (V21
lead condition 2) and a 2.x run's sweep goes out as beta_sweep.json, the run's bytes,
sha checked (lead decision 2026-11-22), and a run whose manifest lists its place
unit (V30 A2-10) ships it as places_unit.json the same way, since the public page has
no API loader. `make publish` calls the b2p publish CLI."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from b2p.grid_export import (
    CONFIG_PATH,
    RUN_BYTES_MAX,
    ExportRefused,
    dumps,
    load_config,
    run_bundle,
)
from b2p.io import swap_dir

# Site layout (lead decision Q5, one constant set shared with V28's static adapter).
BILLS_FILE = "bills.json"
MANIFEST_FILE = "publish.json"
RUNS_DIR = "runs"
SOURCE_FILE = "source.json"
RUN_FILE = "run.json"
# V30's b2p.places.PLACE_UNIT_FILE (a test pins the two equal).
PLACES_UNIT_FILE = "places_unit.json"
SITE_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# Files one published run adds under runs/<run_id>/, as {relative name: bytes}; the
# default is run_payload (WP1c). Lever grids join it when they exist (V25 WP3).
RunFiles = Callable[[str, Path, int], Mapping[str, bytes]]


@dataclass(frozen=True)
class Published:
    """One project's published run, read from its project.json."""

    project_id: str
    title: str
    label: str
    run_id: str
    folder: Path


@dataclass(frozen=True)
class PublishResult:
    """What a publish wrote: the site folder, k and the run ids in project-id order."""

    out: Path
    k: int
    run_ids: tuple[str, ...]


def _checked_id(value: object, what: str, where: Path) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value) or value in {".", ".."}:
        raise ExportRefused(f"refused: bad {what} {value!r} in {where}")
    return value


def select_published(workspace: Path) -> list[Published]:
    """Return every project with a published_run_id, in project-id order. Refuse a bad
    id or a published run whose folder is missing (never publish half a site)."""
    root = workspace / "projects"
    if not root.is_dir():
        raise ExportRefused(f"refused: no projects folder in {workspace}")
    out: list[Published] = []
    for path in sorted(root.glob("*/project.json")):
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            raise ExportRefused(f"refused: unreadable {path}: {err}") from None
        if not isinstance(data, dict):
            raise ExportRefused(f"refused: {path} is not a JSON object")
        run_id = data.get("published_run_id")
        if run_id is None:
            continue
        pid = _checked_id(data.get("id"), "project id", path)
        if pid != path.parent.name:
            raise ExportRefused(f"refused: project id {pid!r} is not its folder name")
        rid = _checked_id(run_id, "run id", path)
        folder = path.parent / "runs" / rid
        if not folder.is_dir():
            raise ExportRefused(
                f"refused: project {pid!r} publishes run {rid!r}, but its folder is "
                "missing"
            )
        out.append(
            Published(
                pid, str(data.get("title", "")), str(data.get("label", "")), rid, folder
            )
        )
    return out


def _leaf(base: Path, name: str, what: str, run: str) -> bytes:
    """Read base/name once, refusing a leaf that is a link or resolves outside base
    (lead checker H1). Only the leaf is checked, so a linked run or sweep folder (the
    publish bench links them) still publishes. OSError passes to the caller."""
    p = base / name
    if p.is_symlink() or not p.resolve().is_relative_to(base.resolve()):
        raise ExportRefused(
            f"refused: the {what} of run {run!r} is a link or leaves its folder"
        )
    return p.read_bytes()


def run_payload(project_id: str, folder: Path, k: int) -> Mapping[str, bytes]:
    """Return one published run's files: source.json and run.json, the run bundle
    (grid_export.run_bundle) of the job's Figures read by answers_from_run, dumped
    unchanged, plus the manifest's fit_notes (an empty list when every class fits),
    and for a 2.x run its beta_sweep.json, the sweep's bytes read once and checked
    against sweep.json's sha, and the place unit when the manifest's outputs list it,
    read once and checked against that sha. A 2.x run without its whole beta sweep or
    without a listed place unit
    (runs.require_sweep), a damaged run folder or a payload over RUN_BYTES_MAX is
    refused."""
    del k  # the Figures carry no cell counts; the lever grids that do use it later
    from b2p.figure import answers_from_run  # lazy: keeps the CLI start light
    from b2p.manifests import load_run_manifest
    from b2p.runs import (
        BETA_SWEEP_FILE,
        SWEEP_MANIFEST,
        is_2x_run,
        require_sweep,
        sweep_folder,
    )

    try:
        answers = answers_from_run(folder)
        manifest = load_run_manifest(folder / "manifest.json")
        notes = list(manifest.fit_notes)
    except (OSError, ValueError) as err:
        raise ExportRefused(
            f"refused: run {folder.name!r} of project {project_id!r} is unreadable: "
            f"{type(err).__name__}"
        ) from None
    try:  # after the read, so a damaged manifest is refused as unreadable above
        require_sweep(folder)
    except ValueError as err:
        raise ExportRefused(str(err)) from None
    sweep: bytes | None = None
    v2 = is_2x_run(folder)
    if v2:
        # Read the body once and check it against sweep.json here too, so the bytes
        # published are the bytes whose sha was checked (no gap after require_sweep).
        where = sweep_folder(folder)
        try:
            meta = json.loads((where / SWEEP_MANIFEST).read_bytes())
            sweep = _leaf(where, BETA_SWEEP_FILE, "beta sweep", folder.name)
        except ExportRefused:  # a ValueError too: keep the link refusal's own words
            raise
        except (OSError, ValueError) as err:
            raise ExportRefused(
                f"refused: the beta sweep of run {folder.name!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        if meta.get("beta_sweep_sha256") != hashlib.sha256(sweep).hexdigest():
            raise ExportRefused(
                f"refused: the beta sweep of run {folder.name!r} does not match its "
                "sha; run `b2p run sweep` again"
            )
    unit: bytes | None = None
    unit_sha = manifest.outputs.get(PLACES_UNIT_FILE)
    if v2 and unit_sha is None:  # V30: every 2.x run writes and hashes its place unit
        raise ExportRefused(
            f"refused: 2.x run {folder.name!r} lists no place unit "
            f"({PLACES_UNIT_FILE}) in its manifest; run it again on this engine"
        )
    if unit_sha is not None:  # only a file the manifest vouches for goes out
        try:
            unit = _leaf(folder, PLACES_UNIT_FILE, "place unit", folder.name)
        except OSError as err:
            raise ExportRefused(
                f"refused: the place unit of run {folder.name!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        if hashlib.sha256(unit).hexdigest() != unit_sha:
            raise ExportRefused(
                f"refused: the place unit of run {folder.name!r} does not match the "
                "sha in its manifest"
            )
    figures = [f.model_dump(mode="json") for f in answers.figures]
    bundle = run_bundle(answers.run_hash, answers.methods, figures, [], [])
    bundle["fit_notes"] = notes  # V21: shown beside the headline, never dropped
    # The static site's shell and run units (V27 static adapter): the Figure schema
    # version, the county place list and the run's identity, all from the run itself.
    bundle["schema_version"] = answers.schema_version
    bundle["places"] = _county_places(figures, folder.name)
    bundle["run"] = {
        "run_hash": answers.run_hash,
        "run_id": manifest.run_id,
        "lock_sha": manifest.lock_sha,
        "seed": manifest.seed,
        "engine_version": manifest.engine_version,
    }
    files = {
        SOURCE_FILE: dumps({"project_id": project_id}),
        RUN_FILE: dumps(bundle),
    }
    if sweep is not None:
        files[BETA_SWEEP_FILE] = sweep
    if unit is not None:
        files[PLACES_UNIT_FILE] = unit
    size = sum(len(b) for b in files.values())
    if size > RUN_BYTES_MAX:
        raise ExportRefused(
            f"refused: run {folder.name!r} is {size} bytes, over the {RUN_BYTES_MAX} "
            "bytes per run cap (ARCH-19, 25 MB)"
        )
    return files


def _county_places(figures: list[dict[str, Any]], run: str) -> list[dict[str, str]]:
    """The run's counties as place-search entries, in FIPS order, named from the active
    state pack (states/fl.yaml: Census cb_2025 NAME, plus "County"). A county the pack
    does not list is refused, never shown under its code."""
    from b2p import states  # lazy: keeps the CLI start light

    names = {c.fips: c.name for c in states.active().counties}
    out = []
    for fips in sorted(
        {str(f["county_fips"]) for f in figures if f.get("level") == "county"}
    ):
        if fips not in names:
            raise ExportRefused(
                f"refused: run {run!r} has county {fips}, which the state pack "
                "does not list"
            )
        out.append({"kind": "county", "fips": fips, "name": f"{names[fips]} County"})
    return out


def _site(
    chosen: list[Published], k: int, shas: Mapping[str, Mapping[str, str]]
) -> tuple[bytes, bytes]:
    bills = {
        "bills": [
            {
                "project_id": p.project_id,
                "title": p.title,
                "label": p.label,
                "run_id": p.run_id,
            }
            for p in chosen
        ]
    }
    manifest: dict[str, Any] = {
        "site_version": SITE_VERSION,
        "k": k,
        "runs": [
            {
                "project_id": p.project_id,
                "run_id": p.run_id,
                "files": dict(shas[p.run_id]),
            }
            for p in chosen
        ],
    }
    return dumps(bills), dumps(manifest)


def _no_nesting(workspace: Path, out: Path) -> None:
    """Refuse an out folder that is, holds or sits inside the workspace: the swap
    replaces out whole, so it must never reach the projects it reads."""
    w, o = workspace.resolve(), out.resolve()
    if w == o or w.is_relative_to(o) or o.is_relative_to(w):
        raise ExportRefused(
            f"refused: the out folder {out} and the workspace {workspace} nest"
        )


def _replaceable(out: Path) -> bool:
    """True when out is absent, empty, or a site this module wrote."""
    if not out.exists():
        return True
    if not out.is_dir() or out.is_symlink():
        return False
    return (out / MANIFEST_FILE).is_file() or not any(out.iterdir())


def publish_site(
    workspace: Path,
    out: Path,
    config: Path = CONFIG_PATH,
    run_files: RunFiles | None = None,
) -> PublishResult:
    """Write the site to out and return what was written. The order is the refusal
    contract: k first (null or below 2 refuses before the workspace is read), then
    the selection, then a full build in a sibling temp folder swapped in at the end,
    so a refusal or a crash never leaves half a site or touches the previous one."""
    k = load_config(config).required_k()
    files_of = run_payload if run_files is None else run_files
    _no_nesting(workspace, out)
    if not _replaceable(out):
        raise ExportRefused(f"refused: {out} exists and is not a publish folder")
    chosen = select_published(workspace)
    seen: set[str] = set()
    for p in chosen:
        # casefold: on a case-insensitive disk (macOS default) Run-X and run-x are one
        # folder under runs/, so they count as the same id.
        key = p.run_id.casefold()
        if key in seen:
            raise ExportRefused(f"refused: run id {p.run_id!r} is published twice")
        seen.add(key)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / f".{out.name}.tmp-{secrets.token_hex(6)}"
    try:
        tmp.mkdir()
        shas: dict[str, dict[str, str]] = {}
        for p in chosen:
            run_dir = tmp / RUNS_DIR / p.run_id
            run_dir.mkdir(parents=True)
            shas[p.run_id] = {}
            for name, data in sorted(files_of(p.project_id, p.folder, k).items()):
                target = (run_dir / name).resolve()
                if not target.is_relative_to(run_dir.resolve()):
                    raise ExportRefused(f"refused: run file {name!r} leaves its folder")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                shas[p.run_id][name] = hashlib.sha256(data).hexdigest()
        bills, manifest = _site(chosen, k, shas)
        (tmp / BILLS_FILE).write_bytes(bills)
        (tmp / MANIFEST_FILE).write_bytes(manifest)  # last: marks a complete site
        swap_dir(tmp, out)  # on a failed swap the previous site is put back
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return PublishResult(out, k, tuple(p.run_id for p in chosen))
