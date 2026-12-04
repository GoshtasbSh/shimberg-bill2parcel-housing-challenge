"""This script fetches ACS 2020-2024 5-year median gross rents per county: by bedrooms
(table B25031) and by year structure built (table B25111), with margins of error, and
(V20-vac) the D-1.14 demand-ceiling inputs B25002, B25004, B26001 and B01003.

It reads only the county lines of the two nationwide table-based summary files with
HTTP Range requests (b2p.acs_summary; team lead rule A3, never the whole nation), turns
Census jam values into NULL with a reason, derives the new-build rent premium and writes
co_no=NN/part.parquet per county. Session V12 made it; b2p data fetch rents-acs runs it.

ACS suppresses the medians of small counties (jam -666666666). A requested county
with a NULL bedroom rent or new-build premium (team lead 2026-12-03) takes the median
of the other counties of its regional planning council that have the value (two or
more), else the median of every Florida county that has it, labelled estimate in
rent_reason or premium_reason (the premium's range is the min to max of those
values). Only then are the other county lines read (one range request each, never
the whole nation). A county with every value keeps its row unchanged.
"""

import math
import os
import statistics
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]
from b2p import states
from b2p.acs_summary import OPEN_ENDED, RangeStats, cell, read_lines
from b2p.download import snapshot_of
from b2p.manifests import Snapshot
from b2p.transport import is_loopback_url

DEFAULT_BASE = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/"
    "data/5YRData"
)
VINTAGE = "2020-2024"
# Table id, file name and cell count, from ACS20245YR_Table_Shells.txt (read
# 2026-11-07): B25031 "Median Gross Rent by Bedrooms" 001 Total, 002 No bedroom, 003 1
# bedroom, 004 2 bedrooms, 005 3 bedrooms, 006 4 bedrooms, 007 5 or more bedrooms;
# B25111 "Median Gross Rent by Year Structure Built" 001 Total, 002 Built 2020 or
# later, 003 to 011 the older bands down to Built 1939 or earlier.
# V20-vac (D-1.14, team lead approval 2026-11-22), same shells: B25002 "Occupancy
# Status" 001 Total, 002 Occupied, 003 Vacant; B25004 "Vacancy Status" 001 Total, 002
# For rent, 003 Rented, not occupied, 004 For sale only, 005 Sold, not occupied, 006
# For seasonal, recreational, or occasional use, 007 For migrant workers, 008 Other
# vacant; B26001 "Group Quarters Population" 001 Total; B01003 "Total Population"
# 001 Total. b2p.ceiling reads them for the demand ceiling's v and GQ share.
TABLES = (
    ("B25031", "acsdt5y2024-b25031.dat", 7),
    ("B25111", "acsdt5y2024-b25111.dat", 11),
    ("B25002", "acsdt5y2024-b25002.dat", 3),
    ("B25004", "acsdt5y2024-b25004.dat", 8),
    ("B26001", "acsdt5y2024-b26001.dat", 1),
    ("B01003", "acsdt5y2024-b01003.dat", 1),
)
# Bedrooms 0 to 4 are B25031 cells 002 to 006 (the label mapping above).
BEDROOM_CELL = {n: n + 2 for n in range(5)}
RENT_SOURCE = "acs_b25031"
LABEL = {
    "B25031": {1: "total", 2: "no bedroom", 3: "1 bedroom", 4: "2 bedrooms",
               5: "3 bedrooms", 6: "4 bedrooms", 7: "5 or more bedrooms"},
    "B25111": {1: "total", 2: "built 2020 or later"},
}  # fmt: skip


def header(table: str, n: int) -> list[str]:
    return ["GEO_ID"] + [f"{table}_{k}{i:03d}" for i in range(1, n + 1) for k in "EM"]


def _schema() -> pa.Schema:
    fields = [
        ("co_no", pa.int16()),
        ("county_fips", pa.string()),
        ("geo_id", pa.string()),
        ("vintage", pa.string()),
    ]
    for table, _, n in TABLES:
        for i in range(1, n + 1):
            fields += [(f"{table.lower()}_{k}{i:03d}", pa.int32()) for k in "em"]
    fields += [(f"rent_{b}br", pa.int32()) for b in range(5)]
    fields += [(f"rent_{b}br_moe", pa.int32()) for b in range(5)]
    fields += [("rent_source", pa.string()), ("rent_reason", pa.string())]
    fields += [(f"premium_{k}", pa.float64()) for k in ("new_build", "low", "high")]
    fields += [("premium_reason", pa.string()), ("cell_notes", pa.string())]
    fields += [("fetch_requests", pa.int32()), ("fetch_bytes", pa.int64())]
    return pa.schema(fields)


SCHEMA = _schema()


