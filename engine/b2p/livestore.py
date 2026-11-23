"""This module is the live store (ARCH-15, D-4.4, D-2.5): a run's release Parquet
tables (the per-county atom tables and the place table) opened as uncompressed Arrow
IPC files memory-mapped per run_hash, so a live worker reads them in milliseconds
without copying, and an LRU that closes the least recently used run when the mapped
bytes pass the budget.

Session V23 made it (WP2). Each release file is checked against its sha in the run
manifest before use; its IPC twin under <run>/live/ is rebuilt from it whenever the
twin is missing, cut short, or recorded for another run or another release sha, so a
partial or foreign file is never read. Release and live tables decode hash-equal
(atomstore.decoded_sha). The budget is B2P_LIVE_BUDGET_MB (default 1,024 MB of
mapped bytes, prep answer 6, `estimate`: four runs at the 256 MB cap).
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import atomstore, io, places, rqmc
from b2p.histograms import TODAY

Array = Any

LIVE_DIR = "live"
LIVE_META = "live.json"
DEFAULT_BUDGET_MB = 1024  # prep answer 6 (lead decision 2026-11-15), `estimate`
_PERCENTILES = (10.0, 50.0, 90.0)  # the run's 80% interval and median (aggregate)


def budget_bytes() -> int:
    """Return the live budget in bytes: B2P_LIVE_BUDGET_MB (whole MB, MB = 10^6
    bytes as the cap) or DEFAULT_BUDGET_MB."""
    raw = os.environ.get("B2P_LIVE_BUDGET_MB", str(DEFAULT_BUDGET_MB))
    try:
        mb = int(raw)
    except ValueError:  # "1.5", "abc", "": the same named refusal as "0"
        mb = 0
    if mb < 1:
        raise ValueError(f"B2P_LIVE_BUDGET_MB must be a whole number >= 1: {raw}")
    return mb * 1_000_000


def _store_names(manifest: dict[str, Any]) -> list[str]:
    outs = manifest.get("outputs", {})
    names = [
        n for n in outs
        if n.startswith(f"{atomstore.ATOM_DIR}/") and n.endswith(".parquet")
    ]  # fmt: skip
    if places.PLACE_FILE in outs:
        names.append(places.PLACE_FILE)
    return sorted(names)


def live_path(run: Path, name: str) -> Path:
    """Return where the IPC twin of release file name (or LIVE_META) lives."""
    if name == LIVE_META:
        return run / LIVE_DIR / LIVE_META
    return (
        run / LIVE_DIR / (name.replace("/", "__").removesuffix(".parquet") + ".arrow")
    )


def release_table(run: Path, name: str) -> pa.Table:
    """Return release file name of the run, read whole (the release store)."""
    return pq.read_table(run / name)


def _checked_release(run: Path, name: str, want: str) -> bytes:
    body = (run / name).read_bytes()
    have = hashlib.sha256(body).hexdigest()
    if have != want:
        raise ValueError(
            f"refused: {name} sha {have} differs from the run manifest's {want}"
        )
    return body


@dataclass(eq=False)
class Mapped:
    """One run's live tables: name -> zero-copy table, the maps behind them and the
    mapped bytes; closed once the LRU evicts it."""

    run: Path
    run_hash: str
    tables: dict[str, pa.Table]
    maps: list[Any] = field(default_factory=list)
    mapped_bytes: int = 0
    closed: bool = False

    def close(self) -> None:
        for m in self.maps:
            m.close()
        self.tables = {}
        self.closed = True


class LiveStore:
    """The live worker's maps of runs by run_hash, least recently used first."""

    def __init__(self, budget_bytes: int | None = None) -> None:
        self.budget = budget_bytes_default() if budget_bytes is None else budget_bytes
        self._runs: OrderedDict[str, Mapped] = OrderedDict()
        self._lock = threading.Lock()

    def runs(self) -> list[str]:
        """Return the open runs' folders, least recently used first."""
        return [str(m.run) for m in self._runs.values()]

    def mapped_bytes(self) -> int:
        return sum(m.mapped_bytes for m in self._runs.values())

    def open(self, run: Path) -> Mapped:
        """Return the run's live tables, mapping them on first use (and rebuilding
        any IPC twin that does not match its checked release file), then evict the
        least recently used other runs while the mapped bytes pass the budget."""
        run = Path(run)
        manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
        run_hash = str(manifest["run_hash"])
        key = f"{run_hash}:{run.resolve()}"
        with self._lock:
            got = self._runs.get(key)
            if got is not None and not got.closed:
                self._runs.move_to_end(key)
                return got
            got = _map_run(run, run_hash, manifest)
            self._runs[key] = got
            while len(self._runs) > 1 and self.mapped_bytes() > self.budget:
                _, old = self._runs.popitem(last=False)
                old.close()
            return got


def budget_bytes_default() -> int:
    return budget_bytes()


def _map_run(run: Path, run_hash: str, manifest: dict[str, Any]) -> Mapped:
    """Return the run's live tables; a run refused part way closes the maps it
    already opened (none is leaked) and raises."""
    mapped = Mapped(run=run, run_hash=run_hash, tables={})
    try:
        return _fill(run, run_hash, manifest, mapped)
    except BaseException:
        mapped.close()
        raise


