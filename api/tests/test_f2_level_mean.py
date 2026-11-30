"""Tests for the level means of the run payload (live test 2026-11-30, fix round F2,
J-SIM heavy-tail note): each scenario's today and bill means are read from the run's
own outcome_draws.parquet, the same draws the median and 80% band come from.

A small hand-made draws file checks the helper; one sample-store run checks get_run.
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p.outcome_draws import OutcomeDraws, read_outcome_draws, write_outcome_draws
from b2p_api import runs
from b2p_api.app import RECORDINGS, Settings
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions


def test_level_means_are_the_mean_of_the_runs_own_draws(tmp_path: Path) -> None:
    today = np.array([0.5, 2.0, 9.0, 1112.0])
    diff = np.array([0.0, 1.0, -1.0, 4.0])
    d = OutcomeDraws(frame_hash="f")
    d.today[("bill-a", "")] = today
    d.diff[("bill-a", "")] = diff
    d.today[("bill-a", "12001")] = today
    d.diff[("bill-a", "12001")] = diff
    d.today[("today", "")] = today
    write_outcome_draws(tmp_path, d)
    got = runs.level_means_of(tmp_path)
    assert set(got) == {"bill-a"}
    assert got["bill-a"].today == pytest.approx(float(today.mean()), rel=1e-15)
    assert got["bill-a"].bill == pytest.approx(float((today + diff).mean()), rel=1e-15)
    assert runs.level_means_of(tmp_path) is got  # cached by file stamp


def test_a_run_without_draws_has_no_level_means(tmp_path: Path) -> None:
    assert runs.level_means_of(tmp_path) == {}


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, with a test-owned assumptions file."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings, data_dir=sample_store, assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def _layers(layers_copy: Path) -> None:
    """Fill the temp layers folder (the run needs its layer manifests)."""


def test_get_run_sends_each_scenarios_level_means(
    client: TestClient,
    run_project: str,
    job_waiter: Callable[..., dict[str, Any]],
    settings: Settings,
) -> None:
    pid = run_project
    res = client.post(f"/api/projects/{pid}/runs", json={"draws": 16, "seed": 3})
    assert res.status_code == 202, res.text
    job = job_waiter(client, res.json()["id"])
    assert job["state"] == "done", job
    run_id = str(job["result"]["run_id"])
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    _, folder, _ = runs.project_run(settings, pid, run_id)
    draws = read_outcome_draws(folder)
    assert draws is not None
    for row in detail["state"]:
        s = row["scenario"]
        t, df = draws.today[(s, "")], draws.diff[(s, "")]
        means = detail["level_means"][s]
        assert means["today"] == pytest.approx(float(t.mean()), rel=1e-12)
        assert means["bill"] == pytest.approx(float((t + df).mean()), rel=1e-12)
