# This test checks that the V19 resolve flags (reference NOT FOUND, missing parcel
# columns, named rule conflicts) reach run.json, and that a set-aside scenario runs
# end to end on the synthetic sample (checker LOW L6 of WP1). Session V19 made it;
# the rules file is synthetic, never a real bill.
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.pipeline import run_deterministic
from synth_store import build_sample

RULES: dict[str, Any] = {
    "id": "v19-flags",
    "title": "V19 flag test (synthetic)",
    "version": "0.0.1",
    "changelog": [{"version": "0.0.1", "date": "2026-11-15", "note": "test"}],
    "source": {"kind": "synthetic", "status": "synthetic"},
    "scope": {"applies_to": "state", "jurisdictions": ["12"]},
    "scenario_type": "bill",
    "rules": [],
}


def _rule(rid: str, field: str, value: Any, unit: str, **kw: Any) -> dict[str, Any]:
    return {
        "id": rid, "kind": "parameter", "field": field, "value": value, "unit": unit,
        "citation": {"clause": "synthetic"}, "confidence": 1.0, "status": "approved",
        "reviewer": "test", "reviewed_at": "2026-11-15T07:00:00Z", **kw,
    }  # fmt: skip


@pytest.fixture(scope="module")
def run(
    tmp_path_factory: pytest.TempPathFactory, class_baseline_module: Path
) -> dict[str, Any]:
    data = build_sample(tmp_path_factory.mktemp("v19-sample") / "data")
    folder = tmp_path_factory.mktemp("v19-rules")
    rules = dict(RULES)
    rules["rules"] = [
        _rule("lo", "height_max_stories", 8, "stories", op="at_least"),
        _rule("hi", "height_max_stories", 4, "stories", op="at_most"),
        _rule(
            "ref",
            "max_density_du_per_acre",
            None,
            "du per acre",
            op="reference",
            reference="no-such-table",
        ),  # fmt: skip
        _rule("cut", "parking_reduction_share", 0.15, "ratio"),
        _rule("avail", "parking_reduction_available_parking_distance_ft", 600, "ft"),
        _rule("aff", "affordability_share", 0.4, "ratio"),
    ]
    path = folder / "v19-flags.yaml"
    path.write_text(yaml.safe_dump(rules, sort_keys=False))
    out = run_deterministic(
        [11], ["adu-benchmark", str(path)], tmp_path_factory.mktemp("runs"), data
    )
    return json.loads((out / "run.json").read_text())


def _scenario(run: dict[str, Any], sid: str) -> dict[str, Any]:
    found = [s for s in run["scenarios"] if s["id"] == sid]
    assert len(found) == 1
    return found[0]


def test_resolve_flags_reach_run_json(run: dict[str, Any]) -> None:
    flags = _scenario(run, "v19-flags")["rule_flags"]
    assert flags["missing_columns"] == {"avail": "available_parking_dist_m"}
    assert list(flags["rule_conflicts"]) == ["height_max_stories"]
    assert (
        "at_least lo (8) above at_most hi (4)"
        in flags["rule_conflicts"]["height_max_stories"][0]
    )
    assert "ref" in _scenario(run, "v19-flags")["lookup_rules"]


def test_a_scenario_without_flags_has_no_rule_flags_key(run: dict[str, Any]) -> None:
    assert "rule_flags" not in _scenario(run, "adu-benchmark")
