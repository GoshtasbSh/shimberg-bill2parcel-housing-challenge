"""This script converts the data collector's impact-fee table (impact-fees.csv, one row
per jurisdiction and fee type) into the impact-fees layer file
layers/impact-fees/fees.yaml, and back (the template the collector starts from).

Step 2 session C (team lead 2026-11-28) moved it into the repo from
data-collection-kit/fees_csv_to_yaml.py. The written file is checked with the
layer's own validator (layers/impact-fees/fetch.py read_table), so a bad row is
refused here, before b2p data fetch impact-fees. Usage:
uv run python -I tools/fees_csv.py to-yaml impact-fees.csv layers/impact-fees/fees.yaml
uv run python -I tools/fees_csv.py to-csv layers/impact-fees/fees.yaml impact-fees.csv
"""

import argparse
import csv
import datetime as dt
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from b2p.rules import read_yaml

REPO = Path(__file__).resolve().parents[1]
TYPES = ("sf", "mf_low", "mf_mid", "mf_high", "adu")
TEXT = ("jurisdiction", "county_fips", "place_geoid", "place_name", "applies_in",
        "category", "status", "basis", "null_reason", "date_note", "tiers",
        "source_url", "page", "quote", "note", "verify_votes")  # fmt: skip
ORDER = ("jurisdiction", "county_fips", "place_geoid", "place_name", "applies_in",
         "category", "status", "basis", "amounts", "null_reason", "effective_date",
         "date_note", "tiers", "source_url", "page", "quote", "note",
         "verify_votes")  # fmt: skip
COLUMNS = ("jurisdiction", "county_fips", "place_geoid", "place_name", "applies_in",
           "category", "status", "basis", *(f"amount_{t}" for t in TYPES),
           "null_reason", "effective_date", "date_note", "tiers", "source_url",
           "page", "quote", "note", "verify_votes", "researched_on")  # fmt: skip
HEADER = "# Hand-collected residential impact fees, built from impact-fees.csv by tools/fees_csv.py.\n"  # noqa: E501


def layer_fetch() -> ModuleType:
    """The impact-fees layer script (its read_table checks every group)."""
    path = REPO / "layers" / "impact-fees" / "fetch.py"
    spec = importlib.util.spec_from_file_location("impact_fees_fetch", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _num(v: str) -> float | None:
    """An amount cell: a number ($ and commas allowed) or NULL (covered, no amount)."""
    v = v.strip().replace("$", "").replace(",", "")
    return None if v.upper() == "NULL" else float(v)


def read_csv(src: Path) -> dict[str, Any]:
    """The fee table of a collector CSV: {"researched_on", "groups"} in file order. A
    blank amount cell means the row does not cover that housing type; NULL means it
    does, with no amount. researched_on is the latest row date."""
    groups: list[dict[str, Any]] = []
    dates: set[dt.date] = set()
    with open(src, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = set(COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{src.name}: missing columns {sorted(missing)}")
        for n, r in enumerate(reader, start=2):
            try:
                g: dict[str, Any] = {k: (r[k].strip() or None) for k in TEXT}
                day = r["effective_date"].strip()
                g["effective_date"] = dt.date.fromisoformat(day) if day else None
                g["amounts"] = {t: _num(r[f"amount_{t}"]) for t in TYPES
                                if r[f"amount_{t}"].strip() != ""}  # fmt: skip
                if r["researched_on"].strip():
                    dates.add(dt.date.fromisoformat(r["researched_on"].strip()))
            except ValueError as e:
                raise ValueError(f"{src.name} line {n}: {e}") from None
            groups.append({k: g[k] for k in ORDER})
    if not dates:
        raise ValueError(f"{src.name}: no researched_on date in any row")
    return {"researched_on": max(dates), "groups": groups}


def to_yaml(src: Path, dst: Path) -> int:
    """Write the CSV as the layer file and check it with the layer's validator; a
    refused file is removed. Returns the group count."""
    table = read_csv(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(HEADER)
        yaml.safe_dump(table, fh, sort_keys=False, allow_unicode=True, width=1000)
    try:
        layer_fetch().read_table(dst)
    except Exception:
        dst.unlink()
        raise
    return len(table["groups"])


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return repr(v)
    return str(v)


def to_csv(src: Path, dst: Path) -> int:
    """Write the layer file as a collector CSV (every column, the table's date in
    researched_on). Returns the row count."""
    raw = read_yaml(src)
    groups: list[dict[str, Any]] = raw["groups"]  # type: ignore[assignment]
    with open(dst, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_ALL)
        w.writerow(COLUMNS)
        for g in groups:
            am = g.get("amounts") or {}
            row = [_cell(g.get(k)) for k in COLUMNS[:8]]
            row += ["NULL" if t in am and am[t] is None else _cell(am.get(t))
                    for t in TYPES]  # fmt: skip
            row += [_cell(g.get(k)) for k in COLUMNS[13:-1]]
            row.append(str(raw["researched_on"]))
            w.writerow(row)
    return len(groups)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("direction", choices=("to-yaml", "to-csv"))
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    a = p.parse_args(argv)
    n = (to_yaml if a.direction == "to-yaml" else to_csv)(a.src, a.dst)
    print(f"{n} groups written to {a.dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
