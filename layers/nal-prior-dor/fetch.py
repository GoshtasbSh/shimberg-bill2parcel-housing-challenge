"""This script fetches one prior-year Florida DOR NAL roll, 2023F, for Alachua only:
it downloads the statewide 2023F.zip once from the portal's Public Records staging
folder and keeps the Alachua (CO_NO 11) CSV rows. Session V15 made it under the team
lead's written OK of 2026-11-09 (STATUS Decisions "V15 prior NAL": one statewide
download, this one file); b2p data fetch nal-prior-dor --counties 11 runs it.

The zip is checked (b2p.zip_guard) and the Alachua member is read straight from it,
so no other county's file is ever unpacked to disk; the zip is deleted as soon as the
Alachua rows are read. Only the columns the backtest needs are read, so owner and
fiduciary names and addresses never leave the zip (D-2.3). The catalogue (b2p.vintage,
kind nal-roll) records the URL, the raw zip sha256 and bytes, the as-of (the zip
member date of the Alachua CSV, the earliest date the file itself gives) and the HTTP
Last-Modified, so the registry writes one data.lock row for the vintage object.

Step 2 session A (team lead 2026-11-28): on the statewide server (B2P_STATEWIDE=1,
b2p.fetch_scope) the same zip is read once for every county asked, each county's CSV
member to its own partition; B2P_NAL_PRIOR_VINTAGES (server only) names more vintages,
whose listed size is recorded rather than pinned (the statewide run's written approval
covers them, TL-6). Off the server only Alachua 2023F is fetched, as before.
"""

import datetime as dt
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.csv as pcsv  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import dor_portal as portal
from b2p.download import DownloadError, check_zip, snapshot_of
from b2p.fetch_scope import county_name, fetch_counties, statewide
from b2p.io import atomic_path
from b2p.manifests import Snapshot
from b2p.vintage import (
    PRIOR_NAL,
    Catalogue,
    SkippedVintage,
    VintageInput,
    locked_sha,
    with_catalogue,
)

LAYER = PRIOR_NAL
# DOR moved the staging folder from ~NAL-Temp (404 when re-read 2026-11-28) to
# ~NAL-Temp2, which lists every year 2002F to 2026S.
FOLDER = f"{portal.ROOT}/~Public Records/~NAL-Temp2/NAL"
# DOR moved it again to ~NAL-Temp3 and re-posted 2023F.zip (872,657,375 bytes) on
# 2026-12-02 (listing read that day). When FOLDER lists no such zip, the newest
# ~NAL-Temp<n>/NAL folder that does is used instead, and the URL in data.lock says
# which one was read.
PUBLIC = f"{portal.ROOT}/~Public Records"
_TEMP = re.compile(r"~NAL-Temp(\d*)")
# Team lead written OK, 2026-11-09: this one vintage only (other years wait for the
# statewide server, A3). The listing gave 872,655,425 bytes on 2026-11-09; the cap is
# raised for this one fetch only, and a listed size other than that is refused.
VINTAGES = ("2023F",)
# Team lead OK 2026-11-28 ("Yes, accept it"): DOR re-posted 2023F.zip on 2026-11-14
# (Alachua member dated 2026-11-14, 106,745 rows, one more parcel), so the approved size
# is the re-post's 872,657,414 bytes. The 2026-11-09 file (872,655,425 bytes) is
# superseded: a lock row holding its sha256 is replaced once by the re-post's row;
# any other locked sha256 still refuses changed bytes.
LISTED_BYTES = {"2023F": 872_657_414}
SUPERSEDED_SHA256 = {
    "2023F": "8b2501ee1498cd693acf466a2ad0959857dcfd3d749ce71d7f465d3a0b0e9bba",
}
CAP = 900_000_000
SERVER_CAP = 3_000_000_000  # chosen: a statewide roll zip on the server (2023F 873 MB)
MAX_UNZIPPED = 20_000_000_000  # chosen: 67 county CSVs, Alachua's 52 MB, Broward 353 MB
ALACHUA, FIPS = 11, "12001"
# The columns read (the 2023 layout has EXEMPTIONS "code;value" pairs, no EXMPT_01);
# OWN_*, FIDU_*, S_LEGAL and the addresses are never read (D-2.3).
SOURCE = (
    "CO_NO", "PARCEL_ID", "ASMNT_YR", "DOR_UC", "JV", "LND_VAL", "LND_SQFOOT",
    "TOT_LVG_AREA", "ACT_YR_BLT", "EFF_YR_BLT", "NO_RES_UNTS", "NO_BULDNG",
    "TAX_AUTH_CD", "JV_HMSTD", "EXEMPTIONS",
)  # fmt: skip
NUMBERS = (
    "CO_NO", "ASMNT_YR", "JV", "LND_VAL", "LND_SQFOOT", "TOT_LVG_AREA", "ACT_YR_BLT",
    "EFF_YR_BLT", "NO_RES_UNTS", "NO_BULDNG", "JV_HMSTD",
)  # fmt: skip
SCHEMA = pa.schema(
    [
        ("co_no", pa.int16()), ("vintage", pa.string()), ("parcel_id", pa.string()),
        ("asmnt_yr", pa.int64()), ("roll", pa.string()), ("dor_uc", pa.string()),
        ("jv", pa.int64()), ("lnd_val", pa.int64()), ("lnd_sqfoot", pa.int64()),
        ("tot_lvg_area", pa.int64()), ("act_yr_blt", pa.int64()),
        ("eff_yr_blt", pa.int64()), ("no_res_unts", pa.int64()),
        ("no_buldng", pa.int64()), ("homestead", pa.bool_()),
        ("tax_auth_cd", pa.string()), ("jv_hmstd", pa.int64()),
        ("exemptions", pa.string()),
    ]
)  # fmt: skip
# homestead: an EXEMPTIONS pair with code 01 (the homestead exemption, first $25,000,
# s. 196.031(1)(a), as EXMPT_01 in the 2026 layout) and a value above 0. EXEMPTIONS is
# "code;value;code;value..." (read from the 2023F Alachua rows, e.g. "01;25000;02;
# 25000"); the code is matched at a pair start only. estimate: the 2023 users guide is
# not opened. On the 2023F Alachua rows it gives 53,439 homesteads.
HOMESTEAD = r"^([0-9]+;[0-9]+;)*0?1;0*[1-9]"


