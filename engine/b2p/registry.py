"""This module finds, validates, adds and removes data layers and names what uses them.

A layer is a folder layers/<id>/ with a manifest.yaml and a fetch.py; index.yaml lists
the ids. Session 02 made it so a layer deleted by hand shows as missing with its
dependents, and so a fetch swaps new data in only when it fully succeeded.
"""

import importlib.util
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import takewhile
from pathlib import Path
from typing import Literal, cast

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import yaml
from pydantic import ValidationError

from b2p.assumptions import keys_citing
from b2p.download import ManualStepsNeeded, safe_child, snapshot_of
from b2p.manifests import (
    IndexEntry,
    LayerForm,
    LayerIndex,
    LayerManifest,
    Snapshot,
    error_lines,
    form_manifest,
    license_problem,
    load_layer,
    read_index,
)
from b2p.rules import YamlError, read_yaml

__all__ = ["IndexEntry", "LayerForm", "error_lines", "license_problem", "read_index"]
REPO = Path(__file__).resolve().parents[2]
COUNTY_COUNT = 67  # DOR county numbers run 11 to 77
MANUAL = "manual steps needed: "
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_PARTITION = re.compile(r"co_no=(\d{2})")
Status = Literal["connected", "partial", "proposed", "stale", "missing", "invalid"]


@dataclass(frozen=True)
class LayerState:
    id: str
    name: str
    status: Status
    manifest: LayerManifest | None
    problem: str | None
    has_data: bool
    steps: tuple[str, ...] = ()


@dataclass(frozen=True)
class Dependents:
    layer_id: str
    steps: list[str]
    assumption_keys: list[str]


def data_dir() -> Path:
    """Return the data folder: B2P_DATA_DIR with ~ expanded, else <repo>/data."""
    value = os.environ.get("B2P_DATA_DIR", "").strip()
    return Path(value).expanduser() if value else REPO / "data"


def layers_dir() -> Path:
    """Return the layers folder: B2P_LAYERS_DIR (used by tests), else <repo>/layers."""
    value = os.environ.get("B2P_LAYERS_DIR", "").strip()
    return Path(value).expanduser() if value else REPO / "layers"


def _has_data(layer_id: str) -> bool:
    folder = data_dir() / layer_id
    return _SLUG.fullmatch(layer_id) is not None and any(folder.rglob("*.parquet"))


def _folder_state(folder: Path, entry: IndexEntry | None) -> LayerState:
    """Return one layer's state from its manifest, or missing or invalid with why."""
    layer_id = folder.name
    name = entry.name if entry else layer_id
    steps = tuple(entry.consumer_steps) if entry else ()
    if not folder.is_dir():
        why = f"layers/{layer_id}/ is missing; restore it from git or remove it"
        has = _has_data(layer_id)
        return LayerState(layer_id, name, "missing", None, why, has, steps)
    try:
        m = load_layer(folder / "manifest.yaml")
    except FileNotFoundError:
        problem = "manifest.yaml not found"
    except ValidationError as err:
        problem = "; ".join(error_lines(err))
    except (YamlError, OSError) as exc:
        problem = " ".join(str(exc).split())
    else:
        if m.id == layer_id:
            has, steps = _has_data(m.id), tuple(m.consumer_steps)
            return LayerState(layer_id, m.name, m.status, m, None, has, steps)
        problem = f"manifest id {m.id!r} does not match folder name {layer_id!r}"
    return LayerState(layer_id, name, "invalid", None, problem, False, steps)


def scan(layers: Path | None = None) -> list[LayerState]:
    """Return every layer in index order, then unindexed folders by name."""
    root = layers or layers_dir()
    entries = {e.id: e for e in read_index(root)}
    found = {
        p.name
        for p in (root.iterdir() if root.is_dir() else [])
        if p.is_dir() and not p.name.startswith((".", "_"))
    }
    ids = [*entries, *sorted(found - set(entries))]
    return [_folder_state(root / i, entries.get(i)) for i in ids]


def active_layers(layers: Path | None = None) -> list[str]:
    """Return ids of layers that may feed a run: not proposed, missing or invalid."""
    inactive = ("proposed", "missing", "invalid")
    return [s.id for s in scan(layers) if s.status not in inactive]


def dependents(
    layer_id: str, layers: Path | None = None, assumptions_dir: Path | None = None
) -> Dependents:
    """Return the steps that use a layer and the assumption keys that cite it."""
    state = {s.id: s for s in scan(layers)}.get(layer_id)
    steps = list(state.steps) if state else []
    keys = keys_citing(layer_id, assumptions_dir or REPO / "assumptions")
    return Dependents(layer_id, steps, keys)


