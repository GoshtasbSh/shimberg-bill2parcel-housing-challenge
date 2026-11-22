"""Tests that the two values the engine used to plant are editable keys of the shipped
assumption sets (team lead rule: every value editable in config, with a TEAM LEAD
REVIEW row; lead 2026-11-22, review N-1 and V21-R03):
partial_state_excluded_parcel_share 0.05 (D-2.6) and demand_limited_binding_share 0.5,
both `estimate`. A run reads them
from the set, records the set's sha and the threshold, prints no planted label, and
writes the same output bytes as with the planted defaults. Session V30 made them;
every number in the synthetic runs is planted test data."""

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml
from b2p import aggregate
from b2p.assumptions import load_assumptions
from b2p.manifests import load_run_manifest
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _fitted_paths,
    assumptions,
    data,
    go,
    reg,
    run,
    sha,
)

ROOT = Path(__file__).resolve().parents[2]
SETS = [
    ROOT / "assumptions" / "fl-2026q3.yaml",
    ROOT / "assumptions" / "fl-2026q3-v2.yaml",
]
KEYS = (aggregate.PARTIAL_SHARE_KEY, aggregate.DEMAND_LIMITED_KEY)


def test_both_values_are_estimate_keys_of_every_shipped_set() -> None:
    for path in SETS:
        s = load_assumptions(path)
        items = {a.key: a for a in s.assumptions}
        assert aggregate.partial_share(s) == (aggregate.PARTIAL_SHARE_DEFAULT, None)
        assert aggregate.demand_limited_share(s) == (
            aggregate.DEMAND_LIMITED_DEFAULT,
            None,
        )
        for key in KEYS:
            a = items[key]
            assert a.source.kind == "estimate" and a.distribution.kind == "fixed", key
            assert a.note and "estimate" in a.note, key
        assert "D-2.6" in (items[aggregate.PARTIAL_SHARE_KEY].note or "")
        note = items[aggregate.DEMAND_LIMITED_KEY].note or ""
        assert "team lead decision 2026-11-22" in note and "2.x" in note


def without_keys(src: Path, out: Path) -> Path:
    content = yaml.safe_load(src.read_text(encoding="utf-8"))
    content["assumptions"] = [a for a in content["assumptions"] if a["key"] not in KEYS]
    out.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return out


def test_a_2x_run_reads_and_records_them_and_prints_no_planted_label(
    run: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
) -> None:
    m = load_run_manifest(run / "manifest.json")
    assert m.demand_limited is not None
    for summary in m.demand_limited.values():
        assert summary.threshold == aggregate.DEMAND_LIMITED_DEFAULT
        assert summary.threshold_label is None  # read from the set, not planted
    body = assumptions.read_bytes()
    assert any(
        i.role == "assumptions" and i.sha256 == hashlib.sha256(body).hexdigest()
        for i in m.inputs
    )  # the set that holds both keys is a recorded run input
    log = (run / "run.log").read_text(encoding="utf-8")
    assert aggregate.DEMAND_LIMITED_PLANTED not in log
    assert aggregate.PARTIAL_SHARE_PLANTED not in log


def _outputs(folder: Path) -> dict[str, Any]:
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    out = dict(m["outputs"])
    # The place unit carries the run_hash, which names the assumption set's hash.
    unit = (folder / "places_unit.json").read_text(encoding="utf-8")
    out["places_unit.json"] = hashlib.sha256(
        unit.replace(m["run_hash"], "<run_hash>").encode()
    ).hexdigest()
    return out


def test_the_outputs_are_the_bytes_of_the_planted_defaults(
    run: Path,  # noqa: F811
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    sha: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    old = without_keys(assumptions, data / "test-inputs-no-keys.yaml")
    planted = go(tmp_path / "planted", data, old, sha)
    assert _outputs(planted) == _outputs(run)
    log = (planted / "run.log").read_text(encoding="utf-8")
    assert f"label: {aggregate.DEMAND_LIMITED_PLANTED}" in log  # the fallback holds
