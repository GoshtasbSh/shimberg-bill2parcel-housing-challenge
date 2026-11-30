"""This file holds the layer routes: the layer list, add, remove with dependents, and
the refresh job that fetches the sample county and rebuilds the parcel store.

Session 08 made it. It works only on the settings' layers and data folders, records
each removal so runs can name what is gone, and refuses statewide or other counties.
"""

from __future__ import annotations

import ast
import contextlib
import datetime as dt
import functools
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Annotated

import yaml
from b2p.public import (
    LayerForm,
    ManualStepsNeeded,
    Snapshot,
    build_store,
    download,
    keys_citing,
    license_problem,
    registry,
)
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from b2p_api import store
from b2p_api.app import ApiError, Refusal, Settings, refuse_statewide, settings_of
from b2p_api.jobs import Job, JobContext, JobRunner, RunnerDep

LAYER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
NOT_ALLOWED = "Only the sample county can be fetched (data rule)."
DATA_KEPT = (
    "The layer's data under the data folder is kept; delete it by hand if needed."
)
BUSY = "This layer has a refresh queued or running; wait for it to end."

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        422: {"model": ApiError},
    }
)
SettingsDep = Annotated[Settings, Depends(settings_of)]


class LayerOut(BaseModel):
    """One layer as the layer screen shows it."""

    id: str
    name: str
    status: str
    coverage: str | None
    snapshot: Snapshot | None
    has_data: bool
    steps: list[str]
    problem: str | None
    known_limits: list[str]
    # V28b W4-1: the manifest's source_url and licence, for the Data page's Source
    # column (its host; no publisher name is invented); None without a manifest.
    source_url: str | None = None
    license: str | None = None
    # Team lead live check 2026-11-23: how the data is collected (the first paragraph
    # of the layer's fetch.py docstring) and how to fetch it again.
    collection: str | None = None
    fetch_command: str | None = None
    join_key: str | None = None
    refresh_cadence: str | None = None
    source_files: list[str] = Field(default_factory=list)
    # Live test 2026-11-30 BUG-27: when the data was fetched (UTC), as data.lock
    # recorded it; snapshot.date is the source's own date (server Last-Modified).
    # None when data.lock has no row for the layer.
    fetched_at: dt.datetime | None = None


class RemovedLayer(BaseModel):
    """A removed layer with what used it; saved until accepted or added back."""

    layer_id: str
    steps: list[str]
    assumption_keys: list[str]
    removed_at: dt.datetime


class LayerRemoval(BaseModel):
    """The answer to a removal: the saved record and a note that the data is kept."""

    removed: RemovedLayer
    note: str


class RefreshRequest(BaseModel):
    """The counties to fetch; each must be one of the settings' sample counties."""

    model_config = ConfigDict(extra="forbid")

    counties: list[int]


_RECORDS = TypeAdapter(list[RemovedLayer])
# One lock for every change to a layers folder and to the removal records.
_LOCK = threading.Lock()
# Refresh job ids by (layers folder, layer id); a removal is refused while one of them
# is queued or running, since it would delete the folder the fetch writes into.
_REFRESHES: dict[tuple[Path, str], set[str]] = {}


def _sentence(text: str) -> str:
    text = " ".join(text.split())
    text = text[:1].upper() + text[1:]
    return text if text.endswith(".") else text + "."


def _shown(layer_id: str) -> str:
    return layer_id if LAYER_ID_RE.fullmatch(layer_id) else "that id"


def _no_layer(layer_id: str) -> Refusal:
    return Refusal(404, "no_layer", f"There is no layer {_shown(layer_id)}.")


def _scan(s: Settings) -> list[registry.LayerState]:
    try:
        return registry.scan(s.layers_dir)
    except ValueError as exc:  # a broken index.yaml (YamlError, ValidationError)
        items = registry.error_lines(exc) if isinstance(exc, ValidationError) else []
        reason = (
            f"The layer index cannot be read: {_sentence(str(exc).splitlines()[0])}"
        )
        raise Refusal(409, "layers_unreadable", reason, items) from None


