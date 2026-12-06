"""This script fetches the Florida DOR sales data file (SDF) of each asked county.

It lists the DOR portal SDF folder of the latest year through the SharePoint REST API
(as the nal-dor fetch does), takes each county's Final zip, else its Preliminary one,
and writes co_no=NN/part.parquet with only the sale columns the engine reads (no
book, page or clerk number). Session V14a made it (D-1.16, D-1.44); b2p data fetch
sdf-dor runs it. The raw zip is deleted after the Parquet is written.
"""

import datetime as dt
import io
import json
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.csv as pcsv  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import download as dl
from b2p.download import DownloadError, is_loopback_url, safe_child
from b2p.fetch_scope import file_cap
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://floridarevenue.com"
SDF = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files/SDF"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/{}"
JSON = "application/json;odata=nometadata"
MAX_LISTING_BYTES = 5_000_000
# The project rule (CLAUDE.md): ask before any single download over 100 MB. A county
# SDF zip is far smaller (Alachua 2026F: 407,513 bytes, listed 2026-11-09).
MAX_ZIP_BYTES = 100_000_000
MAX_CSV_BYTES = 1_000_000_000
ALL_COUNTIES = range(11, 78)
_FILE = re.compile(
    r"(?P<name>[A-Za-z][A-Za-z .'-]*?)(?: (?P<no>\d{2}))?"
    r" (?P<roll>Final|Preliminary) SDF (?P<year>\d{4})\.zip"
)
_YEAR = re.compile(r"(?P<year>\d{4})[FP]")
# SDF fields read (2026 NAL, SDF, NAP Users Guide, Section 2, fields 1 to 23).
FIELDS = ["co_no", "parcel_id", "asmnt_yr", "dor_uc", "vi_cd", "sale_id_cd"]
FIELDS += ["qual_cd", "sale_yr", "sale_mo", "sale_prc", "multi_par_sal"]
NUMBERS = {"asmnt_yr", "sale_yr", "sale_mo", "sale_prc"}
SOURCE = [f.upper() for f in FIELDS]


@dataclass(frozen=True)
class SaleFile:
    co_no: int
    roll: str
    url_path: str
    modified: dt.date


def _warn(text: str) -> None:
    print(f"sdf-dor: {text}", file=sys.stderr)


def _get(base: str, path: str, name: str, limit: int, accept: str = "") -> Path:
    """Download base + path to tmp/<name> in the data dir (b2p.download, which opens
    every exchange through b2p.transport.open_url under its Guard)."""
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)
    got = dl.download(
        base + path,
        dest,
        root=root,
        max_bytes=limit,
        allow_local_http=is_loopback_url(base),
        accept=accept,
    )
    return got.path


def _listing(base: str, folder: str, kind: str) -> list[dict[str, Any]]:
    """Return the Folders or Files entries of a portal folder, checked to lie in it."""
    api = quote(API.format(folder, kind), safe="/'()")
    path = _get(base, api, f"sdf-dor-{kind.lower()}.json", MAX_LISTING_BYTES, JSON)
    try:
        entries = json.loads(path.read_bytes())["value"]
    finally:
        path.unlink(missing_ok=True)
    good = []
    for entry in entries:
        name, url = str(entry.get("Name", "")), str(entry.get("ServerRelativeUrl", ""))
        if "/" in name or ".." in PurePosixPath(url).parts or url != f"{folder}/{name}":
            _warn(f"refusing listing entry {name!r} at {url!r}: not in {folder}")
            continue
        good.append(entry)
    return good


def _portal(base: str, wanted: set[int]) -> dict[int, SaleFile]:
    """Return each wanted county's Final SDF of the latest year, else Preliminary."""
    folders = {}
    for entry in _listing(base, SDF, "Folders"):
        if match := _YEAR.fullmatch(entry["Name"]):
            folders[entry["Name"]] = int(match["year"])
    if not folders:
        raise ValueError("the SDF folder lists no year folder like 2026F or 2026P")
    year = max(folders.values())
    found: dict[int, SaleFile] = {}
    for folder in [f for f in (f"{year}P", f"{year}F") if f in folders]:  # Final wins
        for entry in _listing(base, f"{SDF}/{folder}", "Files"):
            match = _FILE.fullmatch(entry["Name"])
            if not match or not match["no"] or int(match["year"]) != year:
                continue
            co_no = int(match["no"])
            if co_no not in wanted:
                continue
            size = int(entry.get("Length", 0) or 0)
            if size > file_cap(MAX_ZIP_BYTES):
                raise ValueError(
                    f"{entry['Name']} is {size:,} bytes, over the 100 MB ask-first rule"
                )
            stamp = dt.datetime.fromisoformat(entry["TimeLastModified"]).date()
            found[co_no] = SaleFile(
                co_no, match["roll"].lower(), entry["ServerRelativeUrl"], stamp
            )
    return found


