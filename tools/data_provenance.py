"""This script writes docs/DATA_PROVENANCE.md, the challenge template's data
provenance document, from data.lock (every current source and county row) and
layers/*/manifest.yaml.

Session V34 made it (TL-5, 2026-11-22). Nothing in the file is typed by hand except the
category table below and the fixed paragraphs; make docs runs it and
engine/tests/test_data_provenance.py fails while the file is stale. Usage:
uv run python -I tools/data_provenance.py [--check] [path].
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from b2p import release
from b2p.datalock import LockRow, current_rows, read_lock
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "DATA_PROVENANCE.md"

# The challenge template's categories (panel/sources/template/DATA_PROVENANCE.md). The
# handbook ("Data and Resources", Recommended public data sources) lists nationally
# available federal datasets and "State, local, tribal, and territory open data
# portals (zoning, parcel, assessment data)", so federal and Florida agency open data
# are "public". Florida is not on the challenge's Official Data Source List, so no
# dataset is "state-provided".
CATEGORIES: dict[str, str] = {
    "public": "federal datasets and Florida state, county or city open data portals "
    "(handbook, Data and Resources, Recommended public data sources)",
    "third-party": "commercial, nonprofit or academic sources",
    "team-created": "tables the team built or materially modified",
}

# Category per layer id (and per raw-file prefix that has no layer manifest).
_CATEGORY: dict[str, str] = {
    "acsc-boundaries": "public",
    "bebr-projections": "third-party",  # UF Bureau of Economic and Business Research
    "census-seq-vintages": "public",
    "census-vintages": "public",
    "construction-cost-bps": "public",
    "counties-census": "public",
    "databook-dor": "public",
    "fit-vintages": "public",  # Federal Reserve H.15 and OpenFEMA NFIP inputs
    "flood-nfhl": "public",
    "geo": "public",  # Census cartographic boundary and TIGER/Line files (b2p geo)
    "housing-units-pep": "public",
    "impact-fees": "team-created",  # hand-collected from county fee schedules
    "income-limits-fhfc": "public",
    "millage-dor": "public",
    "nal-dor": "public",
    "nal-prior-dor": "public",
    "nfip-policies": "public",
    "oir-premiums": "public",
    "parcels-fgio": "public",
    "parcels-fgio-rest": "public",
    "parcels-mapdata-dor": "public",
    "permits-bps": "public",
    "places-census": "public",
    "property-insurance": "public",
    "rents-acs": "public",
    "roads-tiger": "public",
    "sdf-dor": "public",
    "transit-gtfs": "public",  # Gainesville RTS feed
    "transit-gtfs-flix-us": "third-party",  # FlixBus US feed, a commercial operator
    "transit-ntad": "public",
    "zoning-proxy": "team-created",  # built from DOR use codes and UF GeoPlan FLU
    "zoning-rules": "team-created",  # hand table of ordinance rules
    "zoning-verified": "public",
}

_PERSONAL = """\
- The Florida DOR NAL roll is a public record with owner and fiduciary name and address
  columns. Its fetch never writes them (OWN_*, FIDU_*); it keeps the parcel's physical
  address (PHY_ADDR1, PHY_CITY, PHY_ZIPCD), per `layers/nal-dor/manifest.yaml`
  known_limits, and the vintage build reads the NAL by a column allow-list
  (engine/b2p/vintage_build.py, 06-DESIGN D-2.3). The kept fields of every layer are
  listed under Cleaning and Preparation.
- None of these sources, nor the run atom tables built from them, ship as release assets
  before counsel answers on republishing per-parcel values (AMENDMENT-A1 A1-d;
  `release.COUNSEL_PREFIXES` in engine/b2p/release.py). `make release` also refuses any
  asset whose Parquet has an owner, parcel id, situs or mailing column.
- Public pages show results by county and place only; the parcel view stays in the
  local workbench (README scope).
