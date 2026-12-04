"""This module builds the fit-year data folder of V20 WP3b (STATUS "V20 WP3b answers",
"V20 WP3b cutoff correction"): for fit year y, the Map Data {y-1}F PIN polygons become
parcels-fgio and the current NAL rolled back by the origins' rule becomes nal-dor, every
other layer is hard-linked, and the folder gets its own data.lock and store. It also
runs the base and +10% capacity pair on that store and stacks fit years for the fit.
Session V20 made it.

Rules (every derived value is labelled `estimate`):
- atom set: the {y-1}F PIN ids by the Map Data id rule (b2p.vintage_build.ID_SQL), one
  parcels-fgio row per id with the FGIO layer's own conversion (parcels-fgio
  fetch.parcels_table: area in the file's CRS units x metre factor, the centroid or
  point on surface in lon, lat EPSG:4269).
- rollback: ACT_YR_BLT >= y - 1, the PIN roll year (parcels.rollback_cutoff =
  "pin_roll_year"), the origins' rule (b2p.vintage_build.rolled_parcels, STATUS "V15
  rollback cutoff"). A rolled-back parcel keeps land only: just value = LND_VAL,
  building fields 0 or null, homestead False (HOMESTEAD_NOTE), and dor_uc the vacant
  code of its DOR group (000, 010, 040, 070, 080; layers/zoning-proxy/lookup.yaml from
  the DOR 2026 NAL Users Guide);
  a group with no vacant code (agricultural 050 to 069, 090 to 099) gets null and is
  counted. The origins' builder uses the same rule (b2p.vintage_build.vacant_code).
- outcome: units finished in y - 1 are neither atom state nor a fit-year y outcome.
- zoning: today's rules ("fit-year zoning NOT FOUND, today's rules used").
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyproj

from b2p import hazard
from b2p import vintage as vt
from b2p import vintage_build as vb
from b2p.datalock import (
    DataLock,
    LockRow,
    current_lock_sha,
    current_rows,
    distinct_ids,
    gen_entries,
    layer_dir,
    pinned,
    publish_generation,
    read_lock,
    store_lock_sha,
    write_lock,
)
from b2p.download import snapshot_of
from b2p.fit import CapacityPair
from b2p.store import build_store, open_duckdb

ALACHUA, FIPS = 11, "12001"  # the default county (A3); any county via co_no=
ROLLBACK_CUTOFF = "pin_roll_year"  # parcels.rollback_cutoff, V26 registers it
# The derivation version in the cache key; 2 rolls the homestead back (checker LOW 4).
RULE_VERSION = "fit-year-2"
PARCELS_LAYER, NAL_LAYER = "parcels-fgio", "nal-dor"
TODAY = "today"  # b2p.histograms.TODAY, the shared today side
ZONING_LABEL = "fit-year zoning NOT FOUND, today's rules used"
CHECK_LABEL = "proxy atoms: today's parcels"
OUTCOME_NOTE = (
    "units finished in y - 1 are neither atom state nor a fit-year y outcome: the "
    "{y-1}F roll rolls them back to land, and the fit-year y target counts only "
    "units built in y"
)
VACANT_NOTE = vb.VACANT_NOTE  # one rule with the origins (V26 WP1)
HOMESTEAD_NOTE = (
    "rolled-back homestead: False, rolled back with the building (a parcel with no "
    "building at the {y-1}F roll has no residence on it; the {y-1}F homestead itself "
    "is NOT FOUND without the prior roll); estimate"
)
_KEEP = ("geo",)  # non-layer folders the store reads (district point joins)
META = "fit-year.json"


def county_fips(co_no: int) -> str:
    """The 5-digit FIPS of a DOR county number, from the active state pack."""
    from b2p import states

    fips = states.active().county_fips.get(co_no)
    if fips is None:
        raise ValueError(f"county {co_no} is not in the state pack")
    return fips


def cutoff_year(year: int) -> int:
    """The rollback year of fit year y: the {y-1}F PIN roll year."""
    return year - 1


def pin_vintage(year: int) -> str:
    return f"{year - 1}F"


vacant_code = vb.vacant_code  # the origins' rule, one for fit years and origins


@dataclass(frozen=True)
class FitYear:
    """A built fit-year folder: data (its data root), lock (its data.lock) and
    lock_sha; protocol the derivation and counts; cached True when reused."""

    year: int
    data: Path
    lock: Path
    lock_sha: str
    protocol: dict[str, Any]
    cached: bool
    seconds: dict[str, float]
    co_no: int = ALACHUA


@dataclass(frozen=True)
class RunPair:
    pair: CapacityPair
    base_run: Path
    plus_run: Path
    seconds: float


def _pin_item(src: Path, year: int, co_no: int = ALACHUA) -> vt.VintageInput:
    cats = vt.read_catalogues(src, pinned(src), (vt.PARCELS,), co_no=co_no)
    cat = cats.get(vt.PARCELS)
    want = pin_vintage(year)
    hits = [v for v in (cat.inputs if cat else []) if v.vintage == want]
    if len(hits) != 1:
        raise vt.MissingVintage(
            f"{vt.PARCELS} {want} (the atom roll of fit year {year}) was not fetched"
            if not hits
            else f"{vt.PARCELS} {want} is listed {len(hits)} times"
        )
    return hits[0]


def _layers(src: Path) -> dict[str, Path]:
    """Layer id -> the folder to read it from in src (pinned object or legacy)."""
    from b2p.registry import scan

    pin = pinned(src)
    ids = set(gen_entries(pin.gen))
    ids |= {s.id for s in scan() if (src / s.id).is_dir()}
    return {i: layer_dir(i, src, pin) for i in sorted(ids)}


def _object_sha(folder: Path) -> str:
    return snapshot_of(folder, dt.date(2000, 1, 1)).sha256


def _key_fields(
    year: int, src_lock: Path, layers: dict[str, Path], co_no: int = ALACHUA
) -> dict[str, Any]:
    """The cache key fields: year, rule version, the source data.lock sha and every
    source object (its object sha, or the bytes' sha of a legacy folder); the county
    number too for a county other than Alachua (Alachua keys stay as they were)."""
    objects = {
        layer: folder.name if folder.parent.parent.name == "objects"
        else _object_sha(folder)
        for layer, folder in layers.items()
    }  # fmt: skip
    fields = {"year": year, "rule_version": RULE_VERSION, "objects": objects,
              "source_lock_sha": current_lock_sha(src_lock)}  # fmt: skip
    if co_no != ALACHUA:
        fields["co_no"] = co_no
    return fields


def _key(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def _link_tree(src: Path, dst: Path, skip: tuple[str, ...] = ()) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for entry in sorted(src.iterdir()):
        if entry.name in skip:
            continue
        if entry.is_dir():
            shutil.copytree(entry, dst / entry.name, copy_function=os.link)
        else:
            os.link(entry, dst / entry.name)


def _pin_rows(
    con: Any, pin_path: Path, vintage: str, co_no: int = ALACHUA,
    nal_path: Path | None = None,
) -> tuple[pa.Table, int, int]:  # fmt: skip
    """The PIN rows of a vintage with a usable id (PARCEL_ID, geometry), the row
    count and the unusable-id count; with nal_path, ids in the NAL's spelling
    (b2p.vintage_build.KEY_SQL, as rolled_parcels gives them)."""
    scan = "read_parquet('" + str(pin_path).replace("'", "''") + "')"
    if nal_path is None:
        sql = (
            f"SELECT {vb.ID_SQL} AS PARCEL_ID, geometry FROM {scan} "  # noqa: S608
            "WHERE co_no = ? AND vintage = ? ORDER BY fid"
        )
    else:
        nal = "read_parquet('" + str(nal_path).replace("'", "''") + "')"
        sql = (
            f"WITH p0 AS (SELECT fid, {vb.ID_SQL} AS pid0, geometry FROM {scan} "  # noqa: S608
            "WHERE co_no = ? AND vintage = ?), "
            + vb.spelled_cte("p", "p0", f"SELECT parcel_id FROM {nal}")  # noqa: S608
            + " SELECT pid AS PARCEL_ID, geometry FROM p ORDER BY fid"
        )
    raw = con.execute(sql, [co_no, vintage]).to_arrow_table()
    usable = raw.filter(pc.is_valid(raw["PARCEL_ID"]))
    return usable, raw.num_rows, raw.num_rows - usable.num_rows


def _parcels_table(
    raw: pa.Table, item: vt.VintageInput, co_no: int = ALACHUA
) -> pa.Table:
    from b2p.registry import fetch_function

    crs_text = str(item.details.get("crs") or item.details.get("prj_wkt") or "")
    if not crs_text:
        raise ValueError(f"{item.input_id}: no CRS in the catalogue")
    convert = fetch_function(PARCELS_LAYER).__globals__["parcels_table"]
    return convert(co_no, raw, "geometry", pyproj.CRS.from_user_input(crs_text))


_NAL_SQL = """
SELECT n.*, r.rolled_back, r.jv_current, r.tot_lvg_area AS r_tla,
    r.no_res_unts AS r_nru, r.no_buldng AS r_nb, r.act_yr_blt AS r_ayb,
    r.eff_yr_blt AS r_eyb
FROM {nal} n JOIN rolled r ON r.parcel_id = n.parcel_id AND r.matched
ORDER BY n.parcel_id
"""


def _nal_table(con: Any, rolled: pa.Table, nal_path: Path) -> tuple[pa.Table, int]:
    """The NAL rows of the matched PIN ids with the rollback applied, in the NAL's
    own schema, and the count of rolled-back parcels with no vacant code."""
    schema = pq.read_schema(nal_path)
    con.register("rolled", rolled)
    try:
        scan = "read_parquet('" + str(nal_path).replace("'", "''") + "')"
        got = con.execute(_NAL_SQL.format(nal=scan)).to_arrow_table()
    finally:
        con.unregister("rolled")
    back = got["rolled_back"].to_numpy(zero_copy_only=False).astype(bool)
    codes = got["dor_uc"].to_pylist()
    new = [vacant_code(c) if b else c for c, b in zip(codes, back, strict=True)]
    none = int(sum(1 for c, b in zip(new, back, strict=True) if b and c is None))
    over = {
        "dor_uc": pa.array(new, pa.string()),
        "jv": got["jv_current"], "tot_lvg_area": got["r_tla"],
        "no_res_unts": got["r_nru"], "no_buldng": got["r_nb"],
        "act_yr_blt": got["r_ayb"], "eff_yr_blt": got["r_eyb"],
        "homestead": pc.if_else(pa.array(back), False, got["homestead"]),
    }  # fmt: skip
    cols = [over.get(f.name, got[f.name]) for f in schema]
    table = pa.table(cols, names=schema.names).cast(schema)
    return table, none


def _write_layer(
    work: Path, layer: str, table: pa.Table, src_folder: Path, co_no: int = ALACHUA
) -> tuple[Path, str]:
    """Write the county's partition of a derived layer next to src's other counties
    (hard links) and return the folder and its object sha."""
    folder = work / layer
    folder.mkdir(parents=True)
    for part in sorted(src_folder.glob("co_no=*")):
        if part.name != f"co_no={co_no}":
            shutil.copytree(part, folder / part.name, copy_function=os.link)
    out = folder / f"co_no={co_no}" / "part.parquet"
    out.parent.mkdir()
    pq.write_table(table, out, compression="zstd", write_statistics=True)
    return folder, _object_sha(folder)


@dataclass(frozen=True)
class _Source:
    """The url, date and licence a derived row inherits: the source layer's current
    data.lock row, else (an adopted legacy layer has none) its manifest, date NOT
    FOUND."""

    url: str
    date: Any
    licence_text: str
    licence_class: Any
    fetched_at: dt.datetime | None


def _source_of(layer: str, rows: dict[Any, LockRow], fips: str = FIPS) -> _Source:
    from b2p.manifests import classify_licence
    from b2p.registry import scan

    row = rows.get((layer, fips))
    if row is not None:
        return _Source(str(row.url), row.last_edit_date, row.licence_text,
                       row.licence_class, row.fetched_at)  # fmt: skip
    m = next((s.manifest for s in scan() if s.id == layer), None)
    if m is None or m.source_url is None:
        raise ValueError(f"{layer}: no data.lock row of {fips} and no manifest url")
    return _Source(str(m.source_url), vt.NOT_FOUND, m.license,
                   classify_licence(m.license), None)  # fmt: skip


def _derived_row(
    layer: str, folder: Path, base: _Source, url: str, date: Any, when: dt.datetime,
    join_key: str, co_no: int = ALACHUA,
) -> LockRow:  # fmt: skip
    scope = folder / f"co_no={co_no}"
    snap = snapshot_of(scope, dt.date(2000, 1, 1))
    return LockRow(
        source=layer, county_fips=county_fips(co_no), url=url, last_edit_date=date,
        rows=snap.rows, distinct_ids=distinct_ids(sorted(scope.rglob("*.parquet")),
                                                  join_key),
        sha256=snap.sha256, licence_text=base.licence_text,
        licence_class=base.licence_class, fetched_at=when,
    )  # fmt: skip


def _join_key(layer: str) -> str:
    from b2p.registry import scan

    m = next(s.manifest for s in scan() if s.id == layer)
    if m is None:
        raise ValueError(f"{layer}: no manifest")
    return m.join_key


def _cached(out: Path, key: str) -> dict[str, Any] | None:
    meta = out / META
    if not meta.is_file():
        return None
    got = json.loads(meta.read_text(encoding="utf-8"))
    data, lock = out / "data", out / "data.lock"
    ok = (
        got.get("key") == key and lock.is_file()
        and current_lock_sha(lock) == got.get("lock_sha")
        and pinned(data).lock_sha == got.get("lock_sha")
        and store_lock_sha(data) == got.get("lock_sha")
    )  # fmt: skip
    return got if ok else None


def build(
    year: int, src: Path, src_lock: Path, out: Path, co_no: int = ALACHUA
) -> FitYear:
    """Build (or reuse) out/data, out/data.lock and out/fit-year.json for fit year y
    of county co_no (default Alachua) from the source data folder and its data.lock;
    src and src_lock are only read. Raise MissingVintage when the {y-1}F PIN roll was
    not fetched."""
    t0 = time.perf_counter()
    fips = county_fips(co_no)
    item = _pin_item(src, year, co_no)
    layers = _layers(src)
    for need in (vt.PARCELS, NAL_LAYER, PARCELS_LAYER):
        if need not in layers:
            raise FileNotFoundError(f"the fit-year folder needs the {need} layer")
    fields = _key_fields(year, src_lock, layers, co_no)
    key = _key(fields)
    hit = _cached(out, key)
    if hit is not None:
        check = {"check": round(time.perf_counter() - t0, 3)}
        return FitYear(year, out / "data", out / "data.lock", hit["lock_sha"],
                       hit["protocol"], True, check, co_no)  # fmt: skip
    lock = read_lock(src_lock)
    rows = current_rows(lock)
    nal_row = _source_of(NAL_LAYER, rows, fips)
    pin_row = _source_of(vt.PARCELS, rows, fips)
    shutil.rmtree(out, ignore_errors=True)
    data = out / "data"
    work = out / "work"
    work.mkdir(parents=True)
    pin_path = layers[vt.PARCELS] / f"co_no={co_no}" / "part.parquet"
    nal_path = layers[NAL_LAYER] / f"co_no={co_no}" / "part.parquet"
    con = open_duckdb()
    try:
        raw, pin_rows, unusable = _pin_rows(
            con, pin_path, item.vintage, co_no, nal_path
        )
        rolled = vb.rolled_parcels(
            con, pin_path, nal_path, cutoff_year(year), item.vintage, co_no
        )
        nal, no_vacant = _nal_table(con, rolled, nal_path)
    finally:
        con.close()
    t1 = time.perf_counter()
    parcels = _parcels_table(raw, item, co_no)
    t2 = time.perf_counter()
    folders = {
        PARCELS_LAYER: _write_layer(
            work, PARCELS_LAYER, parcels, layers[PARCELS_LAYER], co_no
        ),
        NAL_LAYER: _write_layer(work, NAL_LAYER, nal, layers[NAL_LAYER], co_no),
    }
    stamps = [r.fetched_at for r in (nal_row, pin_row) if r.fetched_at is not None]
    when = max(stamps) if stamps else dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
    added = [
        _derived_row(PARCELS_LAYER, folders[PARCELS_LAYER][0], pin_row, str(item.url),
                     item.asof if isinstance(item.asof, dt.date) else vt.NOT_FOUND,
                     when, _join_key(PARCELS_LAYER), co_no),
        _derived_row(NAL_LAYER, folders[NAL_LAYER][0], nal_row, nal_row.url,
                     nal_row.date, when, _join_key(NAL_LAYER), co_no),
    ]  # fmt: skip
    new_lock = DataLock(schema_version=1, entries=[*lock.entries, *added])
    lock_file = out / "data.lock"
    lock_sha = write_lock(lock_file, new_lock)
    for layer, folder in layers.items():
        if layer in folders:
            continue
        copy = work / layer
        _link_tree(folder, copy)
        folders[layer] = (copy, folder.name if folder.parent.parent.name == "objects"
                          else _object_sha(copy))  # fmt: skip
    data.mkdir(parents=True, exist_ok=True)
    for name in _KEEP:
        if (src / name).is_dir():
            _link_tree(src / name, data / name)
    publish_generation(data, lock_sha, folders)
    shutil.rmtree(work, ignore_errors=True)
    t3 = time.perf_counter()
    build_store(data)
    t4 = time.perf_counter()
    matched = int(pc.sum(rolled["matched"]).as_py() or 0)
    back = int(pc.sum(rolled["rolled_back"]).as_py() or 0)
    protocol = {
        "year": year, "pin_vintage": item.vintage, "pin_input": item.input_id,
        "rollback_cutoff": ROLLBACK_CUTOFF, "zoning": ZONING_LABEL,
        "outcome_note": OUTCOME_NOTE, "vacant_note": VACANT_NOTE,
        "homestead_note": HOMESTEAD_NOTE,
        "source_lock_sha": current_lock_sha(src_lock),
        "parcels": {
            "pin_rows": pin_rows, "unusable_ids": unusable,
            "set_size": rolled.num_rows, "matched": matched,
            "absent_from_current": rolled.num_rows - matched,
            "rolled_back": back,
            "rolled_back_pct": round(100.0 * back / matched, 4) if matched else None,
            "no_vacant_code": no_vacant,
            "rollback_cutoff": f"act_yr_blt >= {cutoff_year(year)}",
            "parcel_rows": parcels.num_rows,
        },
    }  # fmt: skip
    if co_no != ALACHUA:
        protocol["co_no"] = co_no
    seconds = {"derive": round(t1 - t0, 3), "polygons": round(t2 - t1, 3),
               "folder": round(t3 - t2, 3), "store": round(t4 - t3, 3)}  # fmt: skip
    meta = {"key": key, "key_fields": fields, "lock_sha": lock_sha,
            "protocol": protocol}  # fmt: skip
    (out / META).write_text(json.dumps(meta, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8")  # fmt: skip
    return FitYear(year, data, lock_file, lock_sha, protocol, False, seconds, co_no)


def run_pair(
    fy: FitYear, scenarios: list[str], out: Path, scale: float = 1.1,
    envelope: Any = None,
) -> RunPair:  # fmt: skip
    """Run the deterministic pipeline on the fit-year store of fy's county at
    capacity_scale 1 and scale (same settings otherwise) and pair the runs lot by
    lot."""
    from b2p.envelope import default_settings
    from b2p.fit import capacity_pair
    from b2p.pipeline import RunSettings, run_deterministic

    t0 = time.perf_counter()
    env = envelope or default_settings()
    runs = [
        run_deterministic(
            [fy.co_no], scenarios, out, fy.data,
            RunSettings(envelope=dataclasses.replace(env, capacity_scale=s)),
        )
        for s in (1.0, scale)
    ]  # fmt: skip
    pair = today_only(capacity_pair(runs[0], runs[1], fy.data))
    return RunPair(pair, runs[0], runs[1], round(time.perf_counter() - t0, 3))


def today_only(pair: CapacityPair) -> CapacityPair:
    """Keep the atoms of the run's shared today side (scenario and side "today"):
    the fit reproduces today's building, never a scenario's bill side."""
    if pair.rows is None:
        raise ValueError("today_only needs the pair's row keys (fit.capacity_pair)")
    keep = [i for i, r in enumerate(pair.rows) if (r.scenario, r.side) == (TODAY,) * 2]
    if not keep:
        raise ValueError("the runs have no today rows")
    new_of = np.full(len(pair.rows), -1, np.int64)
    new_of[keep] = np.arange(len(keep))
    rows = [pair.rows[i] for i in keep]
    return CapacityPair(_select(pair.base, new_of), _select(pair.plus, new_of),
                        pair.scale, rows)  # fmt: skip


def _select(a: hazard.Atoms, new_of: Any) -> hazard.Atoms:
    old = np.asarray(a.row, np.int64)
    idx = np.nonzero(new_of[old] >= 0)[0]
    adu = None if a.adu is None else hazard.Adu(*(np.asarray(x)[idx] for x in a.adu))
    return dataclasses.replace(
        a, row=new_of[old[idx]], n_rows=int((new_of >= 0).sum()),
        county=np.asarray(a.county)[idx], parcels=np.asarray(a.parcels)[idx],
        millage=np.asarray(a.millage)[idx], fin=np.asarray(a.fin)[idx],
        carry=np.asarray(a.carry)[idx], cap=np.asarray(a.cap)[idx],
        units=np.asarray(a.units)[idx], cls=np.asarray(a.cls)[idx],
        group=np.asarray(a.group)[idx], for_sale=np.asarray(a.for_sale)[idx],
        valid=np.asarray(a.valid)[idx], adu=adu,
    )  # fmt: skip


def stack(pairs: list[CapacityPair]) -> CapacityPair:
    """Stack fit years' pairs into one, each atom's parcels weighted 1 / Y, so the
    stacked units are the mean over years (STATUS "V20 WP3b answers" Q-W3b-1); the
    rows of year i are offset by the rows of the years before it."""
    if not pairs:
        raise ValueError("stack needs at least one fit year")
    scales = {p.scale for p in pairs}
    if len(scales) != 1:
        raise ValueError(f"the fit years' pairs have other scales: {sorted(scales)}")
    w = 1.0 / len(pairs)
    rows = None
    if all(p.rows is not None for p in pairs):
        rows = [r for p in pairs for r in (p.rows or [])]
    return CapacityPair(_stack([p.base for p in pairs], w),
                        _stack([p.plus for p in pairs], w), pairs[0].scale,
                        rows)  # fmt: skip


def _stack(atoms: list[hazard.Atoms], w: float) -> hazard.Atoms:
    taus = {a.tau for a in atoms}
    if len(taus) != 1:
        raise ValueError("the fit years' atoms have other loan taxes (tau)")
    adus = [a.adu for a in atoms]
    if any(x is None for x in adus) and not all(x is None for x in adus):
        raise ValueError("some fit years have the ADU option and some do not")
    offset = np.cumsum([0] + [a.n_rows for a in atoms])

    def cat(name: str) -> Any:
        return np.concatenate([np.asarray(getattr(a, name)) for a in atoms])

    adu = None
    if adus[0] is not None:
        adu = hazard.Adu(*(np.concatenate([np.asarray(x[i]) for x in adus])  # type: ignore[index]
                           for i in range(len(adus[0]))))  # fmt: skip
    row = np.concatenate([np.asarray(a.row, np.int64) + offset[i]
                          for i, a in enumerate(atoms)])  # fmt: skip
    return hazard.Atoms(
        row=row, n_rows=int(offset[-1]), county=cat("county"),
        parcels=cat("parcels").astype(np.float64) * w, millage=cat("millage"),
        fin=cat("fin"), carry=cat("carry"), cap=cat("cap"), units=cat("units"),
        cls=cat("cls"), group=cat("group"), for_sale=cat("for_sale"),
        valid=cat("valid"), tau=atoms[0].tau, adu=adu,
    )  # fmt: skip
