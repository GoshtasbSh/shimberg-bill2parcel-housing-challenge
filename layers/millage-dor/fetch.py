"""This script fetches Florida DOR millage: county totals and per authority code rates.

It reads the 2025 Data Book millage workbook (67 counties) and, for the requested
counties, the 2025 TACD file (PDF or xlsx), checks that every row adds up, writes one
statewide millage-dor.parquet and deletes the downloads. Session 03 made it.
"""

import datetime as dt
import importlib.util
import json
import math
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import openpyxl
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.download import DownloadError, check_zip, download, safe_child, snapshot_of
from b2p.manifests import Snapshot
from b2p.registry import data_dir
from openpyxl.utils.exceptions import InvalidFileException

DEFAULT_BASE = "https://floridarevenue.com"
TAX_YEAR = 2025
PORTAL = "/property/dataportal/Documents/PTO Data Portal"
COUNTY_FILE = f"{PORTAL}/Databook Historical Data/{TAX_YEAR}DataBookFiles"
COUNTY_FILE += "/millage_taxes_levied.xlsx"
TACD = f"{PORTAL}/TACD History/{TAX_YEAR} Taxing Authority Code Descriptions"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/Files"
JSON = "application/json;odata=nometadata"
MAX_BYTES = 5_000_000  # largest 2025 TACD file was 1,533,987 bytes (2026-10-04)
MAX_UNZIPPED_BYTES = 50_000_000
# Chosen limits, far above the real 2025 Lee TACD sheet (A1:CK110, 2026-10-04).
MAX_TACD_ROWS, MAX_TACD_COLUMNS = 5_000, 200
MAX_COUNTY_ROWS = 200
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
# The 'Millage Rates' header (row 4) of the 2025 workbook, opened 2026-10-04, and the
# column each becomes: cw_ = County-Wide Levies, ltcw_ = Less Than County-Wide Levies.
HEADER = [
    ("County Government Operating", "cw_county_operating"),
    ("County Government Debt Service", "cw_county_debt_service"),
    ("County Government Dependent Special District", "cw_county_dependent_district"),
    ("School Board Operating", "cw_school_operating"),
    ("School Board Debt Service", "cw_school_debt_service"),
    ("Independent Special Districts", "cw_independent_districts"),
    ("Sub Total (County Wide Millage)", "cw_subtotal"),
    ("County Government Operating", "ltcw_county_operating"),
    ("County Government Dependent Special District", "ltcw_county_dependent_district"),
    ("Independent Special Districts", "ltcw_independent_districts"),
    ("MSTU", "ltcw_mstu"),
    ("Municipal", "ltcw_municipal"),
    ("Sub Total (Aggregate Millage)", "ltcw_subtotal"),
    ("Total Millage Rate", "total_millage"),
]
PARTS = [column for _, column in HEADER]
SCHEMA = pa.schema(
    [
        ("kind", pa.string()),
        ("co_no", pa.int16()),
        ("county", pa.string()),
        ("tax_year", pa.int16()),
        ("tax_auth_cd", pa.string()),
        ("name", pa.string()),
        ("parcel_count", pa.int64()),
        ("total_millage", pa.float64()),
        *[(p, pa.float64()) for p in PARTS if p != "total_millage"],
        ("components", pa.list_(pa.float64())),
        ("source_file", pa.string()),
    ]
)
LEE_HEADER = ["District Code", "District Name", "Millage"]  # 2025 Lee TACD workbook


# The TACD PDF reader sits next to this file; layers are not packages, so load by path.
_SPEC = importlib.util.spec_from_file_location(
    "b2p_millage_pdf_text", Path(__file__).resolve().with_name("pdf_text.py")
)
_PDF: Any = importlib.util.module_from_spec(_SPEC)  # type: ignore[arg-type]
_SPEC.loader.exec_module(_PDF)  # type: ignore[union-attr]


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


_BY_NAME = {_key(n): co for co, n in COUNTY_NAME.items()} | {"dade": 23}


def _warn(text: str) -> None:
    print(f"millage-dor: {text}", file=sys.stderr)


def _get(base: str, path: str, name: str, accept: str = "") -> tuple[Path, dt.date]:
    """Download base + quoted path to tmp/<name>; return the file and its date."""
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    local = urlsplit(base).hostname in {"127.0.0.1", "localhost"}  # test servers only
    url = base + quote(path, safe="/'()")
    got = download(url, dest, root=root, max_bytes=MAX_BYTES, allow_local_http=local,
                   accept=accept)  # fmt: skip
    return got.path, got.last_modified or dt.date.today()


