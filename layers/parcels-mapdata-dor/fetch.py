"""This script fetches the Alachua DOR Map Data PIN shapefile of each final roll vintage
(2014F to 2024F) into co_no=11/part.parquet: vintage, fid, PARCELNO and WKB geometry in
the file's own CRS, with a catalogue of every vintage (URL, raw sha256, as-of date from
the dbf) in the Parquet metadata. Session V11b made it (06-DESIGN D-1.38); b2p data
fetch parcels-mapdata-dor --counties 11 runs it, and the raw zips are deleted. Step 2
session A (team lead 2026-11-28) made it take any county on the statewide server
(B2P_STATEWIDE=1, b2p.fetch_scope): each county's PIN zip (found by its name, any
spelling) goes to its own partition. The 100 MB cap stays for every county: a larger
zip is skipped with its size until the team lead approves it (TL10 part 1).
"""

import datetime as dt
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import shapely  # type: ignore[import-untyped]
from b2p import dor_portal as portal
from b2p import transient
from b2p.download import DownloadError, check_zip, data_dir, safe_child, snapshot_of
from b2p.fetch_scope import (
    county_fips,
    county_keys,
    county_name,
    fetch_counties,
    file_cap,
    name_key,
)
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.vintage import (
    Catalogue,
    SkippedVintage,
    VintageInput,
    locked_sha,
    with_catalogue,
)

LAYER = "parcels-mapdata-dor"
FOLDER = f"{portal.ROOT}/Map Data"
VINTAGES = tuple(f"{y}F" for y in range(2014, 2025))  # origins 2015 to 2025 (D-1.38)
ALACHUA = 11
FIPS = "12001"
# Team lead approval TL10 part 1 (2026-11-08): ask before any single file over 100 MB.
CAP = 100_000_000
MAX_UNZIPPED = 1_000_000_000  # chosen: the largest Alachua shapefile seen was 125 MB
KEEP = "PARCELNO"  # the only dbf field read (D-2.3: owner fields never leave the zip)
# 2026-12-20: the one other spelling of the id field in the 737 county x vintage PIN
# files (dbf headers read 2026-12-20): Hillsborough 2018F writes PARCELID, and its
# first records equal the PARCELNO values of the same county's 2017F and 2019F files
# (29-06S-02W-0000-0020-0000, ...). It is read in place of PARCELNO.
ALIASES = ("PARCELID",)
_PIN = re.compile(r"alachua_(?:\d{4})?pin(?:\.shp)?\.zip", re.IGNORECASE)
# Any county's PIN zip: <county name>_<optional year>pin.zip; the name is compared by
# b2p.fetch_scope.name_key (spellings of other counties were not all read).
_ANY_PIN = re.compile(r"(?P<name>.+?)_(?:\d{4})?pin(?:\.shp)?\.zip", re.IGNORECASE)


def is_pin(name: str, co_no: int = ALACHUA) -> bool:
    """True when a file name is the PIN zip of county co_no."""
    if co_no == ALACHUA:
        return _PIN.fullmatch(name) is not None
    m = _ANY_PIN.fullmatch(name)
    return m is not None and name_key(m["name"]) in county_keys(co_no)


SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()),
        ("vintage", pa.string()),
        ("fid", pa.int64()),
        ("parcel_id", pa.string()),
        ("geometry", pa.binary()),
    ]
)


def _warn(text: str) -> None:
    print(f"{LAYER}: {text}", file=sys.stderr)


def _vintages() -> list[str]:
    raw = os.environ.get("B2P_MAPDATA_VINTAGES", "").strip()
    if not raw:
        return list(VINTAGES)
    picked = [v.strip().upper() for v in raw.split(",") if v.strip()]
    bad = [v for v in picked if v not in VINTAGES]
    if bad:
        raise ValueError(
            f"B2P_MAPDATA_VINTAGES {bad}: use {VINTAGES[0]} to {VINTAGES[-1]}"
        )
    return picked