- OpenFEMA NFIP policies are FEMA's redacted public file, read as county totals.
- No sensitive, confidential, restricted-use or personally identifiable data is used
  beyond these public records."""


def parent(source: str, layers: Sequence[str]) -> str:
    """Return the layer id a data.lock source belongs to (its longest prefix)."""
    if source.startswith("geo-"):
        return "geo"
    hits = [x for x in layers if source == x or source.startswith(f"{x}-")]
    return max(hits, key=len) if hits else source


def _layers(root: Path) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    for path in sorted((root / "layers").glob("*/manifest.yaml")):
        m = read_yaml(path)
        out[str(m["id"])] = m
    return out


def category(source: str, root: Path = ROOT) -> str:
    """Return the template category of a data.lock source, else NOT SET."""
    return _CATEGORY.get(parent(source, list(_layers(root))), "NOT SET")


def release_status(row: LockRow) -> str:
    held = release.withheld(row)
    return "ships (release asset)" if held is None else f"withheld: {held.short}"


def _strs(value: object) -> list[str]:
    return [str(x) for x in value] if isinstance(value, list) else []


def _cell(text: object) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _join(values: Sequence[str]) -> str:
    return ", ".join(sorted(set(values)))


def render(root: Path = ROOT) -> str:
    layers = _layers(root)
    ids = list(layers)
    rows = list(current_rows(read_lock(root / "data.lock")).values())
    by_source: dict[str, list[LockRow]] = {}
    for row in rows:
        by_source.setdefault(row.source, []).append(row)
    lines = [
        "<!-- Generated from data.lock and layers/*/manifest.yaml by "
        "tools/data_provenance.py (Session V34, TL-5); run make docs, do not edit. -->",
        "",
        "# Data Provenance",
        "",
        "This file lists every dataset Bill2Parcel uses, in the challenge template's"
        " format. The code licence (Apache-2.0) does not relicense data: each dataset"
        " keeps its own terms. Raw and large data are never committed; `b2p data fetch`"
        " downloads each layer from its own URL (`make fetch-sample` for Alachua) and"
        " `docs/data.md` describes every layer. The licence text of every source is"
        " quoted verbatim in `NOTICE`.",
        "",
        "# Dataset Inventory",
        "",
        "One row per current data.lock source (the latest row per source and county)."
        " Version is the publisher's last edit date recorded at fetch (NOT FOUND where"
        " the source gives none); access date is the fetch date (UTC). Release says"
        " whether `make release` ships it (06-DESIGN D-4.9).",
        "",
        "| Source id | Dataset | Source | Version / vintage | Access date"
        " | Licence class"
        " | Category | Counties | Release |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for source in sorted(by_source):
        group = by_source[source]
        layer = layers.get(parent(source, ids))
        name = (
            layer["name"]
            if source in layers and layer
            else (
                "Census boundary file for the state map (b2p geo)"
                if source.startswith("geo-")
                else f"raw file of {parent(source, ids)}"
                if layer
                else source
            )
        )
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{source}`",
                    _cell(name),
                    _join([str(r.url) for r in group]),
                    _join([str(r.last_edit_date) for r in group]),
                    _join([r.fetched_at.date().isoformat() for r in group]),
                    _join([r.licence_class for r in group]),
                    category(source, root),
                    _join([r.county_fips or "statewide" for r in group]),
                    _join([release_status(r) for r in group]),
                ]
            )
            + " |"
        )
    unlocked = [x for x in ids if x not in by_source]
    lines += [
        "",
        "Layers with a manifest but no data.lock row"
        " (not fetched; never used in a run):"
        f" {', '.join(f'`{x}`' for x in unlocked) or 'none'}.",
        "",
        "Categories:",
        "",
        *[f"- **{k}**: {v}." for k, v in CATEGORIES.items()],
        "- **state-provided**: none. Florida is not on the challenge's Official Data"
        " Source List.",
        "",
        "# Cleaning and Preparation",
        "",
        "Each layer's fetch converts the source to Parquet with the fields below,"
        " keyed by"
        " its join key; `docs/data.md` gives the full steps per layer. Raw-file rows"
        " (no manifest) are inputs of their parent layer's build.",
        "",
    ]
    for lid, m in layers.items():
        fields = _strs(m.get("fields"))
        steps = _strs(m.get("consumer_steps"))
        lines += [
            f"## `{lid}`",
            "",
            f"- Fetch: `{_cell(m['fetch_command'])}`;"
            f" coverage: {_cell(m['coverage'])}.",
            f"- Join key: {_cell(m['join_key'])}.",
            f"- Fields kept ({len(fields)}): "
            + ", ".join(f"`{f}`" for f in fields)
            + ".",
            "- Used by engine steps: " + (", ".join(steps) or "none") + ".",
            "",
        ]
    lines += [
        "# Known Limitations",
        "",
        "Quoted from each layer manifest's known_limits.",
        "",
    ]
    for lid, m in layers.items():
        lines += [f"## `{lid}`", ""]
        lines += [f"- {_cell(x)}" for x in _strs(m.get("known_limits"))]
        lines.append("")
    lines += ["# Restricted, Sensitive, or Personal Data", "", _PERSONAL, ""]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 if stale"
    )
    ap.add_argument("path", nargs="?", type=Path, default=TARGET)
    args = ap.parse_args(argv)
    text = render(ROOT)
    if args.check:
        same = args.path.is_file() and args.path.read_text(encoding="utf-8") == text
        if not same:
            print(f"{args.path} is stale; run make docs", file=sys.stderr)
        return 0 if same else 1
    args.path.write_text(text, encoding="utf-8")
    print(f"wrote {args.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
