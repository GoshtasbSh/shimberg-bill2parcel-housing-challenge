"""This script fetches parcel attributes from the Florida DOR NAL tax roll files.

It takes each county's latest Final roll zip from the DOR portal, else its Preliminary
one, else a file in incoming/nal-dor, and writes co_no=NN/part.parquet without any owner
or fiduciary column. Session 02 made it; b2p data fetch nal-dor runs it. Session V03
made it keep earlier partitions from the folder datalock.layer_dir names.
"""

import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Any
from urllib.parse import quote

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.csv as pcsv  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import download as dl
from b2p.datalock import layer_dir
from b2p.download import DownloadError, is_loopback_url, safe_child
from b2p.fetch_scope import file_cap
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://floridarevenue.com"
NAL = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files/NAL"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/{}"
PORTAL = DEFAULT_BASE + quote(NAL)
JSON = "application/json;odata=nometadata"
INCOMING = "incoming/nal-dor"
MAX_LISTING_BYTES = 5_000_000
# V20-alachua: no single download over 100 MB without asking (CLAUDE.md); Alachua's
# NAL zip is about 8.6 MB, a larger county zip is refused (TooLarge) until asked.
MAX_ZIP_BYTES = 100_000_000
MAX_CSV_BYTES = 2_000_000_000
ALL_COUNTIES = range(11, 78)  # DOR county numbers
# DOR county names in county number order, 11 to 77 (2026 NAL users guide, field 1).
_NAMES = (
    "Alachua,Baker,Bay,Bradford,Brevard,Broward,Calhoun,Charlotte,Citrus,Clay,Collier,"
    "Columbia,Miami-Dade,DeSoto,Dixie,Duval,Escambia,Flagler,Franklin,Gadsden,"
    "Gilchrist,Glades,Gulf,Hamilton,Hardee,Hendry,Hernando,Highlands,Hillsborough,"
    "Holmes,Indian River,Jackson,Jefferson,Lafayette,Lake,Lee,Leon,Levy,Liberty,"
    "Madison,Manatee,Marion,Martin,Monroe,Nassau,Okaloosa,Okeechobee,Orange,Osceola,"
    "Palm Beach,Pasco,Pinellas,Polk,Putnam,Saint Johns,Saint Lucie,Santa Rosa,"
    "Sarasota,Seminole,Sumter,Suwannee,Taylor,Union,Volusia,Wakulla,Walton,Washington"
)
COUNTY_NAME = dict(zip(ALL_COUNTIES, _NAMES.split(","), strict=True))
_FILE = re.compile(
    r"(?P<name>[A-Za-z][A-Za-z .'-]*?)(?: (?P<no>\d{2}))?"
    r" (?P<roll>Final|Preliminary) NAL (?P<year>\d{4})\.zip"
)
_YEAR = re.compile(r"(?P<year>\d{4})[FP]")
_ROLL = re.compile(r"(final|preliminary)|NAL\d{2}([FP])\d{4}", re.IGNORECASE)
FIELDS = ["co_no", "parcel_id", "asmnt_yr", "roll", "dor_uc", "jv", "lnd_val"]
FIELDS += ["lnd_sqfoot", "tot_lvg_area", "act_yr_blt", "eff_yr_blt", "no_res_unts"]
FIELDS += ["no_buldng", "homestead", "tax_auth_cd", "state_par_id", "phy_addr1"]
FIELDS += ["phy_city", "phy_zipcd"]
NUMBERS = {"asmnt_yr", "jv", "lnd_val", "lnd_sqfoot", "tot_lvg_area", "act_yr_blt"}
NUMBERS |= {"eff_yr_blt", "no_res_unts", "no_buldng"}
# Only these columns are read; OWN_* and FIDU_* never leave the zip.
SOURCE = [f.upper() for f in FIELDS if f not in ("roll", "homestead")] + ["EXMPT_01"]


@dataclass(frozen=True)
class RollFile:
    co_no: int
    roll: str  # final or preliminary
    url_path: str  # ServerRelativeUrl, checked to lie in the NAL folder
    modified: dt.date


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


_BY_NAME = {_key(n): co for co, n in COUNTY_NAME.items()}
_BY_NAME |= {"dade": 23, "stjohns": 65, "stlucie": 66}


def _warn(text: str) -> None:
    print(f"nal-dor: {text}", file=sys.stderr)