def _find(
    vintage: str, folders: set[str], co_no: int = ALACHUA,
    cache: dict[str, list[portal.Entry]] | None = None,
) -> list[portal.Entry]:  # fmt: skip
    """Return the county's PIN zips of a vintage folder, looking in its PIN subfolder
    (2024F/2024F PIN) when the folder itself holds none; [] when no such folder.
    cache keeps each folder's listing, so 67 counties list it once."""
    if vintage not in folders:
        return []
    cache = {} if cache is None else cache

    def files(path: str) -> list[portal.Entry]:
        if path not in cache:
            cache[path] = portal.listing(path, "Files", LAYER)
        return cache[path]

    folder = f"{FOLDER}/{vintage}"
    hits = [e for e in files(folder) if is_pin(e.name, co_no)]
    if hits:
        return hits
    key = f"{folder}#folders"
    if key not in cache:
        cache[key] = portal.listing(folder, "Folders", LAYER)
    for sub in cache[key]:
        if sub.name.upper() == f"{vintage} PIN":
            hits += [e for e in files(sub.url_path) if is_pin(e.name, co_no)]
    return hits


def _dbf_date(head: bytes) -> dt.date | None:
    """Return the last update date in a dbf header (bytes 1 to 3), None if invalid."""
    try:
        return dt.date(1900 + head[1], head[2], head[3])
    except (IndexError, ValueError):
        return None


def _shapefile(path: Path) -> tuple[str, dict[str, object]]:
    """Return the .shp member and the as-of facts of a checked PIN zip."""
    names = check_zip(path, file_cap(MAX_UNZIPPED))
    shps = [n for n in names if n.lower().endswith(".shp")]
    if len(shps) != 1:
        raise ValueError(f"{path.name} holds {len(shps)} .shp files, not one")
    stem = shps[0][:-4]
    with zipfile.ZipFile(path) as archive:
        members = {i.filename: i for i in archive.infolist()}
        dbf = members.get(stem + ".dbf")
        if dbf is None or stem + ".shx" not in members:
            raise ValueError(f"{path.name} lacks the .dbf or .shx of {shps[0]}")
        with archive.open(dbf) as raw:
            head = raw.read(32)
        prj = members.get(stem + ".prj")
        wkt = archive.read(prj).decode("latin-1") if prj else ""
    facts: dict[str, object] = {
        "dbf": _dbf_date(head),
        "zip": dt.datetime(*dbf.date_time).date(),
        "zip_text": dt.datetime(*dbf.date_time).isoformat(sep=" "),
        "dbf_name": dbf.filename,
        "prj": wkt,
    }
    return shps[0], facts


def _asof(facts: dict[str, object]) -> tuple[dt.date | str, str]:
    """Return the as-of date (the later of the dbf and zip dates) and its evidence."""
    dbf, zipped = facts["dbf"], facts["zip"]
    known = [d for d in (dbf, zipped) if isinstance(d, dt.date) and d.year >= 1990]
    stated = dbf.isoformat() if isinstance(dbf, dt.date) else "invalid"
    text = (
        f"dbf header last update {stated}"
        f"; zip entry {facts['dbf_name']} dated {facts['zip_text']}; the later is used"
        "; DOR readme: county parcel shapefiles are due to PTO by April 1 each year"
    )
    if not known:
        return "NOT FOUND", text
    return max(known), text


def _flat(wkb: pa.ChunkedArray) -> pa.Array:
    """Return the shapes as 2D WKB: the 2016F to 2024F Alachua files are Polygon Z
    (pyogrio cannot drop Z while reading Arrow, so shapely does it here).

    2026-12-20: a county file on the statewide server held a ring that is not closed
    (GEOS "Points of LinearRing do not form a closed linestring"), which stopped
    the layer. A shape GEOS cannot read is kept as the bytes the file holds; the
    fit reads only the vintage and parcel id of this layer."""
    raw = wkb.combine_chunks().to_numpy(zero_copy_only=False)
    try:
        shapes = shapely.from_wkb(raw)
    except shapely.errors.GEOSException:
        shapes = shapely.from_wkb(raw, on_invalid="ignore")
    bad = shapely.is_missing(shapes) & np.array([b is not None for b in raw])
    if shapely.has_z(shapes).any():
        shapes = shapely.force_2d(shapes)
    out = shapely.to_wkb(shapes)
    if bad.any():
        out = np.where(bad, raw, out)
        _warn(f"{int(bad.sum()):,} shapes GEOS cannot read kept as written")
    return pa.array(out, pa.binary())


