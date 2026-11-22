"""This module gives each run its ARCH-5 numeric fingerprint and near_ties list, and
compares two runs of the same inputs under the committed cross-machine rule
(bench/cross_machine_rule.yaml). Session V04 made it; session V09 made a `today` block
count as the today side and compares a tied row's identity keys exactly.

The fingerprint holds, per output file and column, the row and null counts, the
non-finite counts, the finite minimum and maximum and a CRC-32 of the canonical value
bytes: byte-identical on one machine, small enough for run.json. No summary can prove a
per-value tolerance, so compare_runs reads the output files of both run folders and
checks every value at 1e-12 relative. near_ties lists each atom whose discrete step
(feasible flag, option choice, settle, per-draw verdict) lies within the window of its
switch point; a difference on a listed atom is reported, never silently passed.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
import zlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[Any]

RULE_FILE = Path(__file__).resolve().parents[2] / "bench" / "cross_machine_rule.yaml"
# The near-tie window, relative to the switch point: `estimate` (ARCH-5 design choice,
# no published source). It equals near_ties_window_rel in RULE_FILE (a test checks);
# runs use this constant so an installed engine without bench/ still writes ties.
NEAR_TIES_WINDOW_REL = 1e-9
# Session V09 (V04 comparator LOWs): the JSON key of the shared today side (L1) and the
# keys that name a result row, compared exactly even in a tied row (L2).
TODAY_KEY = "today"
IDENTITY_KEYS = frozenset({"scenario", "county_fips", "proxy_zoning"})
FINGERPRINT_VERSION = 1
_SOLVERS = frozenset({"newton", "settle", "fit"})
_OVERRIDE_KEYS = frozenset(
    {
        "output",
        "solver",
        "measured_spread_rel",
        "tolerance_rel",
        "machines",
        "measured",
        "reason",
    }
)
# Lines printed per column before the rest are only counted.
_SHOWN = 5


# -- the committed rule --------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    """The cross-machine rule: default tolerance, near-tie window, widened outputs."""

    default_rel_tol: float
    near_ties_window_rel: float
    overrides: Mapping[str, float] = field(default_factory=dict)

    def tol(self, output: str, column: str | None = None) -> float:
        """Return the relative tolerance of one output column (or the whole output)."""
        if column is not None and f"{output}:{column}" in self.overrides:
            return self.overrides[f"{output}:{column}"]
        return self.overrides.get(output, self.default_rel_tol)


def _positive(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{what} must be a number: {value!r}")
    if not (math.isfinite(value) and value > 0):
        raise ValueError(f"{what} must be a finite number above 0: {value!r}")
    return float(value)


def load_rule(path: Path | None = None) -> Rule:
    """Return the rule in path (default RULE_FILE); raise ValueError on any entry that
    breaks the rule's own terms (an override needs every field, a fit, Newton or
    settle solver, and a tolerance of exactly the measured spread x 10)."""
    from b2p.rules import read_yaml

    source = RULE_FILE if path is None else path
    raw = read_yaml(source)
    if not isinstance(raw, dict):
        raise ValueError(f"{source}: the rule is not a mapping")
    tol = _positive(raw.get("default_rel_tol"), "default_rel_tol")
    window = _positive(raw.get("near_ties_window_rel"), "near_ties_window_rel")
    entries = raw.get("overrides")
    if not isinstance(entries, list):
        raise ValueError(f"{source}: overrides must be a list (empty: none widened)")
    overrides: dict[str, float] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _OVERRIDE_KEYS:
            raise ValueError(
                f"{source}: an override needs exactly {sorted(_OVERRIDE_KEYS)}: "
                f"{entry!r}"
            )
        if entry["solver"] not in _SOLVERS:
            raise ValueError(
                f"{source}: override solver must be one of {sorted(_SOLVERS)}"
            )
        spread = _positive(entry["measured_spread_rel"], "measured_spread_rel")
        wide = _positive(entry["tolerance_rel"], "tolerance_rel")
        if not math.isclose(wide, spread * 10, rel_tol=1e-9):
            raise ValueError(
                f"{source}: override {entry['output']} tolerance must be the measured "
                f"spread x 10 ({spread * 10!r}), not {wide!r}"
            )
        if not str(entry["reason"]).strip():
            raise ValueError(f"{source}: override {entry['output']} needs a reason")
        overrides[str(entry["output"])] = wide
    return Rule(tol, window, overrides)


# -- fingerprint records -------------------------------------------------------


def _crc(data: Any, crc: int) -> int:
    return zlib.crc32(memoryview(data).cast("B"), crc)


def _plain(arr: Any, kind: Any) -> Any:
    """Return arr with null slots filled, so bytes under them never count."""
    import pyarrow as pa  # type: ignore[import-untyped]
    import pyarrow.compute as pc  # type: ignore[import-untyped]

    if not arr.null_count:
        return arr
    if pa.types.is_boolean(kind):
        return pc.fill_null(arr, False)
    if pa.types.is_string(kind) or pa.types.is_large_string(kind):
        return pc.fill_null(arr, "")
    return pc.fill_null(arr, pa.scalar(0, kind))


def _values_crc(arr: Any, crc: int, rec: dict[str, Any]) -> int:
    """Fold the canonical bytes of arr's values into crc; add value stats to rec."""
    import pyarrow as pa
    import pyarrow.compute as pc

    kind = arr.type
    valid = None
    if arr.null_count:
        valid = np.asarray(pc.is_valid(arr).to_numpy(zero_copy_only=False), dtype=bool)
        crc = _crc(np.packbits(valid), crc)
    if pa.types.is_dictionary(kind):
        crc = _values_crc(arr.indices, crc, {})
        inner: dict[str, Any] = {}
        crc = _values_crc(arr.dictionary, crc, inner)
        rec["dictionary"] = len(arr.dictionary)
        return crc
    filled = _plain(arr, kind)
    if pa.types.is_boolean(kind):
        rec["true"] = int(pc.sum(filled).as_py() or 0)
        return _crc(_bool_bytes(filled), crc)
    if pa.types.is_integer(kind) or pa.types.is_floating(kind):
        v = np.ascontiguousarray(filled.to_numpy(zero_copy_only=False))
        crc = _crc(v, crc)
        if pa.types.is_floating(kind):
            _float_stats(v, valid, rec)
        else:
            w = v if valid is None else v[valid]
            rec["min"] = int(w.min()) if w.size else None
            rec["max"] = int(w.max()) if w.size else None
        return crc
    if pa.types.is_string(kind) or pa.types.is_large_string(kind):
        large = pa.types.is_large_string(kind)
        offsets = np.frombuffer(
            filled.buffers()[1],
            dtype=np.int64 if large else np.int32,
            count=len(filled) + 1,
            offset=filled.offset * (8 if large else 4),
        )
        crc = _crc(np.diff(offsets).astype("<i8"), crc)
        data = filled.buffers()[2]
        if data is not None and offsets[-1] > offsets[0]:
            crc = _crc(data[int(offsets[0]) : int(offsets[-1])], crc)
        return crc
    return zlib.crc32(repr(arr.to_pylist()).encode(), crc)  # no such column today


