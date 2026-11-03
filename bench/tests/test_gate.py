"""These tests check the bench statistics and the D-1.35 per-stage gate.

Session V02 made them.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from bench import cli
from bench.gate import compare, is_regression, threshold
from bench.stats import summarize


def stage(median: float, spread: float = 0.01) -> dict[str, Any]:
    """Return a stage summary with the given median and relative spread."""
    return {
        "median": median,
        "min": median * (1 - spread / 2),
        "max": median * (1 + spread / 2),
        "samples": [median] * 5,
        "spread_rel": spread,
    }


def record(stages: dict[str, dict[str, Any]], machine: str = "m1") -> dict[str, Any]:
    """Return a minimal bench record holding one case named fake."""
    return {
        "schema_version": 1,
        "machine": {"machine_id": machine},
        "cases": {"fake": {"status": "ok", "stages": stages, "metrics": {}}},
    }


def test_summarize_median_min_max_spread() -> None:
    s = summarize([1.0, 1.2, 0.9, 1.1, 1.0])
    assert s["median"] == 1.0
    assert s["min"] == 0.9
    assert s["max"] == 1.2
    assert s["samples"] == [1.0, 1.2, 0.9, 1.1, 1.0]
    assert s["spread_rel"] == pytest.approx(0.3)


def test_summarize_even_count_median() -> None:
    assert summarize([1.0, 2.0, 3.0, 4.0])["median"] == 2.5


@pytest.mark.parametrize(
    ("base", "cand", "expected"),
    [
        (0.0, 0.0, 0.10),
        (0.049, 0.0, 0.10),
        (0.0, 0.049, 0.10),
        (0.05, 0.0, 0.10),
        (0.06, 0.0, 0.12),
        (0.0, 0.125, 0.25),
        (0.125, 0.125, 0.25),
        (0.30, 0.0, 0.25),
        (0.0, 0.30, 0.25),
    ],
)
def test_threshold_rule_table(base: float, cand: float, expected: float) -> None:
    assert threshold(base, cand) == pytest.approx(expected)


def test_regression_when_over_threshold() -> None:
    assert is_regression(stage(1.0), stage(1.11))
    assert not is_regression(stage(1.0), stage(1.09))


def test_wide_spread_loosens_but_never_past_25_percent() -> None:
    assert not is_regression(stage(1.0, 0.10), stage(1.19, 0.10))  # thr 20%
    assert is_regression(stage(1.0, 0.10), stage(1.21, 0.10))
    assert is_regression(stage(1.0, 0.50), stage(1.26, 0.50))  # thr capped at 25%


def test_noise_floor_needs_absolute_delta() -> None:
    # Base under 20 ms: 49% slower but only 4.9 ms more is not a regression.
    assert not is_regression(stage(0.010), stage(0.0149))
    assert is_regression(stage(0.010), stage(0.016))


def test_compare_flags_planted_20_percent_slowdown() -> None:
    report = compare(record({"a": stage(1.0)}), record({"a": stage(1.2)}))
    assert [(r["case"], r["stage"]) for r in report["regressions"]] == [("fake", "a")]
    assert not report["machine_mismatch"]


def test_compare_passes_5_percent_noise() -> None:
    report = compare(record({"a": stage(1.0)}), record({"a": stage(1.05)}))
    assert report["regressions"] == []


def test_compare_reports_missing_stage_and_case() -> None:
    base = record({"a": stage(1.0), "b": stage(1.0)})
    base["cases"]["gone"] = {"status": "ok", "stages": {"x": stage(1.0)}, "metrics": {}}
    report = compare(base, record({"a": stage(1.0)}))
    assert "fake/b" in report["missing"]
    assert "gone" in report["missing"]


def test_compare_refuses_other_machine() -> None:
    report = compare(record({"a": stage(1.0)}), record({"a": stage(9.0)}, "m2"))
    assert report["machine_mismatch"]
    assert report["regressions"] == []


def write(path: Path, rec: dict[str, Any]) -> str:
    path.write_text(json.dumps(rec), encoding="utf-8")
    return str(path)


def test_cli_compare_exit_codes(tmp_path: Path) -> None:
    base = write(tmp_path / "base.json", record({"a": stage(1.0)}))
    slow = write(tmp_path / "slow.json", record({"a": stage(1.2)}))
    noisy = write(tmp_path / "noisy.json", record({"a": stage(1.05)}))
    other = write(tmp_path / "other.json", record({"a": stage(1.0)}, "m2"))
    assert cli.main(["compare", base, slow]) == 1
    assert cli.main(["compare", base, noisy]) == 0
    assert cli.main(["compare", base, other]) == 2
