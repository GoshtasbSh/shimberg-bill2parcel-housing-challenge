"""This module is the static grid export of the judged site (ARCH-19, FA6, FA7;
06-DESIGN D-2.3, D-4.12). Session V27 WP1a made it: parcels are binned into 1 km cells
in the state pack's grid CRS, a cell with fewer than k residential parcels is
suppressed, and the suppressed total is published only when it covers at least k
parcels and at least two cells (complementary suppression); a county with fewer than
two publishable cells publishes its county total only (TALLY-R2 A13). No parcel id or
geometry leaves here. The lead's checker round (2026-11-16) added: parcels with NaN or
inf coordinates go to a no_coordinates row, never a cell (B1); an audit hides more
cells while a count under k could be pinned from the published numbers (B2); one
suppression plan per data lock (R3); global EPSG:5070 cell ids with joint suppression
of a cell split by a county line (Q1).

k is a required input read from assumptions/publish.yaml; the team lead sets it with
counsel (11-ARCHITECTURE section 6 item 11) and, while unset, every export is refused.
Binning and sums are vectorised (numpy unique + bincount); the suppression loop runs
per county over its cells only, so an Alachua grid costs one pass over the parcels.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from b2p.rules import read_yaml
from b2p.runhash import methods_ref
from b2p.states import grid_crs as grid_crs  # re-exported for the publish step

CELL_M = 1000  # ARCH-19: 1 km cells
RUN_BYTES_MAX = 25 * 1024 * 1024  # ARCH-19 gate: <= 25 MB of static export per run
METHOD_DELTAS_MAX = 2  # AMENDMENT-A2 A2-M9: at most two method-delta Figures per run
CONFIG_PATH = Path(__file__).resolve().parents[2] / "assumptions" / "publish.yaml"

IntArray = npt.NDArray[np.int64]
FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]


class ExportRefused(ValueError):
    """The export cannot be written as asked (k unset, bad ref, too many deltas)."""


@dataclass(frozen=True)
class PublishConfig:
    """The publish settings: k, the minimum residential parcels per published cell."""

    k: int | None

    def required_k(self) -> int:
        """Return k, or refuse while it is unset (NOT FOUND until counsel answers)."""
        if self.k is None:
            raise ExportRefused(
                "refused: k (minimum residential parcels per published 1 km cell) is "
                "NOT FOUND; the team lead sets it with counsel in "
                "assumptions/publish.yaml"
            )
        return _checked_k(self.k)


def load_config(path: Path = CONFIG_PATH) -> PublishConfig:
    """Return the publish settings in path (a YAML mapping with the key k)."""
    data = read_yaml(path)
    extra = set(data) - {"k"}
    if extra:
        raise ExportRefused(f"refused: unknown keys in {path.name}: {sorted(extra)}")
    k = data.get("k")
    if k is not None and (isinstance(k, bool) or not isinstance(k, int)):
        raise ExportRefused(f"refused: k in {path.name} must be a whole number or null")
    return PublishConfig(k=k)


def _checked_k(k: int | None) -> int:
    # k = 1 would publish single-parcel cells, so the rule needs k >= 2.
    if k is None or isinstance(k, bool) or not isinstance(k, int) or k < 2:
        raise ExportRefused(f"refused: k must be a whole number >= 2, got {k!r}")
    return k


def finite_points(x: npt.ArrayLike, y: npt.ArrayLike) -> BoolArray:
    """Return which points have finite coordinates (NaN and inf have none)."""
    return np.isfinite(np.asarray(x, np.float64)) & np.isfinite(
        np.asarray(y, np.float64)
    )


def cell_index(x: npt.ArrayLike, y: npt.ArrayLike) -> tuple[IntArray, IntArray]:
    """Return the 1 km cell index (floor of metres / 1000) of each x, y in the grid
    CRS, whose origin is the CRS origin, so ids are global, never per county (Q1).
    Refuse a NaN or inf coordinate: cast to int it lands in a real cell (B1); use
    index_points, which counts such parcels in the no_coordinates row instead."""
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    if not bool(finite_points(xa, ya).all()):
        raise ExportRefused(
            "refused: a coordinate is NaN or infinite; index_points counts such "
            "parcels as no_coordinates, never in a cell"
        )
    ix = np.floor_divide(xa, CELL_M).astype(np.int64)
    iy = np.floor_divide(ya, CELL_M).astype(np.int64)
    return ix, iy


def cell_id(ix: int, iy: int) -> str:
    """Return the published id of cell (ix, iy)."""
    return f"{int(ix)}_{int(iy)}"


def project_points(
    lon: npt.ArrayLike, lat: npt.ArrayLike, crs: str
) -> tuple[FloatArray, FloatArray]:
    """Return lon/lat points (EPSG:4326) as x, y metres in the grid CRS crs; a point
    with no coordinates stays non-finite."""
    from pyproj import Transformer  # noqa: PLC0415 (slow import; only the export pays)

    tr = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    x, y = tr.transform(np.asarray(lon, np.float64), np.asarray(lat, np.float64))
    return np.asarray(x, np.float64), np.asarray(y, np.float64)


@dataclass(frozen=True)
class CountyCells:
    """The cells of one county: index, residential parcel count and summed values,
    plus the parcels with no coordinates (never in a cell; B1)."""

    county_fips: str
    ix: IntArray
    iy: IntArray
    residential: IntArray
    values: Mapping[str, FloatArray]
    nocoord_parcels: int = 0
    nocoord_residential: int = 0
    nocoord_values: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class CellIndex:
    """The cells of a set of parcels, built once per data lock: each cell's (ix, iy)
    in (ix, iy) order, which parcels have coordinates (ok) and each such parcel's cell
    position. Every lever level reuses it, so only the sums are redone per grid."""

    ix: IntArray
    iy: IntArray
    inverse: npt.NDArray[np.intp]
    ok: BoolArray


def index_cells(ix: npt.ArrayLike, iy: npt.ArrayLike) -> CellIndex:
    """Return the cell index of parcels at cells (ix, iy): one 1-D sort on a packed
    int64 key (a 2-D unique costs about 10x more on 300,000 rows)."""
    ix = np.asarray(ix, np.int64)
    iy = np.asarray(iy, np.int64)
    ok = np.ones(ix.size, dtype=np.bool_)
    if ix.size == 0:
        empty = np.zeros(0, np.int64)
        return CellIndex(empty, empty, np.zeros(0, np.intp), ok)
    x0, y0 = int(ix.min()), int(iy.min())
    span = int(iy.max()) - y0 + 1
    key = (ix - x0) * span + (iy - y0)
    uniq, inverse = np.unique(key, return_inverse=True)
    return CellIndex(
        ix=uniq // span + x0, iy=uniq % span + y0, inverse=inverse.reshape(-1), ok=ok
    )


def index_points(x: npt.ArrayLike, y: npt.ArrayLike) -> CellIndex:
    """Return the cell index of parcels at x, y metres in the grid CRS; a parcel with
    a NaN or inf coordinate is in no cell and is counted as no_coordinates (B1)."""
    xa = np.asarray(x, np.float64)
    ya = np.asarray(y, np.float64)
    ok = finite_points(xa, ya)
    found = index_cells(*cell_index(xa[ok], ya[ok]))
    return CellIndex(found.ix, found.iy, found.inverse, ok)


def aggregate_indexed(
    county_fips: str,
    index: CellIndex,
    residential: npt.ArrayLike,
    values: Mapping[str, npt.ArrayLike],
) -> CountyCells:
    """Return the cells of one county: residential parcels counted and each value
    summed per cell of index (np.bincount, one pass per column); parcels with no
    coordinates are summed into the no_coordinates row only."""
    m = len(index.ix)
    ok = index.ok
    whole = bool(ok.all())
    res_all = np.asarray(residential, np.float64)
    vals_all = {n: np.asarray(v, np.float64) for n, v in values.items()}
    res_in = res_all if whole else res_all[ok]
    res = np.bincount(index.inverse, weights=res_in, minlength=m)
    sums = {
        n: np.bincount(index.inverse, weights=v if whole else v[ok], minlength=m)
        for n, v in vals_all.items()
    }
    gone = ~ok
    return CountyCells(
        county_fips=county_fips,
        ix=index.ix,
        iy=index.iy,
        residential=np.rint(res).astype(np.int64),
        values=sums,
        nocoord_parcels=int(gone.sum()),
        nocoord_residential=int(np.rint(res_all[gone].sum())) if not whole else 0,
        nocoord_values=(
            {} if whole else {n: float(v[gone].sum()) for n, v in vals_all.items()}
        ),
    )


def aggregate(
    county_fips: str,
    ix: IntArray,
    iy: IntArray,
    residential: npt.ArrayLike,
    values: Mapping[str, npt.ArrayLike],
) -> CountyCells:
    """Return the cells of one county's parcels, cells in (ix, iy) order (index_cells
    then aggregate_indexed; build the index once when exporting many lever levels)."""
    return aggregate_indexed(county_fips, index_cells(ix, iy), residential, values)


@dataclass(frozen=True)
class Tally:
    """A published sum: cells counted, residential parcels and each value."""

    cells: int
    residential: int
    values: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"cells": self.cells, "residential": self.residential, **self.values}


@dataclass(frozen=True)
class PublishedCounty:
    """One county after the small-cell rule: the published cells, the suppressed
    total (hidden cells plus the no_coordinates parcels; None when both are empty or
    the county is total-only), the county total and the no_coordinates ledger row."""

    county_fips: str
    cells: dict[str, Tally]
    suppressed: Tally | None
    total: Tally
    county_only: bool
    no_coordinates: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "cells": {
                cid: {"residential": t.residential, **t.values}
                for cid, t in self.cells.items()
            },
            "suppressed": (
                None if self.suppressed is None else self.suppressed.as_dict()
            ),
            "total": self.total.as_dict(),
            "county_only": self.county_only,
            "no_coordinates": self.no_coordinates,
        }


def _bucket_unknown(nocoord_residential: int, k: int) -> bool:
    """The no_coordinates count is withheld (and so unknown) when it is 1 to k - 1."""
    return 0 < nocoord_residential < k


Intervals = tuple[tuple[int, int], ...]


def _merge(parts: Sequence[tuple[int, int]]) -> Intervals:
    """Return parts as sorted disjoint integer intervals, touching ones joined."""
    out: list[tuple[int, int]] = []
    for lo, hi in sorted(parts):
        if out and lo <= out[-1][1] + 1:
            if hi > out[-1][1]:
                out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return tuple(out)


def _plus(a: Intervals, b: Intervals) -> Intervals:
    """Return the sumset {x + y} of two interval unions."""
    if not a or not b:
        return ()
    return _merge([(a0 + b0, a1 + b1) for a0, a1 in a for b0, b1 in b])


def _times(a: Intervals, n: int) -> Intervals:
    """Return the sums of n parts each drawn from a (binary powering)."""
    out: Intervals = ((0, 0),)
    base = a
    while n:
        if n & 1:
            out = _plus(out, base)
        n >>= 1
        if n:
            base = _plus(base, base)
    return out


def _span(lo: int, hi: int, drop: int | None) -> Intervals:
    """Return the integers lo..hi without drop, as intervals."""
    if hi < lo:
        return ()
    if drop is None or not lo <= drop <= hi:
        return ((lo, hi),)
    return _merge([p for p in ((lo, drop - 1), (drop + 1, hi)) if p[0] <= p[1]])


def _holds(a: Intervals, s: int) -> bool:
    return any(lo <= s <= hi for lo, hi in a)


def pinned(
    hidden: Sequence[int], bucket: int, k: int, most: int, free: int = 0
) -> bool:
    """Tell whether an attacker who knows k, the published numbers and the rule's
    bounds could pin a residential count under k (B2). The attacker sees how many
    cells are hidden, their total (plus the no_coordinates count, withheld when 1 to
    k - 1) and the smallest shown cell (most): each hidden cell holds 0 to k - 1
    parcels (a primary) or k to most (a complement; complements are the smallest
    other cells), and at least one hidden part is a primary. The free cells (hidden
    because a neighbouring county hides the same split cell, Q1) may hold any count
    and lift the primary rule. A count v under k is pinned when every hidden table
    that fits holds a bounded cell of exactly v, or when only one withheld
    no_coordinates count fits.

    The bounded cells' counts form the interval 0..most (primaries and complements
    meet at k), so the sums of n cells are an n-fold sumset of at most two intervals;
    it is computed with interval arithmetic and binary powering in O(log n), not a
    bitset over every sum (lead checker round 2: 13.7 s on 3,000 cells at k = 50)."""
    n = len(hidden)
    unknown = _bucket_unknown(bucket, k)
    total = int(sum(hidden)) + (bucket if unknown else 0)
    buckets = range(1, k) if unknown else range(0, 1)
    top = min(most, total)
    bounded = n - free
    loose = unknown or free > 0
    # free parts each hold 0..total, so n_free of them hold 0..n_free * total
    lifted: Intervals = ((0, free * total),) if free else ((0, 0),)

    def fits(drop: int | None) -> set[int]:
        every = _span(0, top, drop)
        if loose:
            sums = _plus(lifted, _times(every, bounded))
        elif bounded:
            primary = _span(0, min(k - 1, top), drop)
            sums = _plus(primary, _times(every, bounded - 1))
        else:
            sums = ()
        return {b for b in buckets if total - b >= 0 and _holds(sums, total - b)}

    if unknown and len(fits(None)) <= 1:
        return True
    return any(bounded > 0 and not fits(v) for v in range(0, k))


def _complete(
    cells: CountyCells, hidden: BoolArray, joint: BoolArray, k: int
) -> tuple[BoolArray, bool]:
    """Return the hidden cells of one county and whether only its total is published:
    add the smallest other cell (lowest (ix, iy) on a tie) until the hidden parts
    cover >= k parcels and >= 2 parts and no count under k is pinned (B2); a county
    left with < 2 shown cells publishes its total only (TALLY-R2 A13). joint marks
    the cells hidden because a neighbouring county hides the same split cell."""
    res = cells.residential
    hidden = hidden | joint
    bucket = cells.nocoord_residential
    unknown = _bucket_unknown(bucket, k)
    order = np.lexsort((cells.iy, cells.ix, res))
    while True:
        shown = ~hidden
        if int(shown.sum()) < 2:
            return np.ones_like(hidden), True
        if not hidden.any() and not unknown:
            return hidden, False
        parts = int(hidden.sum()) + int(unknown)
        total = int(res[hidden].sum()) + (bucket if unknown else 0)
        counts = res[hidden & ~joint].tolist() + res[hidden & joint].tolist()
        if (
            parts >= 2
            and total >= k
            and not pinned(
                counts, bucket, k, int(res[shown].min()), int((hidden & joint).sum())
            )
        ):
            return hidden, False
        nxt = next(int(i) for i in order if not hidden[i])
        hidden[nxt] = True


@dataclass(frozen=True)
class CountyPlan:
    """One county's fixed suppression: its cells and counts and which are hidden."""

    county_fips: str
    ix: IntArray
    iy: IntArray
    residential: IntArray
    nocoord_residential: int
    hidden: BoolArray
    county_only: bool