def _bool_bytes(arr: Any) -> Any:
    """Return a boolean array's values as LSB-first packed bits, bits past the end
    zero: the Arrow bitmap itself when it starts on a byte, else packed anew."""
    n = len(arr)
    if arr.offset % 8 == 0:
        start = arr.offset // 8
        raw = np.frombuffer(arr.buffers()[1], dtype=np.uint8)[
            start : start + (n + 7) // 8
        ]
        if n % 8 == 0:
            return raw
        out = raw.copy()
        out[-1] &= (1 << (n % 8)) - 1
        return out
    bits = np.asarray(arr.to_numpy(zero_copy_only=False), dtype=bool)
    return np.packbits(bits, bitorder="little")


def _float_stats(v: Array, valid: Array | None, rec: dict[str, Any]) -> None:
    rec["nan"] = rec["posinf"] = rec["neginf"] = 0
    if v.size and valid is None:
        lo, hi = v.min(), v.max()  # NaN propagates; finite ends mean all finite
        if math.isfinite(lo) and math.isfinite(hi):
            rec["min"], rec["max"] = float(lo), float(hi)
            return
    finite = np.isfinite(v)
    if not finite.all():
        rec["nan"] = int(np.count_nonzero(np.isnan(v)))
        rec["posinf"] = int(np.count_nonzero(v == np.inf))
        rec["neginf"] = int(np.count_nonzero(v == -np.inf))
    keep = finite if valid is None else finite & valid
    w = v[keep]
    rec["min"] = float(w.min()) if w.size else None
    rec["max"] = float(w.max()) if w.size else None


