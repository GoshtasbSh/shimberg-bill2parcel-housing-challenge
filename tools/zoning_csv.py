"""This script converts the data collector's zoning table (zoning-adu-parking.csv, one
row per jurisdiction, district and rule) into the zoning-rules table of one county,
layers/zoning-rules/counties/<fips>.yaml, checked with the layer's own validator.

Step 2 session C (team lead 2026-11-28, plan question 5) made it. Alachua keeps its
curated rules.yaml (zone codes joined to zoning-verified, later fields), so the
script refuses 12001. A district's zone code is its district code as the zoning map
holds it; a rule the collector did not record is NOT FOUND with that reason. Usage:
uv run python -I tools/zoning_csv.py zoning-adu-parking.csv 12003 \
    layers/zoning-rules/counties/12003.yaml
"""

import argparse
import csv
import datetime as dt
import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
COLUMNS = ("county_fips", "jurisdiction", "district_code", "district_name", "field",
           "value", "unit", "ordinance_section", "url", "access_date",
           "code_version", "status", "notes")  # fmt: skip
MAP = "MAP"
NOT_RECORDED = "not in the data collector's table (zoning-adu-parking.csv)"
HEADER = (
    "# Zoning, ADU and parking rules of one county, built from the data collector's\n"
    "# zoning-adu-parking.csv by tools/zoning_csv.py (Step 2 session C).\n"
    "# Every cited value names its section, URL and access date; else NOT FOUND.\n"
)


def layer_fetch() -> ModuleType:
    """The zoning-rules layer script (its read_table checks the table)."""
    path = REPO / "layers" / "zoning-rules" / "fetch.py"
    spec = importlib.util.spec_from_file_location("zoning_rules_fetch", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_rows(src: Path) -> list[tuple[int, dict[str, str]]]:
    """(file line, row) of the CSV; lines starting with # are skipped. A file without
    the county_fips column (the V11a-prep Alachua table) reads as 12001."""
    text = src.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    body = [(i + 1, line) for i, line in enumerate(text) if not line.startswith("#")]
    if not body:
        raise ValueError(f"{src.name}: no header line")
    reader = csv.DictReader(io.StringIO("".join(line for _, line in body)))
    have = set(reader.fieldnames or ())
    need = set(COLUMNS) - ({"county_fips"} if "county_fips" not in have else set())
    missing = need - have
    if missing:
        raise ValueError(f"{src.name}: missing columns {sorted(missing)}")
    out = []
    for row in reader:
        # reader.line_num: the body line the row ends on; its line in the file
        out.append((body[reader.line_num - 1][0],
                    {k: (v or "").strip() for k, v in row.items()}))  # fmt: skip
    return out


def _number(value: str) -> float | None:
    try:
        return float(value.replace(",", ""))
    except ValueError:
        return None


def _day(text: str, where: str) -> str:
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"{where}: access_date {text!r} is not YYYY-MM-DD") from None


def rule(row: dict[str, str], line: int, where: str) -> dict[str, Any]:
    """One field of a district in the layer's form."""
    lacking = [k for k in ("value", "ordinance_section", "url", "access_date")
               if not row[k]]  # fmt: skip
    if row["status"] == "cited" and lacking:
        # V11a's rule: a value without its section, URL or date is not cited
        why = (
            "no ordinance section found"
            if "ordinance_section" in lacking
            else (f"cited without {', '.join(lacking)}")
        )
        note = f"{why}: {row['notes']}" if row["notes"] else why
        row = row | {"status": "NOT FOUND", "notes": note}
    if row["status"] == "cited":
        r: dict[str, Any] = {"status": "cited", "value": row["value"]}
        num = _number(row["value"])
        if num is not None:
            r["number"] = num
        for k, src in (("unit", "unit"), ("section", "ordinance_section"),
                       ("url", "url")):  # fmt: skip
            if row[src]:
                r[k] = row[src]
        r["access_date"] = (
            _day(row["access_date"], where) if row["access_date"] else None
        )
        if row["notes"]:
            r["note"] = row["notes"]
    elif row["status"] == "NOT FOUND":
        r = {
            "status": "NOT FOUND",
            "reason": row["notes"] or "NOT FOUND, no reason given",
        }
        if row["url"]:
            r["checked_url"] = row["url"]
        if row["access_date"]:
            r["access_date"] = _day(row["access_date"], where)
    else:
        raise ValueError(f"{where}: status {row['status']!r} is not cited or NOT FOUND")
    r["prep_line"] = line
    return r


