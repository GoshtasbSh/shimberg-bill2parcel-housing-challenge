"""A3 audit (lead, 2026-11-22): on a local (loopback) server the job routes that rerun a
run's own counties (variant, sensitivity, calibrate) refuse a run whose counties are
not all the server's counties (Alachua unless B2P_STATEWIDE=1 at start), as the runs
route does for its body; and a layer refresh refuses a layer that lists a single
download over 100 MB (CLAUDE.md: ask first). Session V20-alachua made them; every
value is synthetic.
"""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from b2p_api import exports, runs
from b2p_api.app import Settings, create_app
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]


def _client(s: Settings) -> TestClient:
    return TestClient(
        create_app(s), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    )


def _run_of(counties: list[int]) -> SimpleNamespace:
    return SimpleNamespace(counties=counties)


def _no_jobs(c: TestClient) -> None:
    assert c.get("/api/jobs").json() == []


@pytest.mark.parametrize(("counties", "refused"), [([1, 11], True), ([11], False)])
def test_a_variant_or_sensitivity_job_of_another_county_is_refused_locally(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counties: list[int],
    refused: bool,
) -> None:
    monkeypatch.setattr(runs, "project_run", lambda *a: (None, tmp_path, None))
    monkeypatch.setattr(runs, "read_manifest", lambda folder: _run_of(counties))
    monkeypatch.setattr(runs, "_is_2x", lambda folder: False)
    with _client(settings) as c:
        r = c.post("/api/projects/p1/runs/r1/sensitivity")
        assert (r.json().get("code") == "county_not_allowed") is refused, r.text
        if refused:
            assert r.status_code == 400
            _no_jobs(c)
        else:
            assert r.json()["code"] == "not_a_2x_run"  # the route went on
        r = c.post(
            "/api/projects/p1/runs/r1/variants", json={"layers": "-zoning-verified"}
        )
        assert (r.json().get("code") == "county_not_allowed") is refused, r.text


@pytest.mark.parametrize(("counties", "refused"), [([1], True), ([11], False)])
def test_a_calibrate_job_of_another_county_is_refused_locally(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counties: list[int],
    refused: bool,
) -> None:
    monkeypatch.setattr(exports.store, "read_project", lambda *a: None)
    monkeypatch.setattr(exports, "run_dir", lambda *a: tmp_path)
    monkeypatch.setattr(exports, "read_manifest", lambda folder: _run_of(counties))
    with _client(settings) as c:
        r = c.post("/api/projects/p1/runs/r1/calibrate")
        got = r.json().get("code") if r.status_code >= 400 else None
        assert (got == "county_not_allowed") is refused, r.text


def test_a_layer_refresh_refuses_a_download_over_100_mb(settings: Settings) -> None:
    big = settings.layers_dir / "nal-prior-dor"
    big.mkdir()
    for name in ("manifest.yaml", "fetch.py"):
        shutil.copy2(REPO / "layers" / "nal-prior-dor" / name, big / name)
    with _client(settings) as c:
        r = c.post("/api/layers/nal-prior-dor/refresh", json={"counties": [11]})
        assert r.status_code == 409, r.text
        body = r.json()
        assert body["code"] == "refresh_refused" and "100 MB" in body["reason"]
        _no_jobs(c)