def column_record(name: str, column: Any) -> dict[str, Any]:
    """Return one column's record: type, rows, nulls, value stats and CRC-32."""
    import pyarrow as pa

    arr = column
    if isinstance(column, pa.ChunkedArray):
        arr = column.combine_chunks() if column.num_chunks != 1 else column.chunk(0)
    rec: dict[str, Any] = {
        "name": name,
        "type": str(arr.type),
        "rows": len(arr),
        "nulls": arr.null_count,
    }
    crc = zlib.crc32(f"{arr.type}|{len(arr)}".encode())
    rec["crc"] = f"{_values_crc(arr, crc, rec):08x}"
    return rec


def table_print(table: Any) -> dict[str, Any]:
    """Return the fingerprint record of an Arrow table, column by column in order."""
    return {
        "kind": "table",
        "rows": int(table.num_rows),
        "columns": [
            column_record(n, c)
            for n, c in zip(table.column_names, table.columns, strict=True)
        ],
    }


def _numbers(value: Any, out: list[float]) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, int | float):
        out.append(float(value))
    elif isinstance(value, Mapping):
        for key in sorted(value):
            _numbers(value[key], out)
    elif isinstance(value, list | tuple):
        for item in value:
            _numbers(item, out)


def json_print(value: Any) -> dict[str, Any]:
    """Return the fingerprint record of a parsed JSON value."""
    numbers: list[float] = []
    _numbers(value, numbers)
    v = np.asarray(numbers, dtype=np.float64)
    finite = v[np.isfinite(v)]
    body = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=True)
    return {
        "kind": "json",
        "numbers": len(numbers),
        "nonfinite": int(v.size - finite.size),
        "min": float(finite.min()) if finite.size else None,
        "max": float(finite.max()) if finite.size else None,
        "crc": f"{zlib.crc32(body.encode()):08x}",
    }