@dataclass(frozen=True)
class SuppressionPlan:
    """The hidden cells of one data lock, computed once from the residential counts
    (which no lever changes) and applied to every lever level, so every grid of the
    lock hides the same cells (TALLY-R2 A05, R3)."""

    k: int
    counties: Mapping[str, CountyPlan]

    def apply(self, cells: CountyCells) -> PublishedCounty:
        """Return one county's published cells under this plan; refuse cells whose
        counts differ from the plan's (their hidden cells could differ)."""
        plan = self.counties.get(cells.county_fips)
        if (
            plan is None
            or not np.array_equal(plan.ix, cells.ix)
            or not np.array_equal(plan.iy, cells.iy)
            or not np.array_equal(plan.residential, cells.residential)
            or plan.nocoord_residential != cells.nocoord_residential
        ):
            raise ExportRefused(
                f"refused: county {cells.county_fips} cells or counts differ from the "
                "suppression plan of this data lock, so its hidden cell ids could "
                "differ"
            )
        return _publish(cells, plan, self.k)


def _shared_ids(counties: Sequence[CountyCells]) -> set[tuple[int, int]]:
    seen: dict[tuple[int, int], int] = {}
    for c in counties:
        for key in zip(c.ix.tolist(), c.iy.tolist(), strict=True):
            seen[key] = seen.get(key, 0) + 1
    return {key for key, count in seen.items() if count > 1}