def _read_sheet(path: Path, title: str | None, rows: int, cols: int) -> list[Any]:
    """Return up to rows + 1 rows of cols cells of a sheet (None: the first), read
    lazily so a sparse wide sheet stays small; ValueError when unreadable."""
    try:
        check_zip(path, MAX_UNZIPPED_BYTES)
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except (DownloadError, InvalidFileException, zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"{path.name} is not a readable xlsx workbook: {exc}") from exc
    try:
        sheets = [s for s in book.worksheets if title in (None, s.title)]
        if not sheets:
            raise ValueError(f"{path.name} has no {title!r} sheet")
        cells = sheets[0].iter_rows(max_row=rows + 1, max_col=cols, values_only=True)
        return [tuple(line) for line in cells]
    finally:
        book.close()


def _number(value: object, where: str) -> float | None:
    """Return a cell as a float, blank as None; raise on text."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where}: {value!r} is not a millage number")
    if not math.isfinite(value):
        raise ValueError(f"{where}: {value!r} is not a finite millage number")
    return float(value)


def _adds_up(parts: list[float | None], total: float | None, where: str) -> None:
    if total is None or round(sum(p for p in parts if p is not None), 4) != total:
        raise ValueError(f"{where} does not add up: {parts} against {total}")


def _county_rows(path: Path) -> list[dict[str, Any]]:
    """Return the 67 county rows of the 'Millage Rates' sheet, checked to add up."""
    sheet = _read_sheet(path, "Millage Rates", MAX_COUNTY_ROWS, 15)
    lines = [*sheet, (), (), (), ()]
    header = [" ".join(str(c or "").split()) for c in lines[3][:15]]
    want = ["County", *(label for label, _ in HEADER)]
    if lines[1][:1] != (TAX_YEAR,) or header != want:
        raise ValueError(f"{path.name}: the year or header changed; expected {want}")
    rows = []
    for line in lines[4:]:
        if not isinstance(line[0], str) or not line[0].strip():
            break
        name = re.sub(r"\d+$", "", line[0].strip())
        co_no = _BY_NAME.get(_key(name))
        if co_no is None:
            raise ValueError(f"{path.name}: unknown county {line[0]!r}")
        values = [_number(v, f"{name} millage") for v in line[1:15]]
        row = dict(zip(PARTS, values, strict=True))
        _adds_up(values[0:6], row["cw_subtotal"], f"{name} county-wide millage")
        _adds_up(values[7:12], row["ltcw_subtotal"], f"{name} lower millage")
        _adds_up([values[6], values[12]], row["total_millage"], f"{name} total")
        rows.append(row | {"kind": "county", "co_no": co_no, "name": name})
    if sorted(r["co_no"] for r in rows) != list(ALL_COUNTIES):
        raise ValueError(f"{path.name} holds {len(rows)} rows, not the 67 counties")
    return rows


def _tacd_row(code: str, name: str, total: float, parts: list[float]) -> dict[str, Any]:
    """Return one tacd row; a numeric code is zero padded to 4 characters."""
    _adds_up(list(parts), total, f"TACD code {code}")
    padded = code.zfill(4) if code.isdigit() else code
    row = {"kind": "tacd", "tax_auth_cd": padded, "name": name.strip()}
    return row | {"total_millage": total, "components": parts}


def _tacd_pdf(path: Path, co_no: int) -> list[dict[str, Any]]:
    """Read a TACD PDF in the Alachua layout; refuse another county or an odd line."""
    title, roll, lines = _PDF.read(path)
    county = COUNTY_NAME[co_no].upper()
    if not title or _BY_NAME.get(_key(title)) != co_no:
        raise ValueError(f"{path.name} does not describe {county} COUNTY")
    if roll != TAX_YEAR:
        raise ValueError(f"{path.name} is not the {TAX_YEAR} tax roll")
    rows = []
    for code, count, name, numbers in lines:
        row = _tacd_row(code, name, numbers[-1], numbers[:-1])
        rows.append(row | {"parcel_count": count})
    return rows


def _tacd_xlsx(path: Path) -> list[dict[str, Any]]:
    """Read a TACD workbook in the 2025 Lee layout (District Code, Name, Millage)."""
    lines = _read_sheet(path, None, MAX_TACD_ROWS, MAX_TACD_COLUMNS) or [()]
    if len(lines) > MAX_TACD_ROWS:
        raise ValueError(f"{path.name} has more than {MAX_TACD_ROWS} rows")
    if [str(c).strip() for c in lines[0][:3]] != LEE_HEADER:
        raise ValueError(f"{path.name}: TACD workbook layout not recognized")
    rows = []
    for line in lines[1:]:
        if line[0] is None or not str(line[0]).strip():
            continue
        where = f"{path.name} code {line[0]}"
        total = _number(line[2], where)
        parts = [n for v in line[3:] if (n := _number(v, where)) is not None]
        if total is None:
            raise ValueError(f"{where}: no millage")
        rows.append(_tacd_row(str(line[0]).strip(), str(line[1] or ""), total, parts))
    return rows


def _tacd_files(base: str) -> dict[int, str]:
    """Return the TACD file name of each county listed in the year's folder."""
    path, _ = _get(base, API.format(TACD), "millage-dor-files.json", JSON)
    try:
        entries = json.loads(path.read_bytes())["value"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"the TACD folder listing is not readable: {exc}") from exc
    finally:
        path.unlink(missing_ok=True)
    found: dict[int, str] = {}
    pattern = re.compile(rf"{TAX_YEAR} (.+?) TACD\.(pdf|xlsx|xls)", re.IGNORECASE)
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError("the TACD folder listing is not a list of file entries")
    for entry in entries:
        name = str(entry.get("Name", ""))
        if str(entry.get("ServerRelativeUrl", "")) != f"{TACD}/{name}" or "/" in name:
            _warn(f"refusing listing entry {name!r}: not in the TACD folder")
        elif (m := pattern.fullmatch(name)) and (co := _BY_NAME.get(_key(m[1]))):
            found[co] = name
    return found