def _convert(
    path: Path, vintage: str, out: Path, co_no: int = ALACHUA
) -> tuple[int, int, dict[str, object]]:
    """Write one vintage's table to out; return rows, distinct ids and details."""
    shp, facts = _shapefile(path)
    source = f"/vsizip/{path}/{shp}"
    info = pyogrio.read_info(source)
    seen = [str(f) for f in info["fields"]]
    field = next((f for f in (KEEP, *ALIASES) if f in seen), None)
    if field is None:
        raise ValueError(f"{path.name} has no {KEEP} field (fields: {seen})")
    meta, table = pyogrio.read_arrow(source, columns=[field], return_fids=True)
    geom = meta["geometry_name"] or "wkb_geometry"
    n = table.num_rows
    ids = table[field].cast(pa.string())
    out_table = pa.table(
        {
            "co_no": pa.array([co_no] * n, pa.int16()),
            "vintage": pa.array([vintage] * n, pa.string()),
            "fid": table["OGC_FID"].cast(pa.int64()),
            "parcel_id": ids,
            "geometry": _flat(table[geom]),
        },
        schema=SCHEMA,
    )
    pq.write_table(out_table, out, compression="zstd")
    distinct = int(pc.count_distinct(ids, mode="only_valid").as_py())
    details: dict[str, object] = dict(facts)
    details.update(
        {
            "crs": str(meta.get("crs") or ""),
            "geometry_type": str(info.get("geometry_type") or ""),
            "dbf_fields_seen": seen,
            "dbf_fields_dropped": [f for f in seen if f != field],
            "id_field": field,
            "null_parcel_ids": int(ids.null_count),
            "member": shp,
        }
    )
    return n, distinct, details


def _details(d: dict[str, object]) -> dict[str, str | int | list[str]]:
    """Return the catalogue details: text, numbers and field lists only."""
    keep: dict[str, str | int | list[str]] = {}
    for key in ("crs", "geometry_type", "dbf_fields_seen", "dbf_fields_dropped"):
        value = d[key]
        keep[key] = value if isinstance(value, list) else str(value)
    keep["null_parcel_ids"] = int(str(d["null_parcel_ids"]))
    keep["member"] = str(d["member"])
    if d.get("id_field", KEEP) != KEEP:  # only when an alias was read (unchanged else)
        keep["id_field"] = str(d["id_field"])
    keep["prj_wkt"] = str(d["prj"])
    return keep


def tmp_name(vintage: str, co_no: int = ALACHUA) -> str:
    """The converted vintage's file in the tmp folder (one per county)."""
    return f"{vintage}.parquet" if co_no == ALACHUA else f"{co_no}-{vintage}.parquet"