def digest(outputs: Mapping[str, Any]) -> str:
    """Return the sha256 of a fingerprint's outputs in canonical JSON."""
    body = json.dumps(outputs, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(body.encode()).hexdigest()


def fingerprint(outputs: Mapping[str, Any]) -> dict[str, Any]:
    """Return the run.json fingerprint of these output records (sorted by name)."""
    ordered = {k: outputs[k] for k in sorted(outputs)}
    return {
        "version": FINGERPRINT_VERSION,
        "outputs": ordered,
        "sha256": digest(ordered),
    }


# -- near ties -----------------------------------------------------------------


def _absmax(x: Array) -> float:
    """Return the largest |x| ignoring NaN (0 for none), by two reductions."""
    if not x.size:
        return 0.0
    hi, lo = np.fmax.reduce(x, axis=None), np.fmin.reduce(x, axis=None)
    out = max(abs(float(hi)), abs(float(lo)))
    return out if math.isfinite(out) else math.inf


def feasible_margins(
    residual: Array,
    threshold: Array,
    value: Array,
    window: float | None = None,
    mask: Array | None = None,
) -> Array:
    """Return per row how far residual >= threshold is from flipping, relative to the
    size of the terms (|value| + |residual| + |threshold|); inf where not computed.

    With window, only rows that can lie within it get their margin (a cheap screen
    against the largest terms first); every other row is inf. With mask (e.g. the
    computed flags), rows outside it are inf and cost the screen nothing: rows not
    computed hold residual = threshold = 0, most of a county (review round 1).
    """
    r = np.asarray(residual, dtype=np.float64)
    t = np.asarray(threshold, dtype=np.float64)
    v = np.asarray(value, dtype=np.float64)
    out = np.full(r.shape, np.inf)
    gap = np.abs(r - t)
    if window is None:
        keep = np.isfinite(gap)
    else:
        bound = window * (_absmax(v) + _absmax(r) + _absmax(t))
        keep = gap <= bound
    if mask is not None:
        keep &= np.asarray(mask, dtype=bool)
    rows = np.flatnonzero(keep)
    scale = np.abs(v[rows]) + np.abs(r[rows]) + np.abs(t[rows])
    g = gap[rows]
    m = np.full(rows.size, np.inf)
    ok = np.isfinite(scale)
    np.divide(g, scale, out=m, where=ok & (scale > 0))
    m[ok & (scale == 0)] = 0.0
    out[rows] = m
    return out


def option_margins(
    allowed: Array,
    units: Array,
    computed: Array,
    surplus: Array,
    terms: Sequence[Array],
    best: Array,
    max_surplus: bool,
    window: float | None = None,
) -> Array:
    """Return per parcel the relative surplus gap between its chosen option and the
    nearest rival the choice decided by surplus (histograms._choice): inf when no
    rival's place turns on a float comparison. Inputs have shape (options, parcels);
    an option's scale is the sum of |term| over terms (value, residual, threshold).
    With window, only parcels that can lie within it get their margin (screened
    against the largest scale first); every other parcel is inf."""
    k, n = units.shape
    out = np.full(n, np.inf)
    has = best >= 0
    if not has.any():
        return out
    w = np.where(has, best, 0)
    flat = w * n + np.arange(n)  # each parcel's chosen (option, parcel) cell
    s_w = np.where(has, np.take(surplus, flat), np.inf)  # no chosen option: no gap
    limit = None if window is None else window * sum(_absmax(t) for t in terms)
    # Every (option, parcel) gap in one pass; only the pairs under the window (or,
    # without one, every finite gap) are tested further (review round 1 speed-up:
    # the old loop over options made five full passes per option).
    with np.errstate(invalid="ignore"):  # inf - inf: NaN, never a tie
        gap = np.abs(s_w - surplus)
    # An option is never its own rival. A parcel with no choice has s_w = inf, so
    # its gaps are inf or NaN already and the cell set here changes nothing.
    np.put(gap, flat, np.inf)
    pairs = np.flatnonzero(gap <= limit if limit is not None else np.isfinite(gap))
    if not pairs.size:
        return out
    o, rows = np.divmod(pairs, n)
    wr = w[rows]
    # The rival test on the screened pairs only (few under a window).
    keep = (
        has[rows]
        & allowed[o, rows]
        & (units[o, rows] > 0)
        & (computed[o, rows] == computed[wr, rows])
    )
    if not max_surplus:
        keep &= units[o, rows] == units[wr, rows]
    o, rows, wr = o[keep], rows[keep], wr[keep]
    if not rows.size:
        return out
    size = np.maximum(
        sum(np.abs(t[wr, rows]) for t in terms),
        sum(np.abs(t[o, rows]) for t in terms),
    )
    g = gap[o, rows]
    rel = np.full(rows.size, np.inf)
    ok = np.isfinite(size)
    np.divide(g, size, out=rel, where=ok & (size > 0))
    rel[ok & (size == 0)] = 0.0
    np.minimum.at(out, rows, rel)
    return out


class Ties:
    """A thread-safe collector of near ties; records() keeps the smallest margin per
    (step, atom), drops margins outside the window and sorts by step and atom."""

    def __init__(self, window: float = NEAR_TIES_WINDOW_REL) -> None:
        self.window = window
        self._lock = threading.Lock()
        self._found: dict[tuple[str, str], dict[str, Any]] = {}

    def add(
        self,
        step: str,
        atoms: Sequence[str],
        margins: Iterable[float],
        scenarios: Sequence[str],
        counties: Sequence[str],
    ) -> None:
        """Add atoms of one step with their margins, scenarios and county FIPS."""
        with self._lock:
            for atom, m, sc, co in zip(
                atoms, margins, scenarios, counties, strict=True
            ):
                margin = float(m)
                if not margin <= self.window:
                    continue
                key = (step, atom)
                have = self._found.get(key)
                if have is None or margin < have["margin"]:
                    self._found[key] = {
                        "atom": atom,
                        "step": step,
                        "margin": margin,
                        "scenario": sc,
                        "county": co,
                    }

    def absorb(self, records: Iterable[Mapping[str, Any]]) -> None:
        """Add records of another collector (V21 WP3: a chunk's near ties, built
        or read from its checkpoint), keeping the smaller margin per (step, atom)
        as add does; chunks are absorbed in run order, so an equal margin keeps the
        earlier chunk's record, as one collector would."""
        with self._lock:
            for r in records:
                key = (str(r["step"]), str(r["atom"]))
                have = self._found.get(key)
                if have is None or float(r["margin"]) < have["margin"]:
                    self._found[key] = dict(r)

    def records(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._found[k] for k in sorted(self._found)]


def row_atom(scenario: str, side: str, co_no: int, parcel_id: str, option: str) -> str:
    """Return the atom id of one parcel and option of one side (feasible step)."""
    from b2p.store import COUNTY_FIPS

    return f"{scenario}/{side}/{COUNTY_FIPS[int(co_no)]}/{parcel_id}/{option}"


def add_feasible_ties(
    ties: Ties,
    scenario: str,
    side: str,
    co_no: Array,
    parcel_id: Any,
    option: str,
    margins: Array,
) -> None:
    """Add the parcels of one option and side whose feasible flag is a near tie."""
    from b2p.store import COUNTY_FIPS

    near = np.flatnonzero(margins <= ties.window)
    if not near.size:
        return
    ids = [str(parcel_id[int(i)].as_py()) for i in near]
    co = [int(co_no[int(i)]) for i in near]
    ties.add(
        "feasible",
        [row_atom(scenario, side, c, p, option) for c, p in zip(co, ids, strict=True)],
        margins[near],
        [scenario] * near.size,
        [COUNTY_FIPS[c] for c in co],
    )


# -- the comparator ------------------------------------------------------------


@dataclass(frozen=True)
class TieDiff:
    """One difference on a near-tie atom: reported, not failed."""

    output: str
    column: str
    where: str
    a: Any
    b: Any
    rel: float
    atoms: tuple[str, ...]


@dataclass
class Comparison:
    """compare_runs' verdict: ok when nothing outside near_ties differs."""

    a: Path
    b: Path
    failures: list[str] = field(default_factory=list)
    tie_diffs: list[TieDiff] = field(default_factory=list)
    values_compared: int = 0
    outputs_compared: int = 0
    ties_listed: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures

    def lines(self) -> list[str]:
        """Return the report: verdict, counts, tie differences and failures."""
        out = [
            f"{'pass' if self.ok else 'FAIL'}: {self.outputs_compared} outputs, "
            f"{self.values_compared:,} values compared; near_ties listed "
            f"{self.ties_listed}; differences on near_ties atoms {len(self.tie_diffs)}"
            + (
                f" (max relative size {max(d.rel for d in self.tie_diffs):.3g})"
                if self.tie_diffs
                else ""
            )
        ]
        for d in self.tie_diffs[:50]:
            out.append(
                f"  near_ties difference {d.output} {d.column} {d.where}: {d.a!r} vs "
                f"{d.b!r} (relative {d.rel:.3g}; atoms {', '.join(d.atoms[:3])})"
            )
        out.extend(f"  {line}" for line in self.failures)
        return out


@dataclass(frozen=True)
class _Tie:
    atom: str
    scenario: str | None
    county: str | None


@dataclass
class _Run:
    folder: Path
    kind: str
    run_hash: Any
    outputs: list[str]
    fingerprint: Any
    ties: list[_Tie]
    scenarios: frozenset[str] = frozenset()
    chunks: dict[str, _Run] = field(default_factory=dict)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from None


def _ties(raw: Any, folder: Path) -> list[_Tie]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"{folder}: near_ties is not a list")
    out = []
    for t in raw:
        if not isinstance(t, dict) or not isinstance(t.get("atom"), str):
            raise ValueError(f"{folder}: a near_ties entry has no atom id: {t!r}")
        out.append(_Tie(t["atom"], t.get("scenario"), t.get("county")))
    return out