@functools.lru_cache(maxsize=128)
def _doc(path: str, mtime_ns: int) -> str | None:
    """The first paragraph of a fetch.py docstring, on one line; None without one."""
    del mtime_ns  # part of the cache key only
    try:
        doc = ast.get_docstring(ast.parse(Path(path).read_text(encoding="utf-8")))
    except (OSError, SyntaxError, ValueError):
        return None
    return " ".join(doc.split("\n\n")[0].split()) if doc else None


def _collection(folder: Path) -> str | None:
    path = folder / "fetch.py"
    try:
        return _doc(str(path), path.stat().st_mtime_ns)
    except OSError:
        return None


_Fetches = dict[str, list[tuple[str, dt.datetime]]]


def _lock_file() -> Path:
    """data.lock as b2p.datalock.lock_path finds it: B2P_DATA_LOCK, else the repo's."""
    value = os.environ.get("B2P_DATA_LOCK", "").strip()
    return Path(value).expanduser() if value else download.REPO / "data.lock"


@functools.lru_cache(maxsize=4)
def _fetches_of(path: str, mtime_ns: int, size: int) -> _Fetches:
    """Source -> [(sha256, fetched_at)] of data.lock's current rows (the latest row
    of each source and county); {} when the file cannot be read."""
    del mtime_ns, size  # part of the cache key only
    try:
        entries = json.loads(Path(path).read_bytes())["entries"]
        latest = {(r["source"], r["county_fips"]): r for r in entries}
        out: _Fetches = {}
        for (source, _county), r in latest.items():
            at = str(r["fetched_at"]).replace("Z", "+00:00")
            when = dt.datetime.fromisoformat(at)
            out.setdefault(source, []).append((str(r["sha256"]), when))
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _fetches() -> _Fetches:
    path = _lock_file()
    try:
        st = path.stat()
    except OSError:
        return {}
    return _fetches_of(str(path), st.st_mtime_ns, st.st_size)


def _fetched_at(
    layer_id: str, snapshot: Snapshot | None, fetches: _Fetches
) -> dt.datetime | None:
    """Live test 2026-11-30 BUG-27: when the layer's data was fetched, as data.lock
    recorded it: the row whose sha256 is the snapshot's, else the newest current row
    of the layer; None when data.lock has no row for the layer (never guessed)."""
    rows = fetches.get(layer_id)
    if not rows:
        return None
    same = [t for sha, t in rows if snapshot is not None and sha == snapshot.sha256]
    return max(same or [t for _, t in rows])


def _out(
    state: registry.LayerState, layers_dir: Path, fetches: _Fetches | None = None
) -> LayerOut:
    m = state.manifest
    snap = m.snapshot if m else None
    return LayerOut(
        fetched_at=_fetched_at(
            state.id, snap, _fetches() if fetches is None else fetches
        ),
        id=state.id,
        name=state.name,
        status=state.status,
        coverage=m.coverage if m else None,
        snapshot=snap,
        has_data=state.has_data,
        steps=list(state.steps),
        problem=state.problem,
        known_limits=list(m.known_limits) if m else [],
        source_url=str(m.source_url) if m and m.source_url else None,
        license=m.license if m else None,
        collection=_collection(layers_dir / state.id),
        fetch_command=m.fetch_command if m else None,
        join_key=m.join_key if m else None,
        refresh_cadence=m.refresh_cadence if m else None,
        source_files=[str(u) for u in m.source_files] if m else [],
    )


def _records_path(s: Settings) -> Path:
    return s.workspace / "state" / "removed-layers.json"


def removed_layers(s: Settings) -> list[RemovedLayer]:
    """Return the recorded removals, oldest first; refuse an unreadable record file."""
    try:
        return _RECORDS.validate_json(_records_path(s).read_bytes())
    except FileNotFoundError:
        return []
    except ValueError:
        raise Refusal(
            409,
            "removed_layers_unreadable",
            "The record of removed layers cannot be read; fix or delete "
            "state/removed-layers.json.",
        ) from None


def _save_records(s: Settings, records: list[RemovedLayer]) -> None:
    path = _records_path(s)
    path.parent.mkdir(parents=True, exist_ok=True)
    store.write_bytes(path, _RECORDS.dump_json(records, indent=2) + b"\n")


