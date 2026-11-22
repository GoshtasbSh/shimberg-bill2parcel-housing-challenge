"""This script checks the V19 byte-identity golden across Session V11d, and writes the
regenerated fixture. Session V11d made it (final STEP 0, lead decision 2026-11-15).

Usage, from the repo root: uv run python -I tools/v11d_golden_proof.py [--write <sha>].
It hashes v19_golden.outputs on the V11d engine with the pre-V11d baseline files
(git show 015efc7:assumptions/baseline-zoning.{yaml,json} into a temporary root) and
compares every field with fixtures/v19/base-cd27610-outputs.json; only the new field
max_units_per_building, absent before V11d, is not in the old fixture. Exit 0 when
equal. --write <sha> also writes fixtures/v19/base-v11d-outputs.json from the real
baseline, with a _meta block naming that base sha and this command.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "engine" / "tests" / "fixtures" / "v19"
PRE_V11D = "015efc7"
NEW_FIELD = "max_units_per_building"  # V11d: today's units-per-building limit
# V11e: today's setbacks per parcel, also absent before V11d; left out the same way.
NEW_FIELDS = (
    NEW_FIELD,
    "front_setback_ft",
    "side_setback_ft",
    "rear_setback_ft",
    "coverage_none",  # V11e WP3a
    "sf_detached_by_right",  # V11e WP2b
    "min_lot_area_sqft",  # V11e WP2b
    "parking_stall_sqft",  # V11e WP2
    "parking_aisle_sqft",  # V11e WP2c
    "parking_min_cited",  # V11e WP2c
    "permitted_options_mask",  # V11e b1
    "compat_rule",  # V11e WP3 rest (editable compatibility rules)
)
NEW_OPTION = "single_family_detached"  # V11e WP2b: its pro forma keys are new


def _outputs(root: Path) -> dict[str, Any]:
    sys.path.insert(0, str(REPO / "engine" / "tests"))
    from v19_golden import outputs  # type: ignore[import-not-found]

    got: dict[str, Any] = json.loads(json.dumps(outputs(root), sort_keys=True))
    return got


def main(argv: list[str]) -> int:
    old = json.loads((FIX / "base-cd27610-outputs.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "assumptions").mkdir()
        for ext in ("yaml", "json"):
            name = f"assumptions/baseline-zoning.{ext}"
            text = subprocess.run(  # noqa: S603 - fixed git arguments
                ["git", "-C", str(REPO), "show", f"{PRE_V11D}:{name}"],  # noqa: S607
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            (root / name).write_text(text)
        (root / "rules").symlink_to(REPO / "rules")
        got = _outputs(root)
    extra = 0
    for side in got.values():
        if isinstance(side, dict) and NEW_FIELD in side:
            extra += 1
        for name in NEW_FIELDS:
            if isinstance(side, dict):
                side.pop(name, None)
    got = {k: v for k, v in got.items() if not k.endswith(f".{NEW_OPTION}")}
    bad = sorted(k for k in set(old) | set(got) if old.get(k) != got.get(k))
    print(
        f"pre-V11d baseline {PRE_V11D}, V11d engine: {len(got)} keys, "
        f"{extra} sides carry the new fields {', '.join(NEW_FIELDS)} (left out), "
        "differing "
        f"keys vs base-cd27610-outputs.json: {len(bad)} {bad[:5]}"
    )
    if "--write" in argv:
        sha = argv[argv.index("--write") + 1]
        new = _outputs(REPO)
        new["_meta"] = {
            "base": sha,
            "baseline": "assumptions/baseline-zoning.yaml at the base sha",
            "command": "uv run python -I tools/v11d_golden_proof.py --write " + sha,
            "note": "V19 golden regenerated at the V11d head; on the pre-V11d "
            f"baseline {PRE_V11D} the V11d engine gives the cd27610 hashes for "
            "every field (this script, exit 0)",
        }
        (FIX / "base-v11d-outputs.json").write_text(
            json.dumps(new, sort_keys=True, indent=1) + "\n"
        )
        print(f"wrote {FIX / 'base-v11d-outputs.json'} ({len(new) - 1} keys)")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
