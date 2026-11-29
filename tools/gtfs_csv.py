"""This script converts the data collector's transit table (transit-gtfs.csv, one row
per transit agency and county) into one county's GTFS licence register entries,
layers/transit-gtfs/counties/<fips>.yaml, checked with b2p.gtfs_licences.

Step 2 session C (team lead 2026-11-28) made it. The licence class is never taken
from the collector: it is classify_licence of her quoted licence text (unclassified
without one), and derived use (bus headway, D-1.37) is true only when she says yes
and that class allows it; else unknown (false when she says no). Alachua keeps its
curated licences.yaml, so the script refuses 12001. Usage:
uv run python -I tools/gtfs_csv.py transit-gtfs.csv 12003 \
    layers/transit-gtfs/counties/12003.yaml
"""

import argparse
import csv
import datetime as dt
import io
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from b2p import gtfs_licences as gl
from b2p.manifests import classify_licence
from b2p.rules import read_yaml

COLUMNS = ("county_fips", "agency", "agency_url", "mode", "serves_county_evidence",
           "feed_url", "feed_http_status", "licence_url", "licence_quote",
           "licence_class", "derived_use_allowed", "decisive_clause", "access_date",
           "status", "notes")  # fmt: skip
_URL = re.compile(r"https://[^\s;,]+")
HEADER = (
    "# GTFS licence register entries of one county, built from the data collector's\n"
    "# transit-gtfs.csv by tools/gtfs_csv.py (Step 2 C).\n"
)
YES = frozenset({"yes", "true"})
NO = frozenset({"no", "false"})


def read_rows(src: Path) -> list[tuple[int, dict[str, str]]]:
    """(file line, row) of the CSV; lines starting with # are skipped."""
    lines = src.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    body = [(i + 1, x) for i, x in enumerate(lines) if not x.startswith("#")]
    reader = csv.DictReader(io.StringIO("".join(x for _, x in body)))
    missing = set(COLUMNS) - set(reader.fieldnames or ())
    if missing:
        raise ValueError(f"{src.name}: missing columns {sorted(missing)}")
    return [(body[reader.line_num - 1][0], {k: (v or "").strip() for k, v in r.items()})
            for r in reader]  # fmt: skip


def slug(text: str) -> str:
    """A feed id from an agency name: lower case, runs of other characters as one
    hyphen, at most 60 characters."""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")
    if not s:
        raise ValueError(f"agency {text!r} gives no feed id")
    return s


def agency(row: dict[str, str], where: str) -> dict[str, Any]:
    """One register entry in gtfs_licences.Agency form."""
    feed = row["feed_url"]
    feed_ok = feed.startswith("https://")
    urls = _URL.findall(row["licence_url"])
    quote = row["licence_quote"] or gl.NOT_FOUND
    found = quote != gl.NOT_FOUND and bool(urls)
    cls = classify_licence(quote) if found else "unclassified"
    said = row["derived_use_allowed"].lower()
    derived: bool | str = "unknown"
    if said in NO:
        derived = False
    elif said in YES and feed_ok and cls in gl.DERIVED_CLASSES:
        derived = True
    try:
        day = dt.date.fromisoformat(row["access_date"])
    except ValueError:
        raise ValueError(f"{where}: access_date {row['access_date']!r}") from None
    return {
        "agency": row["agency"],
        "county_fips": row["county_fips"],
        "mode": row["mode"] or "NOT FOUND",
        "feed_id": slug(row["agency"]) if feed_ok else None,
        "feed_url": feed if feed_ok else gl.NOT_FOUND,
        "licence_url": urls[0] if found else gl.NOT_FOUND,
        "also_checked": urls[1:] if found else urls,
        "licence_quote": quote if found else gl.NOT_FOUND,
        "licence_class": cls,
        "derived_use_allowed": derived,
        "access_date": day,
        "decisive_clause": row["decisive_clause"] or "NOT FOUND",
        "notes": row["notes"],
    }


def to_register(rows: list[tuple[int, dict[str, str]]], fips: str) -> dict[str, Any]:
    mine = [agency(r, f"line {n}") for n, r in rows if r["county_fips"] == fips]
    if not mine:
        raise ValueError(f"no row of county {fips}")
    return {"schema_version": 1, "county_fips": fips, "agencies": mine}


def convert(src: Path, fips: str, dst: Path) -> int:
    """Write the county's register file and check it; a refused file is removed."""
    if fips == "12001":
        raise ValueError("Alachua keeps its curated layers/transit-gtfs/licences.yaml")
    reg = to_register(read_rows(src), fips)
    gl.CountyRegister.model_validate(reg)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(HEADER)
        yaml.safe_dump(reg, fh, sort_keys=False, allow_unicode=True, width=1000)
    try:
        gl.CountyRegister.model_validate(read_yaml(dst))
    except Exception:
        dst.unlink()
        raise
    return len(reg["agencies"])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("src", type=Path)
    p.add_argument("county_fips")
    p.add_argument("dst", type=Path)
    a = p.parse_args(argv)
    print(f"{convert(a.src, a.county_fips, a.dst)} agencies written to {a.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