def _record(s: Settings, d: registry.Dependents) -> RemovedLayer:
    """Save a removal, replacing an older one of the same id; the caller holds _LOCK."""
    record = RemovedLayer(
        layer_id=d.layer_id,
        steps=list(d.steps),
        assumption_keys=list(d.assumption_keys),
        removed_at=dt.datetime.now(dt.UTC),
    )
    kept = [r for r in removed_layers(s) if r.layer_id != d.layer_id]
    _save_records(s, [*kept, record])
    return record


def record_removed(s: Settings, d: registry.Dependents) -> None:
    """Save a removal (replacing an older one of the same id)."""
    with _LOCK:
        _record(s, d)


def _clear_record(s: Settings, layer_id: str) -> bool:
    """Drop the removal record of layer_id; the caller holds _LOCK."""
    records = removed_layers(s)
    kept = [r for r in records if r.layer_id != layer_id]
    if len(kept) == len(records):
        return False
    _save_records(s, kept)
    return True


def _assumptions_dir(s: Settings) -> Path:
    return s.assumptions.parent


def _blocker(layer_id: str, what: str, steps: list[str], keys: list[str]) -> str:
    return (
        f"layer {layer_id} {what}; steps that used it: {', '.join(steps) or 'none'}; "
        f"assumption keys that cite it: {', '.join(keys) or 'none'}"
    )


def layer_blockers(s: Settings) -> list[str]:
    """Return one line per indexed layer that is missing or invalid and per removal.

    A removal whose layer is back in the folder (added by hand) is not a blocker.
    """
    try:
        states = _scan(s)
        records = removed_layers(s)
    except Refusal as refusal:
        return [refusal.error.reason]
    lines: list[str] = []
    for state in states:
        if state.status not in ("missing", "invalid"):
            continue
        try:
            keys = keys_citing(state.id, _assumptions_dir(s))
        except ValueError:  # a broken assumptions file must not hide the blocker
            keys = ["(the assumptions folder cannot be read)"]
        what = "is missing" if state.status == "missing" else "is invalid"
        lines.append(_blocker(state.id, what, list(state.steps), keys))
    present = {state.id for state in states}
    for r in records:
        if r.layer_id not in present:
            lines.append(
                _blocker(r.layer_id, "was removed", r.steps, r.assumption_keys)
            )
    return lines


@router.get("/layers")
def list_layers(s: SettingsDep) -> list[LayerOut]:
    """Return every layer in index order with its status, snapshot and steps."""
    fetches = _fetches()
    return [_out(state, s.layers_dir, fetches) for state in _scan(s)]


@router.get("/layers/removed")
def list_removed(s: SettingsDep) -> list[RemovedLayer]:
    """Return the removed layers a run would be blocked by until accepted."""
    return removed_layers(s)