def _scenario_ids(raw: Any) -> frozenset[str]:
    """Return the scenario ids a run lists (manifest: ids; run.json: {id: ...})."""
    if not isinstance(raw, list):
        return frozenset()
    out = set()
    for s in raw:
        sid = s.get("id") if isinstance(s, dict) else s
        if isinstance(sid, str) and sid:
            out.add(sid)
    return frozenset(out)


def _deterministic(folder: Path) -> _Run:
    run = _read(folder / "run.json")
    if not isinstance(run, dict) or not isinstance(run.get("outputs"), dict):
        raise ValueError(f"{folder}/run.json lists no outputs")
    outputs = sorted(
        name if group == "today" else f"{group}/{name}"
        for group, names in run["outputs"].items()
        for name in names
    )
    return _Run(
        folder,
        "deterministic",
        run.get("run_hash"),
        outputs,
        run.get("fingerprint"),
        _ties(run.get("near_ties"), folder),
        _scenario_ids(run.get("scenarios")),
    )


def _load(folder: Path) -> _Run:
    from b2p.runs import DETERMINISTIC

    if not folder.is_dir():
        raise ValueError(f"{folder} is not a run folder")
    if not (folder / "manifest.json").is_file():
        return _deterministic(folder)
    m = _read(folder / "manifest.json")
    if not isinstance(m, dict) or not isinstance(m.get("outputs"), dict):
        raise ValueError(f"{folder}/manifest.json lists no outputs")
    prefix = DETERMINISTIC + "/"
    chunks = {}
    root = folder / DETERMINISTIC
    if root.is_dir():
        chunks = {
            p.name: _deterministic(p) for p in sorted(root.iterdir()) if p.is_dir()
        }
    ties = _ties(m.get("near_ties"), folder)
    for c in chunks.values():
        ties.extend(c.ties)
    return _Run(
        folder,
        "simulation",
        m.get("run_hash"),
        sorted(k for k in m["outputs"] if not k.startswith(prefix)),
        m.get("fingerprint"),
        ties,
        _scenario_ids(m.get("scenarios")),
        chunks,
    )


