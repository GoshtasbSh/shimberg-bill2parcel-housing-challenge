"""This module finds, validates, adds and removes data layers and names what uses them.

A layer is a folder layers/<id>/ with a manifest.yaml and a fetch.py; index.yaml lists
the ids. Session 02 made it so a layer deleted by hand shows as missing with its
dependents, and so a fetch swaps new data in only when it fully succeeded. The Session
03 performance pass made fetch_all run several layers at once, each in its own process;
a review made those processes stop on Ctrl-C or when their parent dies. Session V03
made a fetch commit through datalock.commit_fetch: a new immutable object, data.lock
rows, a new generation and one pointer swap, so a running reader keeps its old data.
Session V11b added the data.lock rows of the vintage objects a layer catalogues.
"""

import fcntl
import importlib.util
import multiprocessing
import multiprocessing.connection
import multiprocessing.synchronize
import os
import pickle
import re
import shutil
import signal
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass, field, replace
from itertools import takewhile
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Literal, NoReturn, cast

import yaml
from pydantic import ValidationError

from b2p import states, transient
from b2p.assumptions import keys_citing
from b2p.datalock import commit_fetch, layer_dir, refuse_licence
from b2p.download import REPO, ManualStepsNeeded, data_dir
from b2p.io import atomic_write
from b2p.manifests import (
    IndexEntry,
    LayerForm,
    LayerIndex,
    LayerManifest,
    Snapshot,
    UserLayerForm,
    error_lines,
    form_manifest,
    license_problem,
    load_layer,
    read_index,
)
from b2p.rules import YamlError, read_yaml
from b2p.store import partitions, scratch_folder
from b2p.transport import layer_hosts
from b2p.vintage import lock_rows as vintage_rows

__all__ = ["IndexEntry", "data_dir", "error_lines", "license_problem", "read_index"]
# Counties of the active state pack (Florida: 67, DOR county numbers 11 to 77).
COUNTY_COUNT = len(states.active().counties)
# fetch --all runs at most this many layer fetches at once, each in its own process.
FETCH_WORKERS = min(8, os.cpu_count() or 1)
# fetch_all waits in steps this long, so Ctrl-C reaches it at once even when the
# signal lands on a thread other than the main one (a blocked wait would miss it).
WAIT_STEP = 0.1
MANUAL = "manual steps needed: "
# Session F7 for V34 (G1, lead decision 2026-11-22): a sample fetch (make fetch-sample)
# never pulls a single file over 100 MB (CLAUDE.md: ask before any single download over
# 100 MB); a layer whose manifest lists a larger download is skipped and named.
SAMPLE_MAX_BYTES = 100_000_000
SKIPPED = "skipped by the sample fetch: "
# A fetch process stops on these, as when its parent stops it or dies.
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
# A fetch process takes this lock around its swap and manifest write, and a stop takes
# it before the process ends, so a stop never leaves new data beside an old manifest.
_COMMIT = threading.Lock()
# In a fetch_all process, a lock shared with the parent is held with _COMMIT; the
# parent takes it before it kills the process, so the kill never lands mid-commit.
_SHARED_COMMIT: AbstractContextManager[object] = nullcontext()
_ABANDONED = threading.Event()  # set once this process is stopping; nothing swaps in
_SCRATCH: set[Path] = set()  # scratch folders of fetches running in this process
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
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


def layers_dir() -> Path:
    """Return the layers folder: B2P_LAYERS_DIR (used by tests), else <repo>/layers."""
    value = os.environ.get("B2P_LAYERS_DIR", "").strip()
    return Path(value).expanduser() if value else REPO / "layers"


def _has_data(layer_id: str) -> bool:
    if _SLUG.fullmatch(layer_id) is None:
        return False
    return any(layer_dir(layer_id, data_dir()).rglob("*.parquet"))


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


USER_DIR = "user"  # layers/user/<id>/: the user layers (V25b, add_user_layer)


def scan(layers: Path | None = None) -> list[LayerState]:
    """Return every layer in index order, then unindexed folders by name."""
    root = layers or layers_dir()
    entries = {e.id: e for e in read_index(root)}
    dirs = root.iterdir() if root.is_dir() else []
    found = {
        p.name
        for p in dirs
        if p.is_dir() and not p.name.startswith((".", "_")) and p.name != USER_DIR
    }  # V25b (checker B2): layers/user/ holds user layers, it is not a layer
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
    steps = next((list(s.steps) for s in scan(layers) if s.id == layer_id), [])
    keys = keys_citing(layer_id, assumptions_dir or REPO / "assumptions")
    return Dependents(layer_id, steps, keys)