def _write_yaml(path: Path, data: object, header: str) -> None:
    """Write YAML atomically under the file's leading # lines, else under header."""
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = takewhile(lambda ln: ln.startswith("#"), old.splitlines(keepends=True))
    kept = "".join(ln.rstrip("\r\n") + "\n" for ln in lines)
    body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text((kept or header) + body, encoding="utf-8")
    os.replace(tmp, path)


def write_manifest(path: Path, manifest: LayerManifest) -> None:
    """Write a manifest, keeping the file's leading # comment lines."""
    name = " ".join(manifest.name.split())
    header = f"# Layer manifest for {name}, written by the b2p layer registry.\n" + (
        "# Session 02 made the registry; edit by hand or with the b2p data commands.\n"
    )
    _write_yaml(path, manifest.model_dump(mode="json"), header)


def _write_index(layers: Path, entries: list[IndexEntry]) -> None:
    data = LayerIndex(layers=entries).model_dump(mode="json")
    _write_yaml(layers / "index.yaml", data, "# The list of every known data layer.\n")


def _layer_folder(layer_id: str, layers: Path) -> Path:
    """Return layers/<id> after checking the id is a slug and not a symbolic link.

    A slug has no / or .. part, so without a link the folder is a direct child.
    """
    if _SLUG.fullmatch(layer_id) is None:
        raise ValueError(f"{layer_id!r} is not a layer id (lowercase slug)")
    folder = layers.resolve() / layer_id
    if folder.is_symlink():
        raise ValueError(f"layers/{layer_id} is a symbolic link; refusing to touch it")
    return folder


def add_layer(form_path: Path, layers: Path | None = None) -> LayerState:
    """Add a layer from a form; refuse an existing id or a license problem."""
    root = layers or layers_dir()
    form = LayerForm.model_validate(read_yaml(form_path))
    folder = _layer_folder(form.id, root)
    entries = read_index(root)
    if folder.exists() or any(e.id == form.id for e in entries):
        raise ValueError(f"layer {form.id!r} already exists")
    problem = license_problem(form.license, form.free_path)
    if problem:
        raise ValueError(problem)
    folder.mkdir(parents=True)
    write_manifest(folder / "manifest.yaml", form_manifest(form))
    entry = IndexEntry(id=form.id, name=form.name, consumer_steps=form.consumer_steps)
    _write_index(root, [*entries, entry])
    return _folder_state(folder, entry)


def remove_layer(
    layer_id: str, layers: Path | None = None, assumptions_dir: Path | None = None
) -> Dependents:
    """Delete layers/<id>/ and its index entry and return its dependents; data stays."""
    root = layers or layers_dir()
    folder = _layer_folder(layer_id, root)
    entries = read_index(root)
    if not folder.exists() and all(e.id != layer_id for e in entries):
        raise ValueError(f"no layer {layer_id!r} in {root}")
    deps = dependents(layer_id, root, assumptions_dir)
    if folder.exists():
        shutil.rmtree(folder)
    _write_index(root, [e for e in entries if e.id != layer_id])
    return deps


def _row(s: LayerState) -> tuple[str, ...]:
    snap = s.manifest.snapshot if s.manifest else None
    date = snap.date.isoformat() if snap else "-"
    rows = f"{snap.rows:,}" if snap else "-"
    coverage = s.manifest.coverage if s.manifest else "-"
    return (s.id, s.status, date, rows, coverage, ", ".join(s.steps) or "-")


def status_table(states: list[LayerState]) -> str:
    """Return a fixed-width table of the layers, then one line per problem."""
    head: tuple[str, ...] = ("id", "status", "snapshot", "rows", "coverage", "used by")
    rows = [head, *(_row(s) for s in states)]
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    lines = ["  ".join([*map(str.ljust, r[:5], widths), r[5]]) for r in rows]
    lines += [f"{s.id}: {s.problem}" for s in states if s.problem]
    return "\n".join(lines)


FetchFunction = Callable[[Path, list[int] | None], Snapshot]