def plan_suppression(counties: Sequence[CountyCells], k: int | None) -> SuppressionPlan:
    """Return the suppression plan of one data lock. A cell under k is hidden; each
    county is completed (_complete); a cell split by a county line is hidden in every
    county once it is hidden in one (joint suppression, Q1), repeated until nothing
    changes. Each county piece must itself hold >= k parcels, so the merged cell (the
    sum of its pieces) does too; no merged cell is published (blocked until counsel
    answers, OTHER-TEAM)."""
    k = _checked_k(k)
    if len({c.county_fips for c in counties}) != len(counties):
        raise ExportRefused("refused: a county appears twice in one export")
    shared = _shared_ids(counties)
    hidden = {c.county_fips: c.residential < k for c in counties}
    joint = {c.county_fips: np.zeros(len(c.ix), np.bool_) for c in counties}
    only = dict.fromkeys(hidden, False)
    while True:
        for c in counties:
            hidden[c.county_fips], only[c.county_fips] = _complete(
                c, hidden[c.county_fips], joint[c.county_fips], k
            )
        hidden_keys = {
            key
            for c in counties
            for key, h in zip(
                zip(c.ix.tolist(), c.iy.tolist(), strict=True),
                hidden[c.county_fips].tolist(),
                strict=True,
            )
            if h and key in shared
        }
        changed = False
        for c in counties:
            keys = zip(c.ix.tolist(), c.iy.tolist(), strict=True)
            want = np.fromiter(
                (key in hidden_keys for key in keys), np.bool_, len(c.ix)
            )
            new = want & ~hidden[c.county_fips]
            if new.any():
                joint[c.county_fips] = joint[c.county_fips] | new
                changed = True
        if not changed:
            break
    return SuppressionPlan(
        k=k,
        counties={
            c.county_fips: CountyPlan(
                county_fips=c.county_fips,
                ix=c.ix,
                iy=c.iy,
                residential=c.residential,
                nocoord_residential=c.nocoord_residential,
                hidden=hidden[c.county_fips],
                county_only=only[c.county_fips],
            )
            for c in counties
        },
    )