def _warn(text: str) -> None:
    print(f"{LAYER}: {text}", file=sys.stderr)


def member_pattern(vintage: str, co_no: int = ALACHUA) -> re.Pattern[str]:
    """Return the name of a county's CSV in a statewide zip, as listed on 2026-11-09
    (2023F\\NAL_2023_11Alachua_F.csv); the folder part is optional. Another county is
    matched by its DOR number and any name spelling (NAL_2023_12<name>_F.csv), since
    the number is unique and the name spellings were not all read."""
    year, roll = vintage[:4], vintage[4:]
    name = "Alachua" if co_no == ALACHUA else r"[A-Za-z][A-Za-z .\-]*"
    return re.compile(
        rf"(?:{year}{roll}[\\/])?NAL_{year}_{co_no:02d}{name}_{roll}\.csv",
        re.IGNORECASE,
    )


def _number(table: pa.Table, column: str) -> pa.Array:
    text = pc.fill_null(pc.utf8_trim_whitespace(table[column]), "")
    try:
        return pc.cast(pc.if_else(pc.equal(text, ""), None, text), pa.int64())
    except pa.ArrowInvalid as exc:
        raise ValueError(f"{LAYER}: {column} is not a whole number: {exc}") from exc


def alachua_rows(path: Path, vintage: str) -> tuple[pa.Table, zipfile.ZipInfo]:
    """Return the Alachua rows of a checked statewide NAL zip and its CSV member; the
    member is read from the zip, never unpacked to disk."""
    return county_rows(path, vintage, ALACHUA, check_zip(path, MAX_UNZIPPED))


def county_rows(
    path: Path, vintage: str, co_no: int, names: list[str]
) -> tuple[pa.Table, zipfile.ZipInfo]:
    """Return one county's rows of a checked statewide NAL zip (names: its checked
    member list) and its CSV member, read from the zip, never unpacked to disk."""
    want = member_pattern(vintage, co_no)
    who = "Alachua" if co_no == ALACHUA else county_name(co_no)
    hits = [n for n in names if want.fullmatch(n)]
    if len(hits) != 1:
        raise DownloadError(f"{path.name}: {len(hits)} {who} CSV members, not one")
    options = pcsv.ConvertOptions(
        include_columns=list(SOURCE),
        column_types=dict.fromkeys(SOURCE, pa.string()),
        null_values=[""],
        strings_can_be_null=True,
    )
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(hits[0])
        with archive.open(info) as raw:
            table = pcsv.read_csv(
                raw,
                read_options=pcsv.ReadOptions(encoding="latin-1"),
                convert_options=options,
            )
    numbers = {c: _number(table, c) for c in NUMBERS}
    if set(numbers["CO_NO"].to_pylist()) != {co_no}:
        raise ValueError(f"{hits[0]}: CO_NO is not {co_no} on every row")
    exempt = pc.fill_null(table["EXEMPTIONS"], "")
    n = table.num_rows
    out = {
        "co_no": pa.array([co_no] * n, pa.int16()),
        "vintage": pa.array([vintage] * n, pa.string()),
        "parcel_id": table["PARCEL_ID"],
        "roll": pa.array(["final" if vintage.endswith("F") else "other"] * n),
        "dor_uc": table["DOR_UC"],
        "homestead": pc.match_substring_regex(exempt, HOMESTEAD),
        "tax_auth_cd": table["TAX_AUTH_CD"],
        "exemptions": table["EXEMPTIONS"],
    }
    for col in NUMBERS[1:]:
        out[col.lower()] = numbers[col]
    return pa.table({f.name: out[f.name] for f in SCHEMA}, schema=SCHEMA), info