def to_table(rows: list[tuple[int, dict[str, str]]], fips: str) -> dict[str, Any]:
    """The county's table: jurisdictions in first-seen order keyed <fips>:NN, the
    MAP rows as zoning maps, one district per jurisdiction and district code with
    every required field (NOT_RECORDED where the collector has none)."""
    fetch = layer_fetch()
    mine = [(n, r) for n, r in rows if r.get("county_fips", "12001") == fips]
    if not mine:
        raise ValueError(f"no row of county {fips}")
    keys: dict[str, str] = {}
    maps: dict[str, dict[str, Any]] = {}
    districts: dict[tuple[str, str], dict[str, Any]] = {}
    dates: list[str] = []
    for line, r in mine:
        where = f"line {line}"
        jur = r["jurisdiction"]
        if not jur:
            raise ValueError(f"{where}: no jurisdiction")
        key = keys.setdefault(jur, f"{fips}:{len(keys) + 1:02d}")
        if r["access_date"]:
            dates.append(_day(r["access_date"], where))
        if r["district_code"] == MAP or r["field"] == "zoning_map":
            if r["status"] == "cited" and r["value"].startswith("https://"):
                maps[key] = {"url": r["value"], "checked_url": r["url"] or r["value"],
                             "access_date": _day(r["access_date"], where),
                             "licence_class": "unknown",
                             "note": (r["notes"] or r["code_version"]
                                      or "no note")}  # fmt: skip
            continue
        if r["field"] not in fetch.FieldName.__args__:
            raise ValueError(
                f"{where}: field {r['field']!r} is not a zoning-rules field"
            )
        d = districts.setdefault((key, r["district_code"]), {
            "jurisdiction": key, "district": r["district_code"],
            "name": r["district_name"] or r["district_code"],
            "zone_codes": [r["district_code"]],
            "code_version": r["code_version"] or "NOT FOUND",
            "fields": {}})  # fmt: skip
        if r["field"] in d["fields"]:
            raise ValueError(f"{where}: {jur} {r['district_code']} {r['field']} twice")
        d["fields"][r["field"]] = rule(r, line, where)
    for d in districts.values():
        for f in fetch.FIELDS:
            d["fields"].setdefault(f, {"status": "NOT FOUND", "reason": NOT_RECORDED})
        d["fields"] = {f: d["fields"][f] for f in fetch.FieldName.__args__
                       if f in d["fields"]}  # fmt: skip
    if not dates:
        raise ValueError(f"county {fips}: no access_date in any row")
    return {
        "county_fips": fips,
        "researched_on": max(dates),
        "checked_on": max(dates),
        "jurisdictions": [
            {"key": k, "name": j} | ({"zoning_map": maps[k]} if k in maps else {})
            for j, k in keys.items()
        ],  # fmt: skip
        "districts": list(districts.values()),
    }


def convert(src: Path, fips: str, dst: Path) -> int:
    """Write the county's table and check it with the layer; a refused table is
    removed. Returns the district count."""
    if fips == "12001":
        raise ValueError("Alachua keeps its curated layers/zoning-rules/rules.yaml")
    table = to_table(read_rows(src), fips)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(HEADER)
        yaml.safe_dump(table, fh, sort_keys=False, allow_unicode=True, width=1000)
    try:
        layer_fetch().read_table(dst)
    except Exception:
        dst.unlink()
        raise
    return len(table["districts"])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("src", type=Path)
    p.add_argument("county_fips")
    p.add_argument("dst", type=Path)
    a = p.parse_args(argv)
    n = convert(a.src, a.county_fips, a.dst)
    print(f"{n} districts written to {a.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
