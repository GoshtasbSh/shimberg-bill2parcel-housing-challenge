"""Write the static judged site (WD-4, ARCH-19, 06-DESIGN D-2.3): each project's
published_run_id only, plus the published-bills list. While k is null in
assumptions/publish.yaml every publish is refused before anything is read or
written. Session V27 (WP1b core) made it; `make publish` and the run payloads (WP1c)
come later."""

from __future__ import annotations

import json
import re
import secrets
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from b2p.grid_export import CONFIG_PATH, ExportRefused, dumps, load_config
from b2p.io import swap_dir

# Site layout (lead decision Q5, one constant set shared with V28's static adapter).
BILLS_FILE = "bills.json"
MANIFEST_FILE = "publish.json"
RUNS_DIR = "runs"
SOURCE_FILE = "source.json"
SITE_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# Files one published run adds under runs/<run_id>/, as {relative name: bytes}. WP1c
# supplies the grid and Figure payload; until then each run carries only source.json.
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


def _source_only(project_id: str, folder: Path, k: int) -> Mapping[str, bytes]:
    del folder, k
    return {SOURCE_FILE: dumps({"project_id": project_id})}


def _site(chosen: list[Published], k: int) -> tuple[bytes, bytes]:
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
        "runs": [{"project_id": p.project_id, "run_id": p.run_id} for p in chosen],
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
    run_files: RunFiles = _source_only,
) -> PublishResult:
    """Write the site to out and return what was written. The order is the refusal
    contract: k first (null or below 2 refuses before the workspace is read), then
    the selection, then a full build in a sibling temp folder swapped in at the end,
    so a refusal or a crash never leaves half a site or touches the previous one."""
    k = load_config(config).required_k()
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
        bills, manifest = _site(chosen, k)
        (tmp / BILLS_FILE).write_bytes(bills)
        for p in chosen:
            run_dir = tmp / RUNS_DIR / p.run_id
            run_dir.mkdir(parents=True)
            for name, data in sorted(run_files(p.project_id, p.folder, k).items()):
                target = (run_dir / name).resolve()
                if not target.is_relative_to(run_dir.resolve()):
                    raise ExportRefused(f"refused: run file {name!r} leaves its folder")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        (tmp / MANIFEST_FILE).write_bytes(manifest)  # last: marks a complete site
        swap_dir(tmp, out)  # on a failed swap the previous site is put back
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return PublishResult(out, k, tuple(p.run_id for p in chosen))