def fetch_function(layer_id: str, layers: Path | None = None) -> FetchFunction:
    """Load layers/<id>/fetch.py by its file path and return its fetch function."""
    script = _layer_folder(layer_id, layers or layers_dir()) / "fetch.py"
    name = "b2p_layer_" + layer_id.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, script)
    if script.is_symlink() or not script.is_file() or spec is None or not spec.loader:
        raise ValueError(f"layers/{layer_id}/fetch.py not found; nothing to fetch")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "fetch", None)):
        raise ValueError(f"layers/{layer_id}/fetch.py has no fetch function")
    return cast(FetchFunction, module.fetch)


def _coverage(folder: Path, layer_id: str) -> tuple[Status, str]:
    """Return connected or partial and the coverage text for a fetched folder."""
    if (folder / f"{layer_id}.parquet").is_file():
        return "connected", "statewide"
    found = [(_PARTITION.fullmatch(p.name), p) for p in folder.iterdir()]
    numbers = sorted(
        n
        for m, p in found
        if m and 11 <= (n := int(m[1])) <= 77 and (p / "part.parquet").is_file()
    )
    if not numbers:
        raise ValueError(f"the {layer_id} fetch wrote no Parquet file")
    text = f"{len(numbers)} of {COUNTY_COUNT} counties"
    if len(numbers) == COUNTY_COUNT:
        return "connected", text
    return "partial", f"{text} ({', '.join(map(str, numbers))})"


def _refuse_empty(folder: Path, layer_id: str) -> None:
    """Raise when a Parquet file the fetch wrote has no rows; a filter matched none."""
    for path in sorted(folder.rglob("*.parquet")):
        if pq.read_metadata(path).num_rows == 0:
            rel = path.relative_to(folder).as_posix()
            raise ValueError(f"the {layer_id} fetch wrote an empty Parquet file {rel}")


def _swap_in(new: Path, final: Path, merge: bool) -> None:
    """Replace final with new by two renames; with merge, old partitions are kept."""
    for part in final.glob("co_no=*") if merge else []:
        if not (new / part.name).exists():
            shutil.copytree(part, new / part.name, copy_function=os.link)
    old = new.with_name(new.name + "-old")
    if final.exists():
        os.replace(final, old)
    try:
        os.replace(new, final)
    except OSError:
        if old.exists():
            os.replace(old, final)
        raise
    shutil.rmtree(old, ignore_errors=True)


def fetch_layer(
    layer_id: str, counties: list[int] | None = None, layers: Path | None = None
) -> LayerState:
    """Run one layer's fetch into a temp folder, swap it in and record the snapshot.

    Any failure, ManualStepsNeeded included, leaves the old data and manifest as they
    were. With counties given, partitions of other counties already present are kept.
    """
    root = layers or layers_dir()
    state = {s.id: s for s in scan(root)}.get(layer_id)
    if state is None or state.manifest is None or state.status == "proposed":
        why = state.status if state else "not a known layer"
        raise ValueError(f"cannot fetch {layer_id!r}: {why}")
    fetch = fetch_function(layer_id, root)
    final, scratch = safe_child(data_dir(), layer_id), safe_child(data_dir(), "tmp")
    scratch.mkdir(parents=True, exist_ok=True)
    new = Path(tempfile.mkdtemp(prefix=f"{layer_id}-", dir=scratch))
    try:
        snap = fetch(new, counties)
        if not isinstance(snap, Snapshot):
            raise ValueError(f"the {layer_id} fetch did not return a Snapshot")
        _coverage(new, layer_id)  # raises when the fetch wrote no Parquet
        _refuse_empty(new, layer_id)
        _swap_in(new, final, merge=counties is not None)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    status, coverage = _coverage(final, layer_id)
    snapshot = snapshot_of(final, snap.date)
    fields = {"status": status, "coverage": coverage, "snapshot": snapshot}
    manifest = LayerManifest(**(state.manifest.model_dump() | fields))
    write_manifest(root / layer_id / "manifest.yaml", manifest)
    return _folder_state(root / layer_id, None)


def fetch_all(
    counties: list[int] | None = None, layers: Path | None = None
) -> list[LayerState]:
    """Fetch every layer with a fetch.py in index order, going on after a failure.

    A failed layer comes back unchanged with problem set; manual steps start MANUAL.
    """
    root = layers or layers_dir()
    results = []
    for state in scan(root):
        if state.status == "proposed" or not (root / state.id / "fetch.py").is_file():
            continue
        try:
            results.append(fetch_layer(state.id, counties, root))
        except ManualStepsNeeded as exc:
            results.append(replace(state, problem=MANUAL + str(exc)))
        except Exception as exc:  # one broken layer must not stop the others
            results.append(replace(state, problem=f"fetch failed: {exc}"))
    return results