class _Index:
    """The near-tie atoms of both runs, by id and by (scenario, county)."""

    def __init__(self, ties: Iterable[_Tie]) -> None:
        self.atoms: set[str] = set()
        self.by_place: list[_Tie] = []
        for t in ties:
            if t.atom not in self.atoms:
                self.atoms.add(t.atom)
                self.by_place.append(t)

    def place(self, scenario: str | None, county: str | None) -> tuple[str, ...]:
        """Return the atoms that can move a number of this scenario and county.

        Fail closed: a number with no scenario is attributable to no tie (review
        round 1). county None is a scenario total over every county, so a tie of
        that scenario in any county can move it; a tie of the shared today side
        can move every scenario. A tie listing no scenario covers nothing.

        Coverage rule (accepted design, V09 L3, pinned by test_numprint_ties): a tie
        covers every number of its own scenario and county, whichever number it is,
        because a near tie in the option, settle or verdict step can move any
        downstream number of that place; the comparator does not trace which ones.
        A number of the today side (scenario "today", a `today` block) is covered
        only by a today tie (V09 L1).
        """
        if not scenario:
            return ()
        hit = [
            t.atom
            for t in self.by_place
            if t.scenario is not None
            and t.scenario in (scenario, "today")
            and (county is None or t.county in (None, county))
        ]
        return tuple(hit[:3])


def _side(rel: str, column: str, scenario: str | None) -> tuple[str, str]:
    """Return (scenario, side) a column of an output belongs to."""
    if rel == "today.parquet" or column.endswith("_today") or scenario is None:
        return "today", "today"
    return scenario, "bill"


def _decoded(column: Any) -> Any:
    import pyarrow as pa

    arr = column.combine_chunks() if column.num_chunks != 1 else column.chunk(0)
    return arr.dictionary_decode() if pa.types.is_dictionary(arr.type) else arr


def _rel(a: float, b: float) -> float:
    if a == b:
        return 0.0
    if not (math.isfinite(a) and math.isfinite(b)):
        return math.inf
    return abs(a - b) / max(abs(a), abs(b))


