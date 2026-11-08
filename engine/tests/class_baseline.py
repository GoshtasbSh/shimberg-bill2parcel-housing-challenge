"""This helper builds a test baseline table with one value set per zoning class.

The eligibility, envelope and pro forma tests check engine logic, not today's zoning
data, so they read these fixed class values (the Session 04 per-class numbers, kept as
illustrative fixtures, never real) as every parcel's class PROXY. Session V12 made it
when the real table became jurisdiction x class (assumptions/baseline-zoning.yaml).
"""

from pathlib import Path
from typing import Any

import yaml
from b2p.scenario import BASELINE_KEYS, ZONING_CLASSES, BaselineTable

NOTE = "test fixture: Session 04 class value, illustrative"
# Per class: max_units_by_right, min_lot_per_unit_sqft, lot_coverage_max,
# height_max_stories, parking_min_per_unit, adu_allowed, adu_by_right,
# approval_by_right. "NF" is NOT FOUND; None is a value with no limit. ADU values of
# a class without a row are `unknown` today (D-1.40), so "NF" there runs as the arm.
CLASS_VALUES: dict[str, tuple[Any, ...]] = {
    "single_family": (1.0, 3630.0, 0.5, 3.0, 0.0, True, True, True),
    "two_family": (2.0, 3630.0, 0.5, 3.0, 0.0, True, True, True),
    "multifamily": (None, 2178.0, 0.5, 3.0, 0.0, True, True, True),
    "mixed": (None, 435.6, "NF", 6.0, 0.0, True, True, True),
    "commercial": (None, 2904.0, 1.0, "NF", 1.5, False, False, True),
    "agricultural": (1.0, 217800.0, 0.2, "NF", 2.0, True, True, True),
    "industrial": (0.0, "NF", "NF", 5.0, "NF", False, False, False),
    "other": ("NF", "NF", "NF", "NF", 2.0, "NF", "NF", "NF"),
}


def _value(value: Any) -> dict[str, Any]:
    if value == "NF":
        return {"value": None, "source": {"kind": "not_found", "note": "NOT FOUND"}}
    return {"value": value, "source": {"kind": "user", "note": NOTE}}


def class_baseline() -> BaselineTable:
    """Return a table with no jurisdiction rows: every parcel takes its class values."""
    proxy = {
        cls: {
            k: _value(v) for k, v in zip(BASELINE_KEYS, CLASS_VALUES[cls], strict=True)
        }
        for cls in ZONING_CLASSES
    }
    return BaselineTable.model_validate(
        {
            "id": "class-baseline",
            "version": "2.0.0",
            "title": "Test fixture, one value set per class",
            "read_date": "2026-11-07",
            "source": "engine/tests/class_baseline.py",
            "jurisdictions": [],
            "rows": [],
            "proxy": proxy,
        }
    )


# The committed copy runs read (inside the repo, so a run's manifest can name it and
# reproduce re-hashes it); test_class_fixture_file_matches_class_baseline keeps it
# equal to class_baseline().
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "class-baseline.yaml"


def write_class_baseline(path: Path) -> Path:
    """Write class_baseline() as YAML at path (a run reads its baseline from a file)."""
    data = class_baseline().model_dump(mode="json")
    header = (
        "# Test fixture: today's zoning per class, illustrative values (never real).\n"
        "# Session V12 made it; engine/tests/class_baseline.py writes it.\n"
    )
    path.write_text(header + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path
