"""This file keeps the API's files: project folders, atomic writes, locks and models.

Session 08 made it. Every write goes to a temp file in the target folder and is renamed
into place, project ids are checked before any path is joined, and the parcel store is
opened once per data folder.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import threading
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from b2p.public import BillCheck, BillMetadata, atomic_write
from pydantic import BaseModel, ConfigDict

from b2p_api.app import Refusal, Settings

if TYPE_CHECKING:
    import duckdb

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SLUG_MAX = 40


class ProjectSettings(BaseModel):
    """Per-project switches the screens can change."""

    model_config = ConfigDict(extra="forbid")

    summary_enabled: bool = True


class BillInfo(BaseModel):
    """The stored bill; original_name is for display only and never used as a path."""

    stored_name: str
    original_name: str
    kind: Literal["pdf", "text", "url"]
    url: str | None
    bytes: int
    sha256: str
    uploaded_at: dt.datetime
    metadata: BillMetadata | None
    warnings: list[str]
    # Step 2 E: bill, statute or neither, and the state it names (None: stored
    # before the check existed).
    check: BillCheck | None = None


class DraftInfo(BaseModel):
    """The current rule draft of a project, at drafts/<rules_id>.yaml."""

    rules_id: str
    file: str
    hash: str
    compiled_at: dt.datetime
    log_file: str


class RulesVersion(BaseModel):
    """One committed version at rules/<rules_id>-<version>.yaml, never rewritten."""

    version: str
    hash: str
    file: str
    note: str
    committed_at: dt.datetime
    reviewer: str | None
    # BUG-26 item 1: SHA-256 of the exact bytes written to the file (shasum -a 256);
    # None for a version committed before this field existed.
    file_sha256: str | None = None


class Project(BaseModel):
    """What project.json holds."""

    id: str
    title: str
    created_at: dt.datetime
    label: str
    bill: BillInfo | None = None
    draft: DraftInfo | None = None
    rules_versions: list[RulesVersion] = []
    published_run_id: str | None = None
    archived_run_ids: list[str] = []
    settings: ProjectSettings = ProjectSettings()


def new_project_id(title: str) -> str:
    """Return <slug>-<6 hex> from the title's ASCII letters and digits, or p-<6 hex>."""
    decomposed = unicodedata.normalize("NFKD", title)
    # Accent marks split off by NFKD are dropped, so "Cafe" with an accent reads "cafe".
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    slug = slug[:SLUG_MAX].strip("-")
    return f"{slug or 'p'}-{secrets.token_hex(3)}"


def projects_root(s: Settings) -> Path:
    """Return <workspace>/projects."""
    return s.workspace / "projects"


def _no_project(project_id: str) -> Refusal:
    shown = project_id if ID_RE.fullmatch(project_id) else "that id"
    return Refusal(404, "no_project", f"There is no project {shown}.")


def _inside(s: Settings, project_id: str) -> Path:
    if not ID_RE.fullmatch(project_id):
        raise _no_project(project_id)
    root = projects_root(s).resolve()
    path = (root / project_id).resolve()
    if path.parent != root:
        raise _no_project(project_id)
    return path


def project_dir(s: Settings, project_id: str) -> Path:
    """Return an existing project's folder; 404 no_project for a bad or absent id."""
    path = _inside(s, project_id)
    if not (path / "project.json").is_file():
        raise _no_project(project_id)
    return path


def _atomic(path: Path, data: bytes) -> None:
    atomic_write(path, data, mode=0o600)  # project files stay owner-only


def write_json(path: Path, model_or_dict: BaseModel | dict[str, Any]) -> None:
    """Write JSON atomically (b2p.io.atomic_write through the facade)."""
    if isinstance(model_or_dict, BaseModel):
        text = model_or_dict.model_dump_json(indent=2)
    else:
        text = json.dumps(model_or_dict, indent=2, ensure_ascii=False, default=str)
    _atomic(path, (text + "\n").encode("utf-8"))


def write_bytes(path: Path, data: bytes) -> None:
    """Write bytes atomically."""
    _atomic(path, data)


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text atomically."""
    _atomic(path, text.encode("utf-8"))


_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def project_lock(project_id: str) -> threading.Lock:
    """Return the one lock of a project, held for every read-modify-write."""
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(project_id, threading.Lock())


def read_project(s: Settings, project_id: str) -> Project:
    """Read project.json of an existing project."""
    path = project_dir(s, project_id) / "project.json"
    return Project.model_validate_json(path.read_bytes())


def save_project(s: Settings, p: Project) -> None:
    """Write project.json atomically; the folder is made when it is new."""
    path = _inside(s, p.id)
    path.mkdir(parents=True, exist_ok=True)
    write_json(path / "project.json", p)


def create_project(s: Settings, title: str) -> Project:
    """Make a new project folder under a fresh id and save its project.json."""
    root = projects_root(s)
    root.mkdir(parents=True, exist_ok=True)
    while True:
        project_id = new_project_id(title)
        try:
            # mkdir without exist_ok claims the id, so two creates never share a folder.
            (root / project_id).mkdir()
        except FileExistsError:
            continue
        break
    project = Project(
        id=project_id, title=title, created_at=dt.datetime.now(dt.UTC), label=s.label
    )
    save_project(s, project)
    return project


def list_projects(s: Settings) -> list[tuple[Project, Path]]:
    """Return every readable project with its folder, oldest first.

    Symlinked entries and folders without a readable project.json are skipped; the
    root is resolved once, so a long list costs one small read per project.
    """
    root = projects_root(s).resolve()
    try:
        entries = list(os.scandir(root))
    except FileNotFoundError:
        return []
    found: list[tuple[Project, Path]] = []
    for entry in entries:
        if not ID_RE.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):
            continue
        folder = root / entry.name
        try:
            project = Project.model_validate_json(
                (folder / "project.json").read_bytes()
            )
        except (ValueError, OSError):
            continue
        found.append((project, folder))
    return sorted(found, key=lambda pair: (pair[0].created_at, pair[0].id))


def run_count(folder: Path) -> int:
    """Count the run folders in a project folder (temp folders left out)."""
    try:
        entries = list(os.scandir(folder / "runs"))
    except (FileNotFoundError, NotADirectoryError):
        return 0
    return sum(1 for e in entries if e.is_dir() and not e.name.startswith(".tmp-"))


_STORE_GUARD = threading.Lock()
_STORES: dict[Path, tuple[duckdb.DuckDBPyConnection, int]] = {}
store_generation = 0


def store_cursor(s: Settings) -> duckdb.DuckDBPyConnection:
    """Return a cursor of the cached read-only store, reopened when the file changes."""
    from b2p.public import STORE, connect_store

    key = s.data_dir.resolve()
    mtime = (key / STORE).stat().st_mtime_ns
    with _STORE_GUARD:
        cached = _STORES.get(key)
        if cached is None or cached[1] != mtime:
            if cached is not None:
                cached[0].close()
            _STORES[key] = (connect_store(key), mtime)
        return _STORES[key][0].cursor()


def reset_store(s: Settings) -> None:
    """Close the cached store connection of s.data_dir and bump store_generation."""
    global store_generation
    with _STORE_GUARD:
        cached = _STORES.pop(s.data_dir.resolve(), None)
        if cached is not None:
            cached[0].close()
        store_generation += 1