class _Comparer:
    def __init__(self, result: Comparison, rule: Rule, index: _Index) -> None:
        self.result = result
        self.rule = rule
        self.index = index
        # The scenario ids of the run pair being compared: a top-level JSON key that
        # names one of them is that scenario (review round 1, not only tied ones).
        self.scenarios: frozenset[str] = frozenset()

    def fail(self, line: str) -> None:
        self.result.failures.append(line)

    def run(self, a: _Run, b: _Run, label: str) -> None:
        if a.outputs != b.outputs:
            only_a = sorted(set(a.outputs) - set(b.outputs))
            only_b = sorted(set(b.outputs) - set(a.outputs))
            self.fail(f"{label}outputs differ: only in A {only_a}, only in B {only_b}")
        if a.scenarios != b.scenarios:
            self.fail(
                f"{label}scenarios differ: {sorted(a.scenarios)} vs "
                f"{sorted(b.scenarios)}"
            )
        self.scenarios = a.scenarios | b.scenarios
        for name, fp in (("A", a.fingerprint), ("B", b.fingerprint)):
            if not isinstance(fp, dict) or not isinstance(fp.get("outputs"), dict):
                self.fail(f"{label}run {name} has no numeric fingerprint")
        for rel in sorted(set(a.outputs) & set(b.outputs)):
            scenario = (
                rel.split("/")[0] if "/" in rel and a.kind == "deterministic" else None
            )
            pa_, pb = a.folder / rel, b.folder / rel
            self.result.outputs_compared += 1
            if rel.endswith(".parquet"):
                self.table(f"{label}{rel}", rel, pa_, pb, scenario)
            else:
                self.json(f"{label}{rel}", rel, pa_, pb, scenario)

    def table(
        self, label: str, rel: str, pa_: Path, pb: Path, scenario: str | None
    ) -> None:
        import pyarrow.parquet as pq  # type: ignore[import-untyped]

        try:
            ta = pq.read_table(pa_, use_threads=False)
            tb = pq.read_table(pb, use_threads=False)
        except OSError as exc:
            self.fail(f"{label}: cannot read: {exc}")
            return
        if ta.column_names != tb.column_names:
            self.fail(
                f"{label}: columns differ: {ta.column_names} vs {tb.column_names}"
            )
            return
        if ta.num_rows != tb.num_rows:
            self.fail(f"{label}: rows differ: {ta.num_rows} vs {tb.num_rows}")
            return
        keys: dict[str, list[Any]] = {}

        def atoms(row: int, column: str) -> tuple[str, ...]:
            if not {"co_no", "parcel_id", "option"} <= set(ta.column_names):
                return ()
            if column in ("co_no", "parcel_id", "option"):
                return ()
            if not keys:
                for k in ("co_no", "parcel_id", "option"):
                    keys[k] = _decoded(ta.column(k)).to_pylist()
            sc, side = _side(rel, column, scenario)
            atom = row_atom(
                sc,
                side,
                keys["co_no"][row],
                str(keys["parcel_id"][row]),
                str(keys["option"][row]),
            )
            return (atom,) if atom in self.index.atoms else ()

        for name in ta.column_names:
            self.column(label, rel, name, ta.column(name), tb.column(name), atoms)

    def column(
        self,
        label: str,
        rel: str,
        name: str,
        ca_: Any,
        cb_: Any,
        atoms: Callable[[int, str], tuple[str, ...]],
    ) -> None:
        import pyarrow as pa
        import pyarrow.compute as pc

        ca, cb = _decoded(ca_), _decoded(cb_)
        if ca.type != cb.type:
            self.fail(f"{label} {name}: types differ: {ca.type} vs {cb.type}")
            return
        n = len(ca)
        self.result.values_compared += n
        va = np.asarray(pc.is_valid(ca).to_numpy(zero_copy_only=False), dtype=bool)
        vb = np.asarray(pc.is_valid(cb).to_numpy(zero_copy_only=False), dtype=bool)
        tol = self.rule.tol(rel, name)
        if pa.types.is_floating(ca.type):
            x = np.asarray(
                pc.fill_null(ca, 0.0).to_numpy(zero_copy_only=False), np.float64
            )
            y = np.asarray(
                pc.fill_null(cb, 0.0).to_numpy(zero_copy_only=False), np.float64
            )
            same = (x == y) | (np.isnan(x) & np.isnan(y))
            bad = (va != vb) | (va & vb & ~same)
            rows = np.flatnonzero(bad)
            fin = np.isfinite(x[rows]) & np.isfinite(y[rows]) & va[rows] & vb[rows]
            size = np.full(rows.size, np.inf)
            big = np.maximum(np.abs(x[rows]), np.abs(y[rows]))
            np.divide(np.abs(x[rows] - y[rows]), big, out=size, where=fin & (big > 0))
            keep = size > tol
            rows, size = rows[keep], size[keep]
            got_a = [None if not va[i] else float(x[i]) for i in rows]
            got_b = [None if not vb[i] else float(y[i]) for i in rows]
        else:
            eq = pc.fill_null(pc.equal(ca, cb), False)
            same = np.asarray(eq.to_numpy(zero_copy_only=False), dtype=bool)
            bad = (va != vb) | (va & vb & ~same)
            rows = np.flatnonzero(bad)
            size = np.ones(rows.size)
            la, lb = (
                ca.take(pa.array(rows)).to_pylist(),
                cb.take(pa.array(rows)).to_pylist(),
            )
            got_a, got_b = la, lb
        shown = 0
        failed = 0
        for i, row in enumerate(rows):
            hit = atoms(int(row), name)
            if hit:
                self.result.tie_diffs.append(
                    TieDiff(
                        label,
                        name,
                        f"row {int(row)}",
                        got_a[i],
                        got_b[i],
                        float(size[i]),
                        hit,
                    )
                )
                continue
            failed += 1
            if shown < _SHOWN:
                shown += 1
                self.fail(
                    f"{label} {name} row {int(row)}: {got_a[i]!r} vs {got_b[i]!r} "
                    f"(relative {float(size[i]):.3g} > {tol:g}; atom not in near_ties)"
                )
        if failed > shown:
            self.fail(f"{label} {name}: {failed - shown} more rows differ")

    def identity(self, label: str, a: Any, b: Any, path: str) -> None:
        """Compare an identity key exactly (V09 L2): a row that names another
        scenario, county or zoning source is another row, never a near tie."""
        self.result.values_compared += 1
        if a != b or type(a) is not type(b):
            self.fail(
                f"{label} {path}: {a!r} vs {b!r} (identity key, compared exactly)"
            )

    def json(
        self, label: str, rel: str, pa_: Path, pb: Path, scenario: str | None
    ) -> None:
        try:
            a, b = _read(pa_), _read(pb)
        except ValueError as exc:
            self.fail(f"{label}: {exc}")
            return
        self.walk(label, rel, a, b, "$", scenario, None, top=True)

    def walk(
        self,
        label: str,
        rel: str,
        a: Any,
        b: Any,
        path: str,
        scenario: str | None,
        county: str | None,
        top: bool = False,
    ) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            if sorted(a) != sorted(b):
                self.fail(f"{label} {path}: keys differ: {sorted(a)} vs {sorted(b)}")
                return
            sc = a.get("scenario") if isinstance(a.get("scenario"), str) else scenario
            co = (
                a.get("county_fips")
                if isinstance(a.get("county_fips"), str)
                else county
            )
            for key in sorted(a):
                inner = key if top and key in self.scenarios else sc
                if key == TODAY_KEY and inner != TODAY_KEY:
                    # V09 L1: a `today` block (state.json, counties.json rows, chunk
                    # funnel.json) is the shared today side, not this scenario's
                    # bill side, so only a today tie covers it.
                    inner = TODAY_KEY
                if key in IDENTITY_KEYS:
                    self.identity(label, a[key], b[key], f"{path}.{key}")
                    continue
                self.walk(label, rel, a[key], b[key], f"{path}.{key}", inner, co)
            return
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                self.fail(f"{label} {path}: lengths differ: {len(a)} vs {len(b)}")
                return
            for i, (x, y) in enumerate(zip(a, b, strict=True)):
                self.walk(label, rel, x, y, f"{path}[{i}]", scenario, county)
            return
        if isinstance(a, dict | list) or isinstance(b, dict | list):
            self.fail(f"{label} {path}: shapes differ: {a!r} vs {b!r}")
            return
        number = (
            isinstance(a, int | float)
            and isinstance(b, int | float)
            and not isinstance(a, bool)
            and not isinstance(b, bool)
        )
        self.result.values_compared += 1
        tol = self.rule.tol(rel, path)
        if number:
            size = _rel(float(a), float(b))
            if math.isnan(float(a)) and math.isnan(float(b)):
                return
            if size <= tol:
                return
        elif a == b and type(a) is type(b):
            return
        else:
            size = 1.0
        hit = self.index.place(scenario, county)
        if hit:
            self.result.tie_diffs.append(TieDiff(label, path, path, a, b, size, hit))
        else:
            self.fail(
                f"{label} {path}: {a!r} vs {b!r} (relative {size:.3g} > {tol:g}; no "
                "near_ties atom of this scenario and county)"
            )


