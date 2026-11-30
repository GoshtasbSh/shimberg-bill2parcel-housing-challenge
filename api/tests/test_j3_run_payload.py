"""Tests for the run payload fields added in live-test fix round 1 (job J3): the legacy
stamp of a 1.x run, the not-modeled list, the reasons for missing inputs, the funnel
without the permits median stage, the BPS anchor and the county name.

Runs use the synthetic sample store and a test-owned copy of the illustrative (1.x)
assumptions, as in test_runs.py; the pure helpers are checked on small hand-made inputs.
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p_api import runs
from b2p_api.app import RECORDINGS, Settings, load_settings
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions

REPO = Path(__file__).resolve().parents[2]
RUN = {"draws": 16, "seed": 3}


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


def _run(client: TestClient, pid: str, waiter: Callable[..., dict[str, Any]]) -> str:
    res = client.post(f"/api/projects/{pid}/runs", json=RUN)
    assert res.status_code == 202, res.text
    job = waiter(client, res.json()["id"])
    assert job["state"] == "done", job
    return str(job["result"]["run_id"])


def test_a_real_workspace_runs_the_fitted_v2_set_unless_b2p_assumptions_says_other(
    tmp_path: Path,
) -> None:
    s = load_settings({"B2P_WORKSPACE": str(tmp_path / "ws")})
    assert s.assumptions == (REPO / "assumptions" / "fl-2026q3-v2.yaml").resolve()
    assert runs.assumption_facts(s).major == 2
    other = tmp_path / "x.yaml"
    over = load_settings(
        {"B2P_WORKSPACE": str(tmp_path / "ws"), "B2P_ASSUMPTIONS": str(other)}
    )
    assert over.assumptions == other


def test_a_1x_run_is_stamped_legacy_and_the_stamp_leads_the_warnings(
    client: TestClient,
    run_project: str,
    job_waiter: Callable[..., dict[str, Any]],
) -> None:
    run_id = _run(client, run_project, job_waiter)
    detail = client.get(f"/api/projects/{run_project}/runs/{run_id}").json()
    assert detail["manifest"]["assumptions"]["version"].startswith("1.")
    stamp = detail["legacy_model"]
    # F2 round 2: these settings are sample mode (synthetic fixture data), so the
    # stamp is the sample label, never "rerun on the fitted 2.x set"
    assert stamp and stamp.startswith("Sample data, illustrative 1.x model")
    assert "not a forecast" in stamp and "Rerun" not in stamp
    assert detail["warnings"][0] == stamp


def _manifest(version: str) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(assumptions=SimpleNamespace(id="set", version=version))


def test_a_real_1x_run_keeps_the_legacy_stamp_and_sample_mode_gets_its_own() -> None:
    real = runs.legacy_model_of(_manifest("1.13.1"), sample=False)
    assert real and "legacy provisional take-up, not fitted" in real.lower()
    assert "far below" in real and "BPS" in real and "Rerun" in real
    sample = runs.legacy_model_of(_manifest("1.13.1"), sample=True)
    assert sample and sample.startswith("Sample data, illustrative 1.x model")
    assert "set 1.13.1" in sample and "far below" not in sample
    for mode in (False, True):
        assert runs.legacy_model_of(_manifest("2.0.0"), sample=mode) is None


def test_the_funnel_has_no_permits_median_stage_and_the_value_is_kept_apart(
    client: TestClient,
    run_project: str,
    job_waiter: Callable[..., dict[str, Any]],
) -> None:
    pid = run_project
    run_id = _run(client, pid, job_waiter)
    funnel = client.get(f"/api/projects/{pid}/runs/{run_id}/funnel?scenario={pid}")
    names = [f["name"] for f in funnel.json()]
    assert names and runs.LAST_STAGE not in names
    detail = client.get(f"/api/projects/{pid}/runs/{run_id}").json()
    for row in detail["state"]:
        assert runs.LAST_STAGE not in [f["name"] for f in row["funnel"]]
    assert isinstance(detail["bill_permits_median"][pid], int)


def test_a_modeled_bill_is_not_listed_as_not_modeled(
    client: TestClient,
    run_project: str,
    job_waiter: Callable[..., dict[str, Any]],
) -> None:
    run_id = _run(client, run_project, job_waiter)
    detail = client.get(f"/api/projects/{run_project}/runs/{run_id}").json()
    assert detail["not_modeled"] == []


def test_a_bill_whose_every_approved_clause_is_not_simulated_is_not_modeled() -> None:
    rules = {
        "b": {
            "approved": ["r1", "r2"],
            "not_simulated": [
                {"id": "r1", "field": "county", "clause": "Section 1, 125.022(9)"},
                {"id": "r2", "field": "municipality", "clause": "Section 2"},
            ],
        },
        "c": {
            "approved": ["r1", "r2"],
            "not_simulated": [{"id": "r1", "field": "county", "clause": "s.1"}],
        },
    }
    rows = runs.not_modeled_of(rules)
    assert [r.scenario for r in rows] == ["b"]
    (row,) = rows
    assert row.approved == 2
    assert [(c["id"], c["field"], c["clause"]) for c in row.clauses] == [
        ("r1", "county", "Section 1, 125.022(9)"),
        ("r2", "municipality", "Section 2"),
    ]


def test_missing_input_reasons_count_parcels_per_not_found_field(
    tmp_path: Path,
) -> None:
    path = tmp_path / "options.parquet"
    pq.write_table(
        pa.table(
            {
                "co_no": [11, 11, 11, 11, 11],
                "parcel_id": ["a", "a", "b", "c", "d"],
                "in_scope": [True, True, True, True, False],
                "status_bill": ["missing_inputs"] * 4 + ["missing_inputs"],
                "missing": [
                    "baseline lot_coverage_max NOT FOUND (other), baseline "
                    "approval_by_right NOT FOUND (other)",
                    "baseline lot_coverage_max NOT FOUND (other)",
                    "use_code, living_area",
                    None,
                    "baseline lot_coverage_max NOT FOUND (other)",
                ],
            }
        ),
        path,
    )
    got = runs.missing_reasons_of([path])
    assert got == [
        ("approval_by_right", 1),
        ("living_area", 1),
        ("lot_coverage_max", 1),
        ("not recorded", 1),
        ("use_code", 1),
    ]


def test_the_bps_anchor_is_read_from_the_runs_own_ceiling_line(tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    log.write_text(
        "run x: counties 11\n"
        "demand ceiling 12001: 2,329.6 units per year (binding: observed; BEBR "
        "identity 1,374.5; observed BPS 2021-2025 11,648 over L = 5)\n",
        encoding="utf-8",
    )
    (a,) = runs.bps_anchors_of(log)
    assert (a.county_fips, a.first_year, a.last_year, a.units) == (
        "12001",
        2021,
        2025,
        11648,
    )
    assert a.per_year == pytest.approx(2329.6)
    assert a.ceiling_binding == "observed"
    assert a.source_urls == [
        f"https://www2.census.gov/econ/bps/County/co{y}a.txt" for y in range(2021, 2026)
    ]
    log.write_text("demand ceiling 12001: 9.0 units per year (binding: bebr; x)\n")
    assert runs.bps_anchors_of(log) == []


def test_county_rows_carry_the_census_county_name(
    client: TestClient,
    run_project: str,
    job_waiter: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = run_project
    run_id = _run(client, pid, job_waiter)
    url = f"/api/projects/{pid}/runs/{run_id}/counties"
    # the synthetic sample store has no counties-census layer: no name, no refusal
    (row,) = client.get(url, params={"scenario": pid}).json()
    assert (row["county_fips"], row["county_name"]) == ("12001", None)
    # a store with the layer (real Alachua: counties view name "Alachua")
    monkeypatch.setattr(runs, "_county_names", lambda s: {"12001": "Alachua"})
    (row,) = client.get(url, params={"scenario": pid}).json()
    assert (row["county_fips"], row["county_name"]) == ("12001", "Alachua")


def test_a_bill_with_no_approved_clause_is_not_modeled_too() -> None:
    """F2 round 2 (BUG-31 low): 0 approved clauses would show a 0-to-0 headline."""
    rules = {
        "empty": {"approved": [], "not_simulated": []},
        "ok": {"approved": ["r1"], "not_simulated": []},
        "older": {"not_simulated": []},  # no approved list recorded: left alone
    }
    rows = runs.not_modeled_of(rules)
    assert [(r.scenario, r.approved, r.clauses) for r in rows] == [("empty", 0, [])]