def _write_yaml(path: Path, data: object, header: str) -> None:
    """Write YAML atomically under the file's leading # lines, else under header."""
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = takewhile(lambda ln: ln.startswith("#"), old.splitlines(keepends=True))
    kept = "".join(ln.rstrip("\r\n") + "\n" for ln in lines)
    body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    atomic_write(path, (kept or header) + body)


def write_manifest(path: Path, manifest: LayerManifest) -> None:
    """Write a manifest, keeping the file's leading # comment lines."""
    name = " ".join(manifest.name.split())
    header = f"# Layer manifest for {name}, written by the b2p layer registry.\n" + (
        "# Session 02 made the registry; edit by hand or with the b2p data commands.\n"
    )
    # V25b: a manifest without a fallback keeps its bytes (no fallback: null line)
    body = manifest.model_dump(
        mode="json", exclude={"fallback"} if manifest.fallback is None else None
    )
    if not body.get("source_files"):  # V20-vac: an empty list stays out of the YAML
        body.pop("source_files", None)
    if body.get("download") is None:  # F7 for V34 (G1): unlisted sizes stay out too
        body.pop("download", None)
    _write_yaml(path, body, header)


def _write_index(layers: Path, entries: list[IndexEntry]) -> None:
    data = LayerIndex(layers=entries).model_dump(mode="json")
    _write_yaml(layers / "index.yaml", data, "# The list of every known data layer.\n")


def _layer_folder(layer_id: str, layers: Path) -> Path:
    """Return layers/<id>, refusing an id that is not a slug or is a symbolic link."""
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
    if problem := license_problem(form.license, form.free_path):
        raise ValueError(problem)
    folder.mkdir(parents=True)
    write_manifest(folder / "manifest.yaml", form_manifest(form))
    entry = IndexEntry(id=form.id, name=form.name, consumer_steps=form.consumer_steps)
    _write_index(root, [*entries, entry])
    return _folder_state(folder, entry)


def add_user_layer(form_path: Path, keys: set[str], layers: Path | None = None) -> Path:
    """Validate a user layer form and copy it to layers/user/<id>/ (session V25b, lead
    Q1): the manifest plus the form itself, which keeps the access date and the
    assumption key. Refuse an existing id, a key not in keys (the assumption set's
    keys) or a licence the gate refuses (V03, D-2.4). Return the folder."""
    root = (layers or layers_dir()) / USER_DIR
    form = UserLayerForm.model_validate(read_yaml(form_path))
    if form.feeds_key not in keys:
        raise ValueError(
            f"refused: {form.feeds_key!r} is not an assumption key of the active set"
        )
    if problem := license_problem(form.license, form.free_path):
        raise ValueError(f"refused: {problem}")
    if (layers or layers_dir()).joinpath(form.id).exists():
        raise ValueError(f"refused: layer {form.id!r} already exists")
    folder = _layer_folder(form.id, root)
    if folder.exists():
        raise ValueError(f"refused: user layer {form.id!r} already exists")
    base = LayerForm.model_validate(
        form.model_dump(mode="json", exclude={"access_date", "feeds_key"})
    )
    folder.mkdir(parents=True)
    write_manifest(folder / "manifest.yaml", form_manifest(base))
    _write_yaml(
        folder / "form.yaml",
        form.model_dump(mode="json"),
        "# The user layer form as added (session V25b): access date and the key.\n",
    )
    return folder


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
    numbers = [int(p.parent.name.removeprefix("co_no=")) for p in partitions(folder)]
    if not numbers:
        raise ValueError(f"the {layer_id} fetch wrote no Parquet file")
    text = f"{len(numbers)} of {COUNTY_COUNT} counties"
    if len(numbers) == COUNTY_COUNT:
        return "connected", text
    return "partial", f"{text} ({', '.join(map(str, numbers))})"