def asof_of(info: zipfile.ZipInfo) -> dt.date:
    """Return the as-of of the vintage: the zip member date of the Alachua CSV."""
    return dt.datetime(*info.date_time).date()


def _check(counties: list[int] | None) -> list[int]:
    try:
        return fetch_counties(LAYER, counties)
    except ValueError as exc:
        raise ValueError(
            f"{exc}; the statewide zip is read once for its Alachua rows under the "
            "team lead's OK of 2026-11-09"
        ) from exc


def vintages() -> tuple[str, ...]:
    """The vintages to fetch: 2023F, plus B2P_NAL_PRIOR_VINTAGES (comma list such as
    2019F,2020F) on the statewide server only; refused off the server."""
    raw = os.environ.get("B2P_NAL_PRIOR_VINTAGES", "").strip()
    if not raw:
        return VINTAGES
    if not statewide():
        raise ValueError(
            "B2P_NAL_PRIOR_VINTAGES is for the statewide server (B2P_STATEWIDE=1); "
            "here only 2023F is approved (team lead 2026-11-09)"
        )
    picked = [v.strip().upper() for v in raw.split(",") if v.strip()]
    bad = [v for v in picked if not re.fullmatch(r"20[0-9]{2}F", v)]
    if bad:
        raise ValueError(f"B2P_NAL_PRIOR_VINTAGES: {bad} are not final rolls (2019F)")
    return tuple(sorted(set(VINTAGES) | set(picked)))


def _find(vintage: str) -> tuple[str, list[portal.Entry]]:
    """The folder that lists <vintage>.zip and its entries: FOLDER first, else the
    newest ~NAL-Temp<n>/NAL of the Public Records folder that lists it."""
    name = f"{vintage}.zip"
    hits = [e for e in portal.listing(FOLDER, "Files", LAYER) if e.name == name]
    if hits:
        return FOLDER, hits
    temps = []
    for e in portal.listing(PUBLIC, "Folders", LAYER):
        m = _TEMP.fullmatch(e.name)
        if m:
            temps.append((int(m.group(1) or 1), e.name))
    for _, temp in sorted(temps, reverse=True):
        folder = f"{PUBLIC}/{temp}/NAL"
        try:
            listed = portal.listing(folder, "Files", LAYER)
        except DownloadError:
            continue  # a temp folder without NAL/
        found = [e for e in listed if e.name == name]
        if found:
            return folder, found
    return FOLDER, []


def _reposted(iid: str, item: portal.Entry) -> bool:
    """True when the portal lists the file as changed after its data.lock row was
    written (DOR re-posts old rolls); the server then records the new bytes."""
    from b2p.datalock import current_rows, lock_path, read_lock

    row = current_rows(read_lock(lock_path())).get((iid, FIPS))
    if row is None or row.fetched_at is None:
        return False
    try:
        listed = dt.datetime.fromisoformat(item.modified.replace("Z", "+00:00"))
    except ValueError:
        return False
    return listed > row.fetched_at


def _download(item: portal.Entry, dest: str, cap: int, locked: str | None) -> Any:
    return portal.download(item, dest, cap, locked)