def _county(name: str, number: str | None) -> int | None:
    """Return the county a file name means; a known county name beats its number."""
    by_name = _BY_NAME.get(_key(name))
    by_number = int(number) if number and int(number) in ALL_COUNTIES else None
    if by_name and by_number and by_name != by_number:
        _warn(f"{name!r} has number {by_number}; using {by_name} {name} by its name")
    return by_name or by_number


def _get(base: str, path: str, name: str, limit: int, accept: str = "") -> Path:
    """Download base + path to tmp/<name> in the data dir; we choose the name."""
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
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
    path = _get(base, api, f"nal-dor-{kind.lower()}.json", MAX_LISTING_BYTES, JSON)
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


def _portal(base: str) -> dict[int, RollFile]:
    """Return each county's Final file of the latest year, else its Preliminary one."""
    folders = {}
    for entry in _listing(base, NAL, "Folders"):
        if match := _YEAR.fullmatch(entry["Name"]):
            folders[entry["Name"]] = int(match["year"])
    if not folders:
        raise ValueError("the NAL folder lists no year folder like 2026F or 2026P")
    year = max(folders.values())
    found: dict[int, RollFile] = {}
    for folder in [f for f in (f"{year}P", f"{year}F") if f in folders]:  # Final wins
        for entry in _listing(base, f"{NAL}/{folder}", "Files"):
            match = _FILE.fullmatch(entry["Name"])
            co_no = match and _county(match["name"], match["no"])
            if not match or not co_no or int(match["year"]) != year:
                _warn(f"skipping {entry['Name']!r}: not a county NAL file of {year}")
                continue
            stamp = dt.datetime.fromisoformat(entry["TimeLastModified"]).date()
            roll, url = match["roll"].lower(), entry["ServerRelativeUrl"]
            found[co_no] = RollFile(co_no, roll, url, stamp)
    return found


@contextmanager
def _open_csv(path: Path) -> Iterator[IO[bytes]]:
    """Open the CSV itself, or the one CSV inside a zip, without unpacking to disk."""
    if path.suffix.lower() != ".zip":
        with path.open("rb") as raw:
            yield raw
        return
    csvs = [
        n
        for n in dl.check_zip(path, file_cap(MAX_CSV_BYTES))
        if n.lower().endswith(".csv")
    ]
    if len(csvs) != 1:
        raise DownloadError(f"{path.name} holds {len(csvs)} CSV files, not one")
    with zipfile.ZipFile(path) as archive, archive.open(csvs[0]) as raw:
        yield raw


def _first_co_no(path: Path) -> int | None:
    """Return the CO_NO of the first data row of an incoming file, or None."""
    with _open_csv(path) as raw:
        rows = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"))
        header, first = next(rows, []), next(rows, [])
    value = dict(zip(header, first, strict=False)).get("CO_NO", "").strip()
    return int(value) if value.isdigit() else None


def _number(table: pa.Table, column: str, label: str) -> pa.Array:
    """Return a text column as int64; blank text becomes null."""
    text = pc.fill_null(pc.utf8_trim_whitespace(table[column]), "")
    try:
        return pc.cast(pc.if_else(pc.equal(text, ""), None, text), pa.int64())
    except pa.ArrowInvalid as exc:
        raise ValueError(f"{label}: {column} is not a whole number: {exc}") from exc


def _attributes(path: Path, co_no: int, roll: str | None) -> pa.Table:
    """Read one county's NAL file as text (empty is null), cast numbers, return it."""
    label = f"{path.name} (CO_NO {co_no})"
    options = pcsv.ConvertOptions(
        include_columns=SOURCE,
        column_types=dict.fromkeys(SOURCE, pa.string()),
        null_values=[""],
        strings_can_be_null=True,
    )
    with _open_csv(path) as raw:
        try:
            table = pcsv.read_csv(raw, convert_options=options)
        except (pa.ArrowInvalid, KeyError) as exc:
            raise ValueError(f"{label} is not a readable NAL file: {exc}") from exc
    numbers = set(_number(table, "CO_NO", label).to_pylist())
    if numbers != {co_no}:
        raise ValueError(f"{label} holds CO_NO {sorted(map(str, numbers))}")
    exempt = _number(table, "EXMPT_01", label)
    out = {
        "co_no": pa.array([co_no] * table.num_rows, pa.int16()),
        "roll": pa.array([roll] * table.num_rows, pa.string()),
        "homestead": pc.fill_null(pc.greater(exempt, 0), False),
    }
    for name in [f for f in FIELDS if f not in out]:
        upper = name.upper()
        out[name] = _number(table, upper, label) if name in NUMBERS else table[upper]
    return pa.table({name: out[name] for name in FIELDS})


