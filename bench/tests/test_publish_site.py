"""Tests for the V27 publish bench: the row's medians, byte counts and the synthetic,
not-judged stamp, and the refusal of empty or bad samples. Session V27 made them; the
timed run itself is by hand (the lead judges it in a quiet window)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench import publish_site


def test_summary_gives_medians_bytes_and_the_not_judged_stamp() -> None:
    sizes = {"static": 9000, "run_max": 8000, "first_load": 8500}
    out = publish_site.summarize([0.3, 0.1, 0.2], [0.002, 0.001], sizes, load=4.5)
    assert out["publish_wall_s"] == {"median": 0.2, "min": 0.1, "n": 3}
    assert out["first_load_ms"]["median"] == pytest.approx(1.5)
    assert out["static_bytes"] == 9000
    assert out["run_bytes_max"] == 8000
    assert out["first_load_bytes"] == 8500
    assert out["judged"] is False
    assert out["label"] == "synthetic"
    assert out["k"] == "fixture"
    assert out["load"] == 4.5


@pytest.mark.parametrize("bad", [[], [float("nan")], [-1.0]])
def test_empty_or_bad_samples_are_refused(bad: list[float]) -> None:
    sizes = {"static": 1, "run_max": 1, "first_load": 1}
    with pytest.raises(ValueError, match="publish wall"):
        publish_site.summarize(bad, [0.1], sizes, load=1.0)
    with pytest.raises(ValueError, match="first load"):
        publish_site.summarize([0.1], bad, sizes, load=1.0)


def test_site_sizes_count_the_first_page_files(tmp_path: Path) -> None:
    out = tmp_path / "site"
    (out / "runs" / "r1").mkdir(parents=True)
    (out / "runs" / "r2").mkdir(parents=True)
    bills = {"bills": [{"run_id": "r1"}, {"run_id": "r2"}]}
    (out / "bills.json").write_text(json.dumps(bills), encoding="utf-8")
    (out / "publish.json").write_bytes(b"{}")
    (out / "runs" / "r1" / "run.json").write_bytes(b'"' + b"x" * 98 + b'"')  # 100 B
    (out / "runs" / "r2" / "run.json").write_bytes(b"x" * 300)
    (out / "runs" / "r2" / "source.json").write_bytes(b"x" * 10)
    head = len(json.dumps(bills)) + 2
    sizes = publish_site.site_sizes(out)
    assert sizes == {
        "static": head + 410,
        "run_max": 310,
        "first_load": head + 100,
    }
    assert publish_site.first_load(out) >= 0.0


def test_the_bench_refuses_the_data_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", "/no/such/data")
    with pytest.raises(SystemExit, match="unset B2P_DATA_DIR"):
        publish_site.measure(draws=1, warm=1)