def _one(
    vintage: str, tmp: str, counties: list[int] | None = None
) -> dict[int, tuple[pa.Table, VintageInput]] | SkippedVintage:
    counties = counties or [ALACHUA]
    folder, hits = _find(vintage)
    if len(hits) != 1:
        return SkippedVintage(
            layer=LAYER, vintage=vintage, file="nal", url=None, bytes=None,
            reason=f"NOT FOUND: {len(hits)} {vintage}.zip entries in {folder}",
        )  # fmt: skip
    item = hits[0]
    url = portal.public_url(item.url_path)
    approved = LISTED_BYTES.get(vintage)
    if approved is None and not statewide():
        raise DownloadError(f"{vintage}.zip has no approved size here; refused")
    if approved is not None and item.size != approved:
        if not statewide():
            raise DownloadError(
                f"{vintage}.zip is listed at {item.size} bytes, not the "
                f"{approved:,} the team lead approved; refused"
            )
        # the statewide run's written approval covers a DOR re-post (team lead
        # 2026-12-02): its listed size is recorded, not pinned
        _warn(f"{vintage}.zip re-posted: listed {item.size} bytes, was {approved:,}")
        approved = None
    iid = f"{LAYER}-{vintage.lower()}"
    locked = locked_sha(iid)
    if locked == SUPERSEDED_SHA256.get(vintage):
        locked = None  # the superseded post; the re-post's sha256 is locked next
    if locked is not None and statewide() and _reposted(iid, item):
        _warn(f"{vintage}.zip was re-posted after data.lock was written; new sha256")
        locked = None
    dest = f"{tmp}/{vintage}.zip"
    if approved is not None:
        got = _download(item, dest, CAP, locked)
    else:  # a server vintage: its listed size is recorded, not pinned
        got = _download(item, dest, SERVER_CAP, locked)
    tables: dict[int, tuple[pa.Table, zipfile.ZipInfo]] = {}
    try:
        if got.bytes != item.size:
            raise DownloadError(f"{vintage}.zip: {got.bytes} bytes, listed {item.size}")
        names = check_zip(got.path, MAX_UNZIPPED)
        for co in counties:
            tables[co] = county_rows(got.path, vintage, co, names)
    finally:
        got.path.unlink(missing_ok=True)
    return {co: _entry(vintage, item, url, got, iid, co, *tables[co])
            for co in counties}  # fmt: skip


def _entry(
    vintage: str, item: portal.Entry, url: str, got: Any, iid: str, co: int,
    table: pa.Table, info: zipfile.ZipInfo,
) -> tuple[pa.Table, VintageInput]:  # fmt: skip
    """One county's catalogue entry of a vintage."""
    asof = asof_of(info)
    stamp = dt.datetime(*info.date_time).isoformat(sep=" ")
    evidence = (
        f"zip member {info.filename} dated {stamp} (used: the earliest date the file "
        f"gives); HTTP Last-Modified {portal.http_date(got) or 'none'}; portal "
        f"TimeLastModified {item.modified}; the DOR posting date of the 2023 Final "
        "roll before this re-post is NOT FOUND, so the as-of is not before 2024-01-01"
        if vintage == "2023F"
        else f"zip member {info.filename} dated {stamp} (used: the earliest date the "
        f"file gives); HTTP Last-Modified {portal.http_date(got) or 'none'}; portal "
        f"TimeLastModified {item.modified}; the DOR first posting date of the "
        f"{vintage[:4]} Final roll is NOT FOUND"
    )
    ids = int(pc.count_distinct(table["parcel_id"], mode="only_valid").as_py())
    who = "Alachua" if co == ALACHUA else county_name(co)
    _warn(
        f"{vintage}: {table.num_rows:,} {who} rows, {got.bytes:,} bytes, as-of {asof}"
    )
    entry = VintageInput(
        input_id=iid, layer=LAYER, kind="nal-roll", vintage=vintage,
        roll_year=int(vintage[:4]), file="nal", url=url, bytes=got.bytes,
        sha256=got.sha256, asof=asof, asof_evidence=evidence, rows=table.num_rows,
        distinct_ids=ids, portal_modified=item.modified,
        http_last_modified=portal.http_date(got),
        details={"member": info.filename, "member_bytes": info.file_size,
                 "columns_read": list(SOURCE), "homestead_rule": HOMESTEAD},
    )  # fmt: skip
    return table, entry


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=<n>/part.parquet with each county's rows of each vintage
    (Alachua 2023F only off the statewide server, b2p.fetch_scope)."""
    numbers = _check(counties)
    tables: dict[int, list[pa.Table]] = {co: [] for co in numbers}
    done: dict[int, list[VintageInput]] = {co: [] for co in numbers}
    skipped: list[SkippedVintage] = []
    for vintage in vintages():
        got = _one(vintage, LAYER, numbers)
        if isinstance(got, SkippedVintage):
            skipped.append(got)
            continue
        for co, (table, entry) in got.items():
            tables[co].append(table)
            done[co].append(entry)
    if not any(done.values()):
        raise DownloadError(f"no {LAYER} vintage was fetched: {skipped}")
    dates = []
    for co in numbers:
        schema = with_catalogue(SCHEMA, Catalogue(inputs=done[co], skipped=skipped))
        part = out_dir / f"co_no={co}" / "part.parquet"
        part.parent.mkdir(parents=True)
        with atomic_path(part) as dest:
            pq.write_table(pa.concat_tables(tables[co]).cast(schema), dest,
                           compression="zstd")  # fmt: skip
        dates += [v.asof for v in done[co] if isinstance(v.asof, dt.date)]
    return snapshot_of(out_dir, max(dates))
