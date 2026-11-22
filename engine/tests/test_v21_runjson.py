# These tests check that a deterministic run.json is byte-stable (V21 WP1 FIX round 2,
# checker item 1): dicts that scenario threads fill (option_switch, timings_s) are
# written in sorted key order, so two runs of the same inputs give the same bytes
# once the start time and the timing values are masked. Session V21 made them; the
# store is the clearly synthetic sample.
import json
from pathlib import Path
from typing import Any

import pytest
from b2p.pipeline import run_deterministic, sorted_tree
from synth_store import build_sample

SCENARIOS = [
    "fees-benchmark",
    "parking-benchmark",
    "adu-benchmark",
    "missing-middle-benchmark",
]


@pytest.fixture(scope="module", autouse=True)
def _class_baseline(class_baseline_module: Path) -> Path:
    return class_baseline_module


def _masked(text: str) -> str:
    run: dict[str, Any] = json.loads(text)
    run["started_utc"] = "masked"
    run["timings_s"] = dict.fromkeys(run["timings_s"], 0)
    return json.dumps(run, indent=2)


def test_two_runs_give_the_same_run_json_bytes(tmp_path: Path) -> None:
    data = build_sample(tmp_path / "data")
    texts = [
        (
            run_deterministic([11, 12], SCENARIOS, tmp_path / f"o{i}", data)
            / "run.json"
        ).read_text(encoding="utf-8")
        for i in range(3)
    ]
    assert _masked(texts[0]) == _masked(texts[1]) == _masked(texts[2])
    timings = list(json.loads(texts[0])["timings_s"])
    assert timings == sorted(timings)


def test_sorted_tree_sorts_every_nested_mapping() -> None:
    tree = {"b": {"z": 1, "a": {"y": 2, "c": 3}}, "a": [{"q": 1, "p": 2}]}
    got = sorted_tree(tree)
    assert json.dumps(got) == json.dumps(
        {"a": [{"p": 2, "q": 1}], "b": {"a": {"c": 3, "y": 2}, "z": 1}}
    )