def compare_runs(a: Path, b: Path, rule: Rule | None = None) -> Comparison:
    """Compare two run folders of the same run under the committed rule.

    Every output value is compared: floats within the rule's relative tolerance (NaN
    equals NaN only, an infinity equals the same infinity only), everything else
    exactly, row counts, columns, types, JSON keys and lengths exactly. A difference
    on a near_ties atom of either run is reported in tie_diffs; any other difference
    is a failure. Raise ValueError when a folder is not a readable run folder.
    """
    rule = load_rule() if rule is None else rule
    ra, rb = _load(a), _load(b)
    index = _Index([*ra.ties, *rb.ties])
    result = Comparison(a, b, ties_listed=len(index.atoms))
    cmp = _Comparer(result, rule, index)
    if ra.kind != rb.kind:
        cmp.fail(f"run kinds differ: {ra.kind} vs {rb.kind}")
        return result
    if ra.run_hash != rb.run_hash:
        cmp.fail(f"run_hash differs: {ra.run_hash} vs {rb.run_hash}")
        return result
    cmp.run(ra, rb, "")
    if sorted(ra.chunks) != sorted(rb.chunks):
        cmp.fail(f"chunk runs differ: {sorted(ra.chunks)} vs {sorted(rb.chunks)}")
        return result
    from b2p.runs import DETERMINISTIC

    for name in sorted(ra.chunks):
        cmp.run(ra.chunks[name], rb.chunks[name], f"{DETERMINISTIC}/{name}/")
    return result