def _one(
    vintage: str, folders: set[str], tmp: Path, co_no: int = ALACHUA,
    cache: dict[str, list[portal.Entry]] | None = None,
) -> VintageInput | SkippedVintage:  # fmt: skip
    """Fetch and convert one vintage of a county into tmp, or say why not."""
    who = "Alachua" if co_no == ALACHUA else county_name(co_no)
    hits = _find(vintage, folders, co_no, cache)
    if not hits:
        return SkippedVintage(
            layer=LAYER, vintage=vintage, file="pin", url=None, bytes=None,
            reason=(
                f"NOT FOUND: no {who} PIN zip in the Map Data {vintage} folder"
                if vintage in folders
                else f"NOT FOUND: the Map Data folder has no {vintage} folder"
            ),
        )  # fmt: skip
    if len(hits) > 1:
        names = [h.name for h in hits]
        if co_no == ALACHUA:
            raise ValueError(f"{vintage}: {len(hits)} {who} PIN zips {names}; refused")
        _warn(f"{who} {vintage}: {len(hits)} PIN zips {names}; none taken")
        return SkippedVintage(
            layer=LAYER, vintage=vintage, file="pin", url=None, bytes=None,
            reason=f"NOT FOUND: {len(hits)} {who} PIN zips {names}, none taken",
        )  # fmt: skip
    item = hits[0]
    url = portal.public_url(item.url_path)
    cap = file_cap(CAP)
    if item.size is not None and item.size > cap:
        _warn(f"{vintage}: {item.name} is listed at {item.size:,} bytes; not fetched")
        # off the statewide server the cap holds (TL10 part 1); the skip names the size
        return SkippedVintage(
            layer=LAYER, vintage=vintage, file="pin", url=url, bytes=item.size,
            reason=(
                f"over the {CAP:,} byte approval cap (listed {item.size:,} bytes); "
                "ask the team lead first (TL10 part 1)"
            ),
        )  # fmt: skip
    input_id = f"{LAYER}-{vintage.lower()}"
    zname = f"{vintage}.zip" if co_no == ALACHUA else f"{co_no}-{vintage}.zip"
    # the lock row is per county: Alachua's sha must never gate another county's file
    locked = locked_sha(input_id, county_fips(co_no))
    got = portal.download(item, f"{LAYER}/{zname}", cap, locked)
    try:
        rows, distinct, facts = _convert(
            got.path, vintage, tmp / tmp_name(vintage, co_no), co_no
        )
    except transient.Stopping:
        raise
    except Exception as exc:  # any error of this one file (a ValueError of its
        # layout, a DownloadError of an unreadable zip, a GDAL or GEOS error)
        # 2026-12-20: on the statewide server one county file of an unexpected layout
        # stopped the whole layer after hours; outside Alachua such a file is set
        # aside with its reason in the catalogue (the fit reads that county's
        # vintage as NOT FOUND, as for a missing file). Alachua's stay strict.
        if co_no == ALACHUA:
            raise
        _warn(f"{who} {vintage}: {item.name} refused: {exc}")
        return SkippedVintage(
            layer=LAYER, vintage=vintage, file="pin", url=url, bytes=got.bytes,
            reason=f"NOT FOUND: {item.name} refused: {str(exc)[:300]}",
        )  # fmt: skip
    finally:
        got.path.unlink(missing_ok=True)
    asof, evidence = _asof(facts)
    label = vintage if co_no == ALACHUA else f"{who} {vintage}"
    _warn(f"{label}: {rows:,} parcels, {got.bytes:,} bytes, as-of {asof}")
    return VintageInput(
        input_id=input_id, layer=LAYER, kind="mapdata-pin", vintage=vintage,
        roll_year=int(vintage[:4]), file="pin", url=url, bytes=got.bytes,
        sha256=got.sha256, asof=asof, asof_evidence=evidence, rows=rows,
        distinct_ids=distinct, portal_modified=item.modified,
        http_last_modified=portal.http_date(got), details=_details(facts),
    )  # fmt: skip


def _check_counties(counties: list[int] | None) -> list[int]:
    try:
        return fetch_counties(LAYER, counties)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; under the team lead's approval TL10 part 1 no other county's PIN "
            "zip is fetched here"
        ) from exc


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet holding every fetched vintage of each
    county asked (Alachua only off the statewide server, b2p.fetch_scope)."""
    numbers = _check_counties(counties)
    tmp = safe_child(data_dir(), f"tmp/{LAYER}")
    transient.make_folder(tmp, data_dir().resolve())
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    skipped: dict[int, list[SkippedVintage]] = {co: [] for co in numbers}
    try:
        folders = {e.name for e in portal.listing(FOLDER, "Folders", LAYER)}
        cache: dict[str, list[portal.Entry]] = {}
        for co in numbers:
            for vintage in _vintages():
                got = _one(vintage, folders, tmp, co, cache)
                if isinstance(got, VintageInput):
                    done[co].append(got)
                else:
                    skipped[co].append(got)
        if not any(done.values()):
            raise DownloadError(f"no Map Data vintage was fetched: {skipped}")
        for co in numbers:
            cat = Catalogue(inputs=done[co], skipped=skipped[co])
            schema = with_catalogue(SCHEMA, cat)
            part = out_dir / f"co_no={co}" / "part.parquet"
            part.parent.mkdir(parents=True)
            with (
                atomic_path(part) as dest,
                pq.ParquetWriter(dest, schema, compression="zstd") as writer,
            ):
                for item in done[co]:
                    writer.write_table(pq.read_table(tmp / tmp_name(item.vintage, co)))
    finally:
        for left in tmp.glob("*.parquet"):
            left.unlink(missing_ok=True)
    return snapshot_of(out_dir, layer_date([v for d in done.values() for v in d]))


def layer_date(done: list[VintageInput]) -> dt.date:
    """Return the layer's snapshot date: the latest vintage as-of date. The download
    date never stands in, so a layer with no dated vintage is refused."""
    dates = [v.asof for v in done if isinstance(v.asof, dt.date)]
    if not dates:
        raise ValueError(f"no fetched {LAYER} vintage has an as-of date; refused")
    return max(dates)