def _cells(table: str, fields: list[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the E and M cells of one line (jam -> None) and a reason per NULL cell.

    An estimate whose margin is the open-ended jam (-333333333) is an interval bound
    ("3,500+"), not a median, so it is NULL too, with that reason."""
    values: dict[str, Any] = {}
    why: dict[str, str] = {}
    for j in range(1, len(fields), 2):
        i = (j + 1) // 2
        e_name, m_name = f"{table}_E{i:03d}", f"{table}_M{i:03d}"
        est, e_why = cell(fields[j])
        moe, m_why = cell(fields[j + 1])
        if est is not None and fields[j + 1] == str(OPEN_ENDED):
            est, e_why = None, f"margin {m_why}; the estimate is an interval bound"
        values[e_name.lower()], values[m_name.lower()] = est, moe
        if e_why:
            why[e_name] = e_why
        if m_why:
            why[m_name] = m_why
    return values, why


def _premium(v: dict[str, Any], why: dict[str, str]) -> dict[str, Any]:
    """Return the new-build premium E002 / E001 - 1 of B25111 and its 90% range.

    The range uses the ratio formula of the Census Bureau handbook "Understanding and
    Using American Community Survey Data: What All Data Users Need to Know" (2020),
    chapter 8: MOE(R) = sqrt(MOE002^2 + R^2 x MOE001^2) / E001 (ACS margins are 90%)."""
    e1, e2 = v["b25111_e001"], v["b25111_e002"]
    m1, m2 = v["b25111_m001"], v["b25111_m002"]
    out: dict[str, Any] = dict.fromkeys(
        ("premium_new_build", "premium_low", "premium_high")
    )
    out["premium_reason"] = None
    if e1 is None or e2 is None or e1 == 0:
        bad = [f"{k} {why[k]}" for k in ("B25111_E001", "B25111_E002") if k in why]
        out["premium_reason"] = "no premium: " + ("; ".join(bad) or "B25111_E001 is 0")
        return out
    ratio = e2 / e1
    out["premium_new_build"] = ratio - 1.0
    if m1 is None or m2 is None:
        bad = [f"{k} {why[k]}" for k in ("B25111_M001", "B25111_M002") if k in why]
        out["premium_reason"] = "no range: " + "; ".join(bad)
        return out
    moe = math.sqrt(m2**2 + ratio**2 * m1**2) / e1
    out["premium_low"], out["premium_high"] = ratio - 1.0 - moe, ratio - 1.0 + moe
    return out


def _row(co_no: int, fips: str, lines: dict[str, list[str]]) -> dict[str, Any]:
    row: dict[str, Any] = {"co_no": co_no, "county_fips": fips}
    row |= {"geo_id": f"0500000US{fips}", "vintage": VINTAGE}
    why: dict[str, str] = {}
    for table, _, _ in TABLES:
        values, reasons = _cells(table, lines[table])
        row |= values
        why |= reasons
    missing = []
    for b, i in BEDROOM_CELL.items():
        row[f"rent_{b}br"] = row[f"b25031_e{i:03d}"]
        row[f"rent_{b}br_moe"] = row[f"b25031_m{i:03d}"]
        if (key := f"B25031_E{i:03d}") in why:
            missing.append(f"{key} ({LABEL['B25031'][i]}) {why[key]}")
    row["rent_source"] = RENT_SOURCE
    row["rent_reason"] = "; ".join(missing) or None
    row |= _premium(row, why)
    row["cell_notes"] = "; ".join(f"{k} {v}" for k, v in sorted(why.items())) or None
    return row


# team lead 2026-12-03: an ACS median the Bureau suppressed for a small county.
MIN_PEERS = 2
GAP_FIELDS = (*(f"rent_{b}br" for b in BEDROOM_CELL), "premium_new_build")


def fill_gaps(
    rows: dict[int, dict[str, Any]],
    peers: dict[int, dict[str, Any]],
    region: dict[str, str],
) -> dict[int, dict[str, Any]]:
    """Return rows with each NULL GAP_FIELDS value filled from peers (every county
    row read, rows included): the median of the same field over the other counties of
    the row's regional planning council with a value (MIN_PEERS or more), else over
    every other county with one; labelled estimate; unchanged when none has it."""
    out = {}
    for co_no, row in rows.items():
        row = dict(row)
        notes: dict[str, list[str]] = {"rent": [], "premium": []}
        mine = region.get(row["county_fips"])
        for name in GAP_FIELDS:
            if row[name] is not None:
                continue
            others = [p for n, p in peers.items() if n != co_no and p[name] is not None]
            same = [p for p in others if region.get(p["county_fips"]) == mine]
            use, where = (
                (same, f"its regional planning council ({mine})")
                if len(same) >= MIN_PEERS
                else (others, "Florida")
            )
            if len(use) < MIN_PEERS:
                continue
            values = [float(p[name]) for p in use]
            med = statistics.median(values)
            text = (
                f"estimate: {name} suppressed by ACS for this county; median of "
                f"{len(values)} counties of {where} (team lead 2026-12-03)"
            )
            if name == "premium_new_build":
                row["premium_new_build"] = med
                row["premium_low"], row["premium_high"] = min(values), max(values)
                notes["premium"].append(text + ", range their min to max")
            else:
                row[name] = round(med)
                row[f"{name}_moe"] = None
                notes["rent"].append(text)
        if notes["rent"]:
            row["rent_reason"] = "; ".join(
                x for x in (row["rent_reason"], *notes["rent"]) if x
            )
        if notes["premium"]:
            row["premium_reason"] = "; ".join(
                x for x in (row["premium_reason"], *notes["premium"]) if x
            )
        out[co_no] = row
    return out


def _enough(
    rows: dict[int, dict[str, Any]],
    peers: dict[int, dict[str, Any]],
    region: dict[str, str],
) -> bool:
    """True when every NULL GAP_FIELDS value of rows has MIN_PEERS values among the
    other counties of its regional planning council in peers."""
    for co_no, row in rows.items():
        mine = region.get(row["county_fips"])
        for name in GAP_FIELDS:
            if row[name] is not None:
                continue
            same = [p for n, p in peers.items() if n != co_no and p[name] is not None
                    and region.get(p["county_fips"]) == mine]  # fmt: skip
            if len(same) < MIN_PEERS:
                return False
    return True


def fetch(out_dir: Path, counties: list[int] | None = None) -> Snapshot:
    """Write out_dir/co_no=NN/part.parquet for each county; None means every county of
    the active state pack. An absent county line is NOT FOUND and stops the fetch."""
    pack = states.active()
    wanted = sorted(pack.county_fips) if counties is None else sorted(set(counties))
    if any(n not in pack.county_fips for n in wanted):
        raise ValueError(f"county numbers {wanted} are not all in the state pack")
    base = (
        os.environ.get("B2P_RENTS_ACS_BASE_URL", "").strip().rstrip("/") or DEFAULT_BASE
    )
    local = is_loopback_url(base)
    geos = {n: f"0500000US{pack.county_fips[n]}" for n in wanted}
    stats = RangeStats()
    found: dict[str, dict[str, list[str]]] = {}
    dates = []
    for table, name, n in TABLES:
        got = read_lines(
            f"{base}/{name}", header(table, n), list(geos.values()),
            allow_local=local, stats=stats,
        )  # fmt: skip
        if got.modified is None:
            raise ValueError(
                f"{name} came without a Last-Modified date; the old data is kept"
            )
        dates.append(got.modified)
        for geo, fields in got.lines.items():
            if fields is None:
                raise ValueError(
                    f"{geo} NOT FOUND in {name}; no row is written and the old data "
                    "is kept"
                )
            found.setdefault(geo, {})[table] = fields
    rows = {n: _row(n, pack.county_fips[n], found[geos[n]]) for n in wanted}
    if any(r[f] is None for r in rows.values() for f in GAP_FIELDS):
        # 2026-12-03: read the other county lines for the RPC medians, then the
        # rest of the state only when an RPC has too few values
        region = dict(pack.county_region)

        def read(numbers: list[int]) -> dict[int, dict[str, Any]]:
            """The GAP_FIELDS of other counties: B25031 and B25111 lines only."""
            geo_of = {n: f"0500000US{pack.county_fips[n]}" for n in numbers}
            more: dict[str, dict[str, list[str]]] = {}
            for table, name, n in TABLES:
                if table not in ("B25031", "B25111"):
                    continue
                got = read_lines(
                    f"{base}/{name}", header(table, n), list(geo_of.values()),
                    allow_local=local, stats=stats,
                )  # fmt: skip
                for geo, fields in got.lines.items():
                    if fields is not None:
                        more.setdefault(geo, {})[table] = fields
            out: dict[int, dict[str, Any]] = {}
            for n, g in geo_of.items():
                if len(more.get(g, {})) != 2:
                    continue
                v31, w31 = _cells("B25031", more[g]["B25031"])
                v11, w11 = _cells("B25111", more[g]["B25111"])
                peer: dict[str, Any] = {"county_fips": pack.county_fips[n]}
                for b, i in BEDROOM_CELL.items():
                    peer[f"rent_{b}br"] = v31[f"b25031_e{i:03d}"]
                peer |= _premium(v11, w11)
                out[n] = peer
            return out

        rpcs = {region.get(r["county_fips"]) for r in rows.values()}
        near = [n for n, f in pack.county_fips.items()
                if n not in rows and region.get(f) in rpcs]  # fmt: skip
        peers = dict(rows) | read(near)
        if not _enough(rows, peers, region):
            rest = [n for n in pack.county_fips if n not in peers]
            peers |= read(rest)
        rows = fill_gaps(rows, peers, region)
    for co_no in wanted:
        row = rows[co_no]
        row |= {"fetch_requests": stats.requests, "fetch_bytes": stats.bytes}
        part = out_dir / f"co_no={co_no:02d}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist([row], schema=SCHEMA), part)
    return snapshot_of(out_dir, max(dates))
