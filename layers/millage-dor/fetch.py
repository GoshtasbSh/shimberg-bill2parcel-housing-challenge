"""This script fetches Florida DOR 2025 millage: the 67 county totals and, for the
requested counties, each taxing authority code's parts from its TACD PDF or workbook
(read by pdf_text.py, pdf_columns.py and xlsx_cells.py next to it). Every row must add
up; it writes one millage-dor.parquet and deletes the downloads. Session 03 made it.
Session V03 made it read the earlier file from the folder datalock.layer_dir names.
"""

import datetime as dt
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p.datalock import layer_dir
from b2p.download import (
    Downloaded,
    DownloadError,
    download,
    is_loopback_url,
    safe_child,
    snapshot_of,
    source_date,
)
from b2p.fetch_scope import statewide
from b2p.manifests import Snapshot
from b2p.registry import data_dir

DEFAULT_BASE = "https://floridarevenue.com"
TAX_YEAR = 2025
PORTAL = "/property/dataportal/Documents/PTO Data Portal"
COUNTY_FILE = f"{PORTAL}/Databook Historical Data/{TAX_YEAR}DataBookFiles"
COUNTY_FILE += "/millage_taxes_levied.xlsx"
TACD = f"{PORTAL}/TACD History/{TAX_YEAR} Taxing Authority Code Descriptions"
API = "/property/dataportal/_api/web/GetFolderByServerRelativeUrl('{}')/Files"
JSON = "application/json;odata=nometadata"
MAX_BYTES = 5_000_000  # largest 2025 TACD file was 1,533,987 bytes (2026-10-04)
# Chosen, above every real workbook: the county file unpacked to 207,833 bytes and the
# 2025 TACD workbooks to at most 5,842,738 ('Orange County City', 2026-10-05).
MAX_UNZIPPED_BYTES = 20_000_000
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
        ("component_names", pa.list_(pa.string())),
        ("source_file", pa.string()),
    ]
)


def _helper(name: str) -> Any:
    """Load a helper file next to this one; layers are not packages, so load by path."""
    spec = importlib.util.spec_from_file_location(
        f"b2p_millage_{name}", Path(__file__).resolve().with_name(f"{name}.py")
    )
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


_PDF, _COLUMNS, _XLSX = (_helper(n) for n in ("pdf_text", "pdf_columns", "xlsx_cells"))
_number = _XLSX.number


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


_BY_NAME = {_key(n): co for co, n in COUNTY_NAME.items()} | {"dade": 23}


def _warn(text: str) -> None:
    print(f"millage-dor: {text}", file=sys.stderr)


def _get(base: str, path: str, name: str, accept: str = "") -> Downloaded:
    """Download base + quoted path to tmp/<name> (its Last-Modified is not checked)."""
    root = data_dir()
    dest = safe_child(root, f"tmp/{name}")
    dest.with_name(dest.name + ".part").unlink(missing_ok=True)  # no stale resume
    local = is_loopback_url(base)  # test servers only
    url = base + quote(path, safe="/'()")
    return download(url, dest, root=root, max_bytes=MAX_BYTES, allow_local_http=local,
                    accept=accept)  # fmt: skip


def _dated(base: str, path: str, name: str) -> tuple[Path, dt.date]:
    """Return a source file downloaded by _get and its server Last-Modified date;
    delete it and refuse when the server sent none."""
    got = _get(base, path, name)
    try:
        return got.path, source_date(got, Path(path).name)
    except ValueError:
        got.path.unlink(missing_ok=True)
        raise


def _read_sheet(path: Path, title: str | None, rows: int, cols: int) -> list[Any]:
    return _XLSX.read_sheet(path, title, rows, cols, MAX_UNZIPPED_BYTES)  # type: ignore[no-any-return]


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


def _tacd_row(
    code: str, name: str, total: float, parts: list[float], names: list[str]
) -> dict[str, Any]:
    """Return one tacd row; a numeric code is zero padded to 4 characters."""
    for value in [*parts, total]:  # the PDF numbers get the same sign and cap checks
        _number(value, f"TACD code {code}")
    _adds_up(list(parts), total, f"TACD code {code}")
    padded = code.zfill(4) if code.isdigit() else code
    row = {"kind": "tacd", "tax_auth_cd": padded, "name": name.strip()}
    return row | {"total_millage": total, "components": parts, "component_names": names}


def _tacd_pdf(path: Path, co_no: int) -> list[dict[str, Any]]:
    """Read a TACD PDF in the Alachua layout; refuse another county or an odd line."""
    title, roll, lines = _COLUMNS.read_pages(_PDF.pages_of(path), path.name)
    county = COUNTY_NAME[co_no].upper()
    if not title or _BY_NAME.get(_key(title)) != co_no:
        raise ValueError(f"{path.name} does not describe {county} COUNTY")
    if roll != TAX_YEAR:
        raise ValueError(f"{path.name} is not the {TAX_YEAR} tax roll")
    rows = []
    for code, count, name, numbers, names in lines:
        row = _tacd_row(code, name, numbers[-1], numbers[:-1], names)
        rows.append(row | {"parcel_count": count})
    return rows


def _tacd_xlsx(path: Path) -> list[dict[str, Any]]:
    """Read a TACD workbook in the 2025 Lee layout (District Code, Name, Millage)."""
    lines = _read_sheet(path, None, MAX_TACD_ROWS, MAX_TACD_COLUMNS)
    if len(lines) > MAX_TACD_ROWS:
        raise ValueError(f"{path.name} has more than {MAX_TACD_ROWS} rows")
    return [_tacd_row(*row) for row in _XLSX.lee_rows(lines, path.name)]


def _tacd_files(base: str) -> dict[int, str]:
    """Return the TACD file name of each county listed in the year's folder."""
    path = _get(base, API.format(TACD), "millage-dor-files.json", JSON).path
    try:
        entries = json.loads(path.read_bytes())["value"]
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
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
    path, date = _dated(
        base, f"{TACD}/{name}", f"millage-dor-{co_no}{Path(name).suffix}"
    )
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
    old = layer_dir("millage-dor", data_dir()) / "millage-dor.parquet"
    try:
        table = pq.read_table(old) if old.is_file() else None
        for field in SCHEMA if table is not None else []:
            if field.name not in table.column_names:  # a file from an older fetch
                table = table.append_column(field, pa.nulls(len(table), field.type))
        table = table.select(SCHEMA.names).cast(SCHEMA) if table is not None else None
    except (pa.ArrowInvalid, ValueError, KeyError, OSError) as exc:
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
    if urlsplit(base).hostname != urlsplit(DEFAULT_BASE).hostname:
        _warn(f"B2P_MILLAGE_DOR_BASE_URL is {base}, not floridarevenue.com")
    path, date = _dated(base, COUNTY_FILE, "millage-dor-counties.xlsx")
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
            # on the Mac (Alachua) a TACD file that cannot be read stops the fetch;
            # on the statewide server (B2P_STATEWIDE=1) a county whose TACD file has
            # another layout keeps its county row, as a statewide fetch always did
            # (team lead 2026-12-02); parcels_view then reads millage_source 'county'
            if counties is not None and not statewide():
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
    tacd = sum(r["kind"] == "tacd" for r in rows)
    _warn(f"{table.num_rows} rows, {tacd} of them TACD")
    return snapshot_of(out_dir, max(dates))