@router.post("/layers", status_code=201)
def add_layer(form: LayerForm, s: SettingsDep) -> LayerOut:
    """Add a layer from the form; refuse an existing id or a license problem."""
    s.workspace.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        known = {state.id for state in _scan(s)}
        if form.id in known or (s.layers_dir / form.id).is_symlink():
            raise Refusal(409, "layer_exists", f"Layer {form.id!r} already exists.")
        if problem := license_problem(form.license, form.free_path):
            raise Refusal(409, "license_refused", _sentence(problem))
        fd, name = tempfile.mkstemp(dir=s.workspace, prefix=".tmp-layer-form-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                yaml.safe_dump(form.model_dump(mode="json"), handle, sort_keys=False)
            state = registry.add_layer(Path(name), s.layers_dir)
        except ValueError as exc:
            raise Refusal(409, "layer_refused", _sentence(str(exc))) from None
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(name)
        _clear_record(s, form.id)
    return _out(state, s.layers_dir)


def _busy(runner: JobRunner, key: tuple[Path, str]) -> bool:
    """Return True while a refresh of the layer is queued or running; the caller holds
    _LOCK. Ended jobs (and ones a stopped runner no longer knows) are dropped."""
    live = set()
    for job_id in _REFRESHES.get(key, ()):
        with contextlib.suppress(Refusal):
            if runner.get(job_id).state in ("queued", "running"):
                live.add(job_id)
    if live:
        _REFRESHES[key] = live
    else:
        _REFRESHES.pop(key, None)
    return bool(live)


@router.delete("/layers/{layer_id}")
def remove_layer(layer_id: str, s: SettingsDep, runner: RunnerDep) -> LayerRemoval:
    """Remove a layer folder and index entry, record it and return its dependents."""
    if not LAYER_ID_RE.fullmatch(layer_id):
        raise _no_layer(layer_id)
    with _LOCK:
        known = {state.id for state in _scan(s)}
        folder = s.layers_dir / layer_id
        if layer_id not in known and not folder.exists() and not folder.is_symlink():
            raise _no_layer(layer_id)
        if _busy(runner, (s.layers_dir, layer_id)):
            raise Refusal(409, "layer_busy", BUSY)
        try:
            d = registry.remove_layer(layer_id, s.layers_dir, _assumptions_dir(s))
        except ValueError as exc:
            raise Refusal(409, "layer_refused", _sentence(str(exc))) from None
        record = _record(s, d)
    return LayerRemoval(removed=record, note=DATA_KEPT)


@router.post("/layers/removed/{layer_id}/accept", status_code=204)
def accept_removed(layer_id: str, s: SettingsDep) -> Response:
    """Accept running without a removed layer: its record is cleared."""
    with _LOCK:
        if not LAYER_ID_RE.fullmatch(layer_id) or not _clear_record(s, layer_id):
            raise Refusal(
                404,
                "no_removed_layer",
                f"There is no removed layer {_shown(layer_id)} to accept.",
            )
    return Response(status_code=204)


def _refresh_work(
    ctx: JobContext, s: Settings, layer_id: str, counties: list[int]
) -> dict[str, str]:
    """Fetch the layer for counties, rebuild the store, then close the cached store."""
    try:
        if download.data_dir().resolve() != s.data_dir.resolve():
            ctx.fail(
                "refresh_refused",
                "The engine data folder differs from the API settings; restart it.",
            )
        with ctx.step("fetch"):
            try:
                state = registry.fetch_layer(layer_id, counties, s.layers_dir)
            except ManualStepsNeeded as exc:
                ctx.fail("manual_steps", _sentence(str(exc)))
            except ValueError as exc:
                ctx.fail("refresh_refused", _sentence(str(exc)))
            snapshot = state.manifest.snapshot if state.manifest else None
            rows = snapshot.rows if snapshot else 0
            ctx.update(count=rows)
        with ctx.step("build store"):
            try:
                build_store(s.data_dir)
            except ValueError as exc:
                ctx.fail("store_failed", _sentence(str(exc)))
    finally:
        store.reset_store(s)  # also after a failed fetch or build
    return {"layer_id": layer_id, "rows": str(rows)}


@router.post("/layers/{layer_id}/refresh", status_code=202)
def refresh_layer(
    layer_id: str, body: RefreshRequest, s: SettingsDep, runner: RunnerDep
) -> Job:
    """Queue a fetch of the sample county for one layer and a store rebuild."""
    refuse_statewide(s, body.counties or ())  # ARCH-24 (f), first
    if not body.counties or not set(body.counties) <= set(s.counties):
        raise Refusal(400, "county_not_allowed", NOT_ALLOWED)
    if not LAYER_ID_RE.fullmatch(layer_id):
        raise Refusal(409, "refresh_refused", "There is no layer that id.")
    state = {st.id: st for st in _scan(s)}.get(layer_id)
    if state is None or state.manifest is None or state.status == "proposed":
        why = state.status if state else "not a known layer"
        raise Refusal(409, "refresh_refused", f"Cannot fetch {layer_id!r}: {why}.")
    big = registry.listed_over(layer_id, layers=s.layers_dir)
    if big is not None:  # V20-alachua: ask before any single download over 100 MB
        raise Refusal(
            409, "refresh_refused",
            f"{layer_id} lists a single download of {big:,} bytes, over 100 MB; ask "
            "the team lead first and fetch it on purpose from the command line.",
        )  # fmt: skip
    counties = sorted(set(body.counties))
    work = functools.partial(_refresh_work, s=s, layer_id=layer_id, counties=counties)
    with _LOCK:  # submit and register together, so a removal sees the job
        job = runner.submit("refresh", None, work)
        _REFRESHES.setdefault((s.layers_dir, layer_id), set()).add(job.id)
    return job