def _fill(run: Path, run_hash: str, manifest: dict[str, Any], mapped: Mapped) -> Mapped:
    outs = manifest["outputs"]
    names = _store_names(manifest)
    meta_path = live_path(run, LIVE_META)
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    ok_meta = meta.get("run_hash") == run_hash
    files = meta.get("files", {}) if ok_meta else {}
    record: dict[str, Any] = {"run_hash": run_hash, "files": {}}
    (run / LIVE_DIR).mkdir(exist_ok=True)
    for name in names:
        want = str(outs[name])
        path = live_path(run, name)
        entry = files.get(name, {})
        table = None
        if entry.get("release_sha") == want and path.is_file():
            same = entry.get("ipc_stat") == _stat(path)
            table = _map_checked(path, str(entry.get("ipc_sha", "")), mapped, same)
        if table is None:  # missing, cut short or foreign: rebuild from the release
            body = _checked_release(run, name, want)
            ipc = atomstore.ipc_file(pq.read_table(pa.BufferReader(body)))
            io.atomic_write(path, ipc)
            entry = {
                "release_sha": want,
                "release_stat": _stat(run / name),
                "ipc_sha": hashlib.sha256(ipc).hexdigest(),
                "ipc_stat": _stat(path),
            }
            table = _map_checked(path, entry["ipc_sha"], mapped, True)
            if table is None:
                raise ValueError(f"refused: the live twin of {name} cannot be read")
        elif entry.get("release_stat") != _stat(run / name):
            _checked_release(run, name, want)  # the release file changed: re-hash
            entry = {**entry, "release_stat": _stat(run / name)}
        record["files"][name] = entry
        mapped.tables[name] = table
    if record != meta:
        io.atomic_write(meta_path, json.dumps(record, sort_keys=True, indent=1))
    return mapped


def _stat(path: Path) -> list[int]:
    """Return (size, mtime_ns, inode) of path: a file whose stat is unchanged since
    its sha was recorded is not hashed again (performance: a 17.5 MB twin costs
    about 10 ms to hash); any write, cut or swap changes it (V23 WP2)."""
    st = path.stat()
    return [st.st_size, st.st_mtime_ns, st.st_ino]


def _map_checked(
    path: Path, ipc_sha: str, mapped: Mapped, trusted: bool = False
) -> pa.Table | None:
    """Return the zero-copy table of the IPC file at path when its bytes have the
    recorded sha (hashed through the map, no copy; trusted skips the hash when its
    stat is the recorded one), else None."""
    try:
        source = pa.memory_map(str(path), "r")
    except OSError:
        return None
    try:
        buf = source.read_buffer()
        if not trusted and hashlib.sha256(memoryview(buf)).hexdigest() != ipc_sha:
            source.close()
            return None
        table = pa.ipc.open_file(buf).read_all()
    except (OSError, pa.ArrowInvalid):
        source.close()
        return None
    except BaseException:  # any other error: never leak the map just opened
        source.close()
        raise
    mapped.maps.append(source)
    mapped.mapped_bytes += buf.size
    return table


def county_band(table: pa.Table, county_fips: str, scenario: str) -> dict[str, float]:
    """Return the county's bill minus today band (p10, median, p90) from a place
    table (live or release): per draw the places plus the new-plat line of each
    side, the scenario's own today when it has one, then the run's percentiles and
    its rounding-noise snap (b2p.aggregate, rqmc.sign_tol)."""

    def side(sc: str, sd: str) -> Array | None:
        mask = np.asarray(
            (np.array(table.column("county_fips").to_pylist()) == county_fips)
            & (np.array(table.column("scenario").to_pylist()) == sc)
            & (np.array(table.column("side").to_pylist()) == sd)
        )
        if not mask.any():
            return None
        t = table.filter(pa.array(mask))
        n = t.schema.field("units").type.list_size
        units = t.column("units").combine_chunks().flatten().to_numpy()
        per = np.asarray(units, np.float64).reshape(t.num_rows, n)
        total = np.add.reduce(per, axis=0)
        return np.asarray(total + float(t.column("new_plat")[0].as_py()))

    bill = side(scenario, "bill")
    today = side(scenario, "today")
    if today is None:
        today = side(TODAY, "today")
    if bill is None or today is None:
        raise ValueError(f"no place rows of {county_fips} {scenario}")
    q = np.percentile(bill - today, _PERCENTILES)
    q = np.maximum.accumulate(q) + 0.0
    tol = rqmc.sign_tol(float(np.abs(today).max()) if today.size else 0.0)
    q = np.where(np.abs(q) <= tol, 0.0, q)
    return {"p10": float(q[0]), "median": float(q[1]), "p90": float(q[2])}


__all__ = [
    "DEFAULT_BUDGET_MB",
    "LIVE_DIR",
    "LIVE_META",
    "LiveStore",
    "Mapped",
    "budget_bytes",
    "county_band",
    "live_path",
    "release_table",
]