def _tally(cells: CountyCells, idx: npt.NDArray[np.intp], bucket: bool) -> Tally:
    values = {n: float(v[idx].sum()) for n, v in cells.values.items()}
    residential = int(cells.residential[idx].sum())
    if bucket:
        residential += cells.nocoord_residential
        for n, v in cells.nocoord_values.items():
            values[n] = values.get(n, 0.0) + v
    return Tally(cells=len(idx), residential=residential, values=values)


def _publish(cells: CountyCells, plan: CountyPlan, k: int) -> PublishedCounty:
    every = np.arange(len(cells.ix))
    bucket = cells.nocoord_parcels > 0
    total = _tally(cells, every, bucket)
    shown_n = cells.nocoord_residential
    row: dict[str, Any] = {"parcels_present": bucket}
    if _bucket_unknown(shown_n, k):
        row["residential"] = None
        row["under_k"] = True
    else:
        row["residential"] = shown_n
    if plan.county_only:
        return PublishedCounty(cells.county_fips, {}, None, total, True, row)
    hidden = plan.hidden
    published = {
        cell_id(cells.ix[i], cells.iy[i]): _tally(cells, np.array([i]), False)
        for i in every[~hidden]
    }
    gone = every[hidden]
    suppressed = _tally(cells, gone, bucket) if len(gone) or bucket else None
    return PublishedCounty(cells.county_fips, published, suppressed, total, False, row)