def _tacd(
    base: str, co_no: int, name: str | None
) -> tuple[list[dict[str, Any]], dt.date]:
    """Download and read one county's TACD file, then delete it."""
    if name is None:
        raise ValueError(f"no TACD file for {co_no} {COUNTY_NAME[co_no]} in {TACD}")
    if name.lower().endswith(".xls"):
        raise ValueError(f"{name}: the old .xls format is not read; convert it by hand")
    path, date = _get(base, f"{TACD}/{name}", f"millage-dor-{co_no}{Path(name).suffix}")
    try:
        pdf = name.lower().endswith(".pdf")
        rows = _tacd_pdf(path, co_no) if pdf else _tacd_xlsx(path)
    finally:
        path.unlink(missing_ok=True)
    if not rows:
        raise ValueError(f"{name} lists no taxing authority code")
    if len({r["tax_auth_cd"] for r in rows}) != len(rows):
        raise ValueError(f"{name} lists a taxing authority code twice")
    return [r | {"co_no": co_no, "source_file": name} for r in rows], date


def _earlier(skip: set[int]) -> list[dict[str, Any]]:
    """Return the tacd rows of other counties from the earlier fetch, if readable."""
    old = data_dir() / "millage-dor" / "millage-dor.parquet"
    try:
        table = pq.read_table(old).cast(SCHEMA) if old.is_file() else None
    except (pa.ArrowInvalid, ValueError, OSError) as exc:
        _warn(f"not keeping earlier TACD rows ({exc})")
        return []
    rows = table.to_pylist() if table is not None else []
    return [r for r in rows if r["kind"] == "tacd" and r["co_no"] not in skip]


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/millage-dor.parquet; TACD rows for counties (None means all 67)."""
    wanted = list(ALL_COUNTIES) if counties is None else sorted(set(counties))
    if any(type(n) is not int or n not in ALL_COUNTIES for n in wanted):
        raise ValueError(f"DOR county numbers run from 11 to 77, not {wanted}")
    base = os.environ.get("B2P_MILLAGE_DOR_BASE_URL", "").strip().rstrip("/")
    base = base or DEFAULT_BASE
    path, date = _get(base, COUNTY_FILE, "millage-dor-counties.xlsx")
    try:
        rows = _county_rows(path)
    finally:
        path.unlink(missing_ok=True)
    source = COUNTY_FILE.rsplit("/", 1)[1]
    rows = [r | {"source_file": source} for r in rows]
    dates, files = [date], _tacd_files(base)
    for co_no in wanted:
        try:
            found, when = _tacd(base, co_no, files.get(co_no))
        except (ValueError, DownloadError) as exc:
            if counties is not None:
                raise
            _warn(f"{co_no} {COUNTY_NAME[co_no]} uses its county row: {exc}")
            continue
        rows += found
        dates.append(when)
    rows += _earlier(set(wanted)) if counties is not None else []
    rows = [
        {"tax_year": TAX_YEAR} | r | {"county": COUNTY_NAME[r["co_no"]]} for r in rows
    ]
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, out_dir / "millage-dor.parquet", compression="zstd")
    _warn(
        f"{table.num_rows} rows, {sum(r['kind'] == 'tacd' for r in rows)} of them TACD"
    )
    return snapshot_of(out_dir, max(dates))