def _refuse_empty(folder: Path, layer_id: str) -> None:
    """Raise when a Parquet file the fetch wrote has no rows; a filter matched none."""
    import pyarrow.parquet as pq  # type: ignore[import-untyped]  # loaded when used

    for path in sorted(folder.rglob("*.parquet")):
        if pq.read_metadata(path).num_rows == 0:
            rel = path.relative_to(folder).as_posix()
            raise ValueError(f"the {layer_id} fetch wrote an empty Parquet file {rel}")


class FetchStopped(Exception):
    """The fetch process was told to stop before it swapped its data in."""


@contextmanager
def _layer_lock(folder: Path, layer_id: str) -> Iterator[None]:
    """Hold an exclusive lock on the layer's folder; refuse when another fetch has it.

    The lock goes with the open descriptor, so a fetch that dies releases it."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                f"another fetch of {layer_id} is running; let it finish first"
            ) from None
        yield
    finally:
        os.close(fd)


def fetch_layer(
    layer_id: str, counties: list[int] | None = None, layers: Path | None = None
) -> LayerState:
    """Run one layer's fetch into a temp folder, commit it and record the snapshot.

    The commit (datalock.commit_fetch) makes the data a new immutable object, appends
    data.lock rows, makes a new generation and swaps data/current; a refused or
    unclassified licence or a missing source_url refuses the fetch (fail closed).
    Any failure, ManualStepsNeeded included, leaves the old data, lock and manifest as
    they were. With counties given, partitions of other counties already present are
    kept. Two fetches of one layer never run at once: the second is refused.
    """
    root = layers or layers_dir()
    state = {s.id: s for s in scan(root)}.get(layer_id)
    if state is None or state.manifest is None or state.status == "proposed":
        why = state.status if state else "not a known layer"
        raise ValueError(f"cannot fetch {layer_id!r}: {why}")
    refuse_licence(layer_id, state.manifest.license)
    with _layer_lock(root / layer_id, layer_id):
        fetch = fetch_function(layer_id, root)
        data = data_dir()
        new = scratch_folder(data, f"{layer_id}-")
        _SCRATCH.add(new)
        try:
            source = state.manifest.source_url
            with layer_hosts([str(source)] if source else []):  # V32 F4
                snap = fetch(new, counties)
            if not isinstance(snap, Snapshot):
                raise ValueError(f"the {layer_id} fetch did not return a Snapshot")
            _coverage(new, layer_id)  # raises when the fetch wrote no Parquet
            _refuse_empty(new, layer_id)
            with _COMMIT, _SHARED_COMMIT:
                if _ABANDONED.is_set():
                    raise FetchStopped(f"the {layer_id} fetch was stopped")
                extra = vintage_rows(new, layer_id, state.manifest.license)
                final, snapshot = commit_fetch(
                    layer_id, new, counties, state.manifest, snap.date, extra_rows=extra
                )
                status, coverage = _coverage(final, layer_id)
                fields = {"status": status, "coverage": coverage, "snapshot": snapshot}
                manifest = LayerManifest(**(state.manifest.model_dump() | fields))
                write_manifest(root / layer_id / "manifest.yaml", manifest)
        finally:
            _SCRATCH.discard(new)
            shutil.rmtree(new, ignore_errors=True)
    return _folder_state(root / layer_id, None)


def _fetch_or_problem(
    state: LayerState, counties: list[int] | None, root: Path
) -> LayerState:
    """Fetch one layer; a failure comes back as the old state with problem set."""
    try:
        return fetch_layer(state.id, counties, root)
    except ManualStepsNeeded as exc:
        return replace(state, problem=MANUAL + str(exc))
    except Exception as exc:  # one broken layer must not stop the others
        return replace(state, problem=f"fetch failed: {exc}")


def _abandon(code: int) -> NoReturn:
    """End this fetch process now, after any swap in progress, leaving no scratch
    folder, raw download or .part file behind."""
    _ABANDONED.set()
    with _COMMIT:  # a swap and manifest write already started finish first
        for child in multiprocessing.active_children():
            child.kill()  # a geometry repair process, for example
        for folder in _SCRATCH.copy():
            shutil.rmtree(folder, ignore_errors=True)
        transient.remove_all()  # raw downloads and .part files the fetchers' own
        # finally blocks would have deleted; os._exit runs none of them
        for stream in (sys.stdout, sys.stderr):
            with suppress(OSError, ValueError):
                stream.flush()
        os._exit(code)


def _watch(parent: Connection, wake: int) -> None:
    """Wait for the parent's end of the pipe to close (stopped or dead) or for one of
    the STOP_SIGNALS; another signal with a Python handler is passed over."""
    while True:
        ready = multiprocessing.connection.wait([parent, wake])
        if wake in ready:
            for number in os.read(wake, 64):
                if number in STOP_SIGNALS:
                    _abandon(128 + number)
        if parent in ready:
            _abandon(1)


def _ignore(signum: int, frame: object) -> None:
    """Python-level no-op; the C handler has already written to the wakeup pipe."""


def _guard(parent: Connection) -> None:
    """Make this fetch process stop safely when its parent stops it or dies, or when
    it gets SIGINT, SIGTERM or SIGHUP; a watcher thread does it even while the main
    thread is inside a long C call. A stop signal this process inherited as ignored
    (nohup ignores SIGHUP, a background job SIGINT) stays ignored, as it does in the
    parent and in a one-worker fetch; the parent pipe still catches its stop or
    death."""
    wake, wake_w = os.pipe()
    os.set_blocking(wake_w, False)
    signal.set_wakeup_fd(wake_w, warn_on_full_buffer=False)
    for sig in STOP_SIGNALS:
        if signal.getsignal(sig) != signal.SIG_IGN:
            signal.signal(sig, _ignore)
    threading.Thread(target=_watch, args=(parent, wake), daemon=True).start()


def _fetch_child(
    send: Connection,
    parent: Connection,
    commit: multiprocessing.synchronize.Lock,
    state: LayerState,
    counties: list[int] | None,
    root: Path,
) -> None:
    """Send back the fetched or failed state (in the layer's own process)."""
    global _SHARED_COMMIT
    _SHARED_COMMIT = commit
    _guard(parent)
    send.send(_fetch_or_problem(state, counties, root))


@dataclass
class _Running:
    """The fetch processes of one fetch_all and the parent's end of each one's pipe;
    closing that end tells the process to stop, and so does the parent's death."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    stopping: bool = False
    alive: dict[BaseProcess, Connection] = field(default_factory=dict)
    started: list[tuple[BaseProcess, multiprocessing.synchronize.Lock]] = field(
        default_factory=list
    )

    def release(self, child: BaseProcess) -> None:
        with self.lock:
            end = self.alive.pop(child, None)
        if end is not None:
            end.close()

    def stop(self) -> None:
        """Start no more fetches and tell the running ones to stop."""
        with self.lock:
            self.stopping = True
            ends, self.alive = list(self.alive.values()), {}
        for end in ends:
            end.close()

    def kill(self) -> None:
        """Kill every fetch process, each only once it holds no commit: one in the
        middle of its swap and manifest write is waited for."""
        with self.lock:
            children = list(self.started)
        for child, commit in children:
            while child.is_alive() and not commit.acquire(timeout=WAIT_STEP):
                pass
            if child.is_alive():
                child.kill()


def _fetch_apart(
    state: LayerState, counties: list[int] | None, root: Path, running: _Running
) -> LayerState:
    """Fetch one layer in a process of its own, so a crash, a module global or the
    memory of one fetch cannot reach another; a process that ends without an answer
    is that layer's failure. Each fetch keeps its own caps, budgets and deadlines."""
    ctx = multiprocessing.get_context("spawn")
    recv, send = ctx.Pipe(duplex=False)
    parent, alive = ctx.Pipe(duplex=False)  # only this process holds alive
    commit = ctx.Lock()
    args = (send, parent, commit, state, counties, root)
    child = ctx.Process(target=_fetch_child, args=args)
    with running.lock:
        if running.stopping:
            for end in (recv, send, parent, alive):
                end.close()
            return replace(state, problem="fetch failed: stopped before it started")
        child.start()
        running.alive[child] = alive
        running.started.append((child, commit))
    send.close()  # so a child that dies leaves recv at end of file
    parent.close()
    try:
        try:
            got: LayerState = recv.recv()
        except (EOFError, OSError, pickle.UnpicklingError):
            child.join()
            why = f"the fetch process ended with exit code {child.exitcode}"
            return replace(state, problem=f"fetch failed: {why}")
        child.join()
        return got
    finally:
        running.release(child)
        if child.is_alive():
            child.kill()
            child.join()
        recv.close()


def _over(state: LayerState, max_bytes: int | None) -> bool:
    d = state.manifest.download if state.manifest is not None else None
    return max_bytes is not None and d is not None and d.listed_bytes > max_bytes


def listed_over(
    layer_id: str, max_bytes: int = SAMPLE_MAX_BYTES, layers: Path | None = None
) -> int | None:
    """Return the listed bytes of a layer whose manifest lists a single download over
    max_bytes, else None (V20-alachua: the CLI and the API ask before such a fetch,
    CLAUDE.md "ask before any single download over 100 MB")."""
    root = layers or layers_dir()
    folder = root / layer_id
    if not folder.is_dir():
        return None
    entries = {e.id: e for e in read_index(root)}
    state = _folder_state(folder, entries.get(layer_id))
    if not _over(state, max_bytes) or state.manifest is None:
        return None
    d = state.manifest.download
    return None if d is None else int(d.listed_bytes)


def skipped_problem(state: LayerState) -> str:
    """The SKIPPED problem of a layer listing a download over the cap: its listed size,
    extent and the exact command that fetches it on purpose, its manifest
    fetch_command plus --allow-large (V20-alachua); "" when no download is listed."""
    m = state.manifest
    if m is None or m.download is None:
        return ""
    d = m.download
    cmd = f"{m.fetch_command} --allow-large".replace(
        "--allow-large --allow-large", "--allow-large"
    )
    return (
        f"{SKIPPED}its largest download is listed at {d.listed_bytes:,} bytes "
        f"({d.extent}; {d.listed}); ask the team lead first, then fetch it on purpose "
        f"with: {cmd}"
    )


def _skipped(state: LayerState) -> LayerState:
    """The state of a layer the capped fetch skips, with skipped_problem."""
    problem = skipped_problem(state)
    return replace(state, problem=problem) if problem else state


def fetch_all(
    counties: list[int] | None = None,
    layers: Path | None = None,
    workers: int | None = None,
    max_bytes: int | None = None,
) -> list[LayerState]:
    """Fetch every layer with a fetch.py, going on after a failure; return the states
    in index order. Up to workers (default FETCH_WORKERS) layers are fetched at once,
    each in its own process (workers=1 fetches one at a time in this process).

    A failed layer comes back unchanged with problem set; manual steps start MANUAL.
    With max_bytes (the sample fetch), a layer whose manifest lists a download over it
    is not fetched and comes back with a SKIPPED problem naming size and command.
    On Ctrl-C no queued layer starts and the running ones stop without swapping in
    (one already swapping finishes); a second Ctrl-C while waiting kills them, each
    once any swap and manifest write it has begun is done.
    """
    root = layers or layers_dir()
    listed = [
        state
        for state in scan(root)
        if state.status != "proposed" and (root / state.id / "fetch.py").is_file()
    ]
    skipped = {s.id: _skipped(s) for s in listed if _over(s, max_bytes)}
    todo = [s for s in listed if s.id not in skipped]
    count = max(1, min(workers or FETCH_WORKERS, len(todo)))
    if count == 1:
        done = {s.id: _fetch_or_problem(s, counties, root) for s in todo}
        return [skipped.get(s.id) or done[s.id] for s in listed]
    running = _Running()
    pool = ThreadPoolExecutor(max_workers=count)
    jobs: list[Future[LayerState]] = []
    try:
        for state in todo:
            jobs.append(pool.submit(_fetch_apart, state, counties, root, running))
        _wait_all(jobs)
        done = {s.id: job.result() for s, job in zip(todo, jobs, strict=True)}
        return [skipped.get(s.id) or done[s.id] for s in listed]
    except BaseException:
        running.stop()
        pool.shutdown(wait=False, cancel_futures=True)
        try:
            _wait_all(jobs)  # each running fetch ends when its process does
        except BaseException:
            running.kill()  # a second Ctrl-C while waiting
            raise
        raise
    finally:
        pool.shutdown(wait=True)


def _wait_all(jobs: list[Future[LayerState]]) -> None:
    """Wait for every job in WAIT_STEP steps, so a signal is seen between them.

    A job cancelled while queued counts as done: no thread will ever take it up."""
    pending = set(jobs)
    while pending:
        left = wait(pending, timeout=WAIT_STEP).not_done
        pending = {job for job in left if not job.cancelled()}