def suppress(cells: CountyCells, k: int | None) -> PublishedCounty:
    """Return one county's cells after the small-cell rule, complementary suppression
    and the pin audit (plan_suppression for this county alone, then apply)."""
    return plan_suppression([cells], k).apply(cells)


def export_grid(
    source: Mapping[str, Any],
    counties: Sequence[CountyCells],
    plan: SuppressionPlan,
    crs: str,
) -> dict[str, Any]:
    """Return one lever grid (one lever level) as published: the source's lever, level
    and lock_sha, the grid CRS and cell size, and each county under the lock's plan
    (built once per lock; R3). The field synthetic is copied only when the source
    carries it, never added."""
    out: dict[str, Any] = {
        "lever": source["lever"],
        "level": source["level"],
        "lock_sha": source["lock_sha"],
        "grid_crs": crs,
        "cell_m": CELL_M,
        "k": plan.k,
        "counties": {c.county_fips: plan.apply(c).as_dict() for c in counties},
    }
    if "synthetic" in source:
        out["synthetic"] = source["synthetic"]
    return out


def run_bundle(
    run_hash: str,
    methods: Mapping[str, str],
    figures: Sequence[Mapping[str, Any]],
    variants: Sequence[Mapping[str, Any]],
    method_deltas: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Return the run part of the export (AMENDMENT-A2 A2-M2, A2-M5, A2-M9, A2-M12):
    each methods map once (keyed by methods_ref), the Figures, the "Variants run" ledger
    (every variant, none dropped, in id order) and at most two method-delta Figures,
    each naming a variant in the ledger. Refuse a Figure whose methods_ref does not
    resolve."""
    own = methods_ref(methods)
    maps: dict[str, dict[str, str]] = {own: dict(methods)}
    ledger = []
    for v in sorted(variants, key=lambda v: str(v["variant_id"])):
        ref = methods_ref(v["methods"])
        maps.setdefault(ref, dict(v["methods"]))
        ledger.append({"variant_id": v["variant_id"], "methods_ref": ref})
    for fig in figures:
        if fig.get("methods_ref") not in maps:
            raise ExportRefused(
                f"refused: a Figure's methods_ref {fig.get('methods_ref')!r} is not in "
                "the run's methods maps"
            )
        if fig.get("run_hash") != run_hash:
            raise ExportRefused("refused: a Figure's run_hash is not the run's")
    if len(method_deltas) > METHOD_DELTAS_MAX:
        raise ExportRefused(
            f"refused: {len(method_deltas)} method-delta Figures; at most two per run"
        )
    named = {v["variant_id"] for v in ledger}
    for d in method_deltas:
        if d["variant_id"] not in named:
            raise ExportRefused(
                f"refused: method-delta variant {d['variant_id']!r} is not in the "
                "ledger"
            )
    return {
        "run_hash": run_hash,
        "methods_ref": own,
        "methods": maps,
        "figures": [dict(f) for f in figures],
        "variants_run": ledger,
        "method_deltas": [dict(d) for d in method_deltas],
    }


def dumps(obj: Mapping[str, Any]) -> bytes:
    """Return the compact, key-sorted UTF-8 JSON the static site serves."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode()