def _number(table: pa.Table, column: str, label: str) -> pa.Array:
    text = pc.fill_null(pc.utf8_trim_whitespace(table[column]), "")
    try:
        return pc.cast(pc.if_else(pc.equal(text, ""), None, text), pa.int64())
    except pa.ArrowInvalid as exc:
        raise ValueError(f"{label}: {column} is not a whole number: {exc}") from exc


def read_sales(raw: bytes | Path, co_no: int, roll: str) -> pa.Table:
    """Return the sale rows of one county's SDF zip (or CSV bytes), checked: every
    CO_NO equals co_no. Text columns keep leading zeros; empty text is null."""
    label = f"SDF CO_NO {co_no}"
    if isinstance(raw, Path):
        names = [
            n
            for n in dl.check_zip(raw, file_cap(MAX_CSV_BYTES))
            if n.lower().endswith(".csv")
        ]
        if len(names) != 1:
            raise DownloadError(f"{raw.name} holds {len(names)} CSV files, not one")
        with zipfile.ZipFile(raw) as archive:
            body = archive.read(names[0])
    else:
        body = raw
    options = pcsv.ConvertOptions(
        include_columns=SOURCE,
        column_types=dict.fromkeys(SOURCE, pa.string()),
        null_values=[""],
        strings_can_be_null=True,
    )
    try:
        table = pcsv.read_csv(io.BytesIO(body), convert_options=options)
    except (pa.ArrowInvalid, KeyError) as exc:
        raise ValueError(f"{label} is not a readable SDF file: {exc}") from exc
    if set(_number(table, "CO_NO", label).to_pylist()) != {co_no}:
        raise ValueError(f"{label}: the file holds another county's rows")
    out: dict[str, pa.Array] = {"co_no": pa.array([co_no] * table.num_rows, pa.int16())}
    for name in FIELDS[1:]:
        upper = name.upper()
        out[name] = _number(table, upper, label) if name in NUMBERS else table[upper]
    out["roll"] = pa.array([roll] * table.num_rows, pa.string())
    return pa.table(out)


def _write(out_dir: Path, table: pa.Table, co_no: int) -> None:
    part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
    part.parent.mkdir()
    with atomic_path(part) as temp:
        pq.write_table(table, temp, compression="zstd")
    _warn(f"CO_NO {co_no}, {table.num_rows:,} sales")


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each asked county (None: all 67).

    A county with no file on the portal is skipped with a warning; when no county
    is found the fetch fails (no substitute, no lock row)."""
    wanted = set(ALL_COUNTIES) if counties is None else set(counties)
    if any(type(n) is not int or n not in ALL_COUNTIES for n in wanted):
        raise ValueError(f"DOR county numbers run from 11 to 77, not {sorted(wanted)}")
    base = os.environ.get("B2P_SDF_BASE_URL", "").strip().rstrip("/") or DEFAULT_BASE
    portal = _portal(base, wanted)
    dates = []
    for co_no in sorted(portal):
        item = portal[co_no]
        path = _get(
            base,
            quote(item.url_path),
            f"sdf-dor-{co_no:02d}.zip",
            file_cap(MAX_ZIP_BYTES),
        )
        try:
            _write(out_dir, read_sales(path, co_no, item.roll), co_no)
        finally:
            path.unlink(missing_ok=True)  # the raw zip never stays
        dates.append(item.modified)
    missing = sorted(wanted - set(portal))
    if not dates:
        raise DownloadError(f"no SDF file on the DOR portal for CO_NO {missing}")
    if missing:
        _warn(f"no SDF file for CO_NO {', '.join(map(str, missing))}")
    return dl.snapshot_of(out_dir, max(dates))