def _incoming(root: Path, wanted: set[int]) -> dict[int, Path]:
    """Return incoming/nal-dor CSV or zip files by the CO_NO of their first row."""
    folder = safe_child(root, INCOMING)
    found: dict[int, Path] = {}
    files = sorted(folder.glob("*.csv")) + sorted(folder.glob("*.zip"))
    for path in files if folder.is_dir() else []:
        try:
            co_no = _first_co_no(path)
        except (DownloadError, OSError, csv.Error) as exc:
            _warn(f"skipping {path.name} in {folder}: {exc}")
            continue
        if co_no in wanted and co_no not in found:
            found[co_no] = path
    return found


def _roll_of(name: str) -> str | None:
    """Return final or preliminary from a file name like NAL11P202601.csv, or None."""
    if (match := _ROLL.search(name)) is None:
        return None
    return "final" if (match[1] or match[2])[0] in "Ff" else "preliminary"


def _steps(missing: list[int], root: Path) -> str:
    """Return the manual steps for the counties that neither source had."""
    names = ", ".join(f"{n} {COUNTY_NAME[n]}" for n in missing)
    return f"""no NAL roll file found for {names}.
  1. Open {PORTAL}
     and download the county zip from the latest year folder (Final, else Preliminary).
  2. Put the zip (or the CSV inside it) in {root / INCOMING}
  3. Run b2p data fetch nal-dor again."""


def _keep_old(out_dir: Path, root: Path, missing: list[int]) -> list[int]:
    """Copy the earlier good partition of each missing county so it is not lost."""
    folder = layer_dir("nal-dor", root)
    old = {n: folder / f"co_no={n:02d}" / "part.parquet" for n in missing}
    kept = [n for n, path in old.items() if path.is_file()]
    for n in kept:
        (out_dir / old[n].parent.name).mkdir()
        shutil.copyfile(old[n], out_dir / old[n].parent.name / "part.parquet")
    return kept


def _write(out_dir: Path, table: pa.Table, co_no: int) -> None:
    part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
    part.parent.mkdir()
    pq.write_table(table, part, compression="zstd")
    _warn(f"CO_NO {co_no}, {table.num_rows:,} parcels")


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means all 67."""
    wanted = list(ALL_COUNTIES) if counties is None else sorted(set(counties))
    if any(type(n) is not int or n not in ALL_COUNTIES for n in wanted):
        raise ValueError(f"DOR county numbers run from 11 to 77, not {wanted}")
    base = os.environ.get("B2P_NAL_BASE_URL", "").strip().rstrip("/") or DEFAULT_BASE
    root = data_dir()
    try:
        portal = _portal(base)
    except (DownloadError, ValueError, KeyError, TypeError, AttributeError) as exc:
        _warn(f"the DOR portal listing failed ({exc}); trying {root / INCOMING}")
        portal = {}
    dates = []
    for co_no, item in [(n, portal[n]) for n in wanted if n in portal]:
        name = f"nal-dor-{co_no:02d}.zip"
        path = _get(base, quote(item.url_path), name, file_cap(MAX_ZIP_BYTES))
        try:
            _write(out_dir, _attributes(path, co_no, item.roll), co_no)
        finally:
            path.unlink(missing_ok=True)
        dates.append(item.modified)
    left = {n for n in wanted if n not in portal}
    for co_no, path in sorted(_incoming(root, left).items()):
        _write(out_dir, _attributes(path, co_no, _roll_of(path.name)), co_no)
        dates.append(dt.date.fromtimestamp(path.stat().st_mtime))
        left.discard(co_no)
    if not dates:
        raise dl.ManualStepsNeeded(_steps(sorted(left), root))
    if left:
        _warn(_steps(sorted(left), root))
        kept = _keep_old(out_dir, root, sorted(left))
        if kept:
            _warn(f"kept the earlier data of CO_NO {', '.join(map(str, kept))}")
    return dl.snapshot_of(out_dir, max(dates))
