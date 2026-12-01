"""Tests for the layer routes: the list, add, remove with dependents and refresh job.

Session 08 made them. Every test works on a temp copy of three repo manifests plus a
fake layer whose fetch writes three rows locally, so nothing is downloaded and the
repo layers and data folders are never touched.
"""

import hashlib
import os
import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from b2p.public import layer_dir
from b2p_api import layers, store
from b2p_api.app import REPO, Settings
from b2p_api.jobs import JobContext
from fastapi.testclient import TestClient

FAKE = "fake-points"
FORM: dict[str, Any] = {
    "name": "New open layer",
    "id": "new-open-layer",
    "source_url": "https://example.org/data.zip",
    "license": "public domain",
    "join_key": "parcel_id",
    "fields": ["parcel_id"],
    "consumer_steps": ["map"],
    "refresh_cadence": "yearly",
}


def _tree_hash(root: Path) -> str:
    """Hash every file name and content under root, __pycache__ left out."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or not path.is_file():
            continue
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


@pytest.fixture(scope="module")
def repo_layers_hash() -> str:
    """The hash of <repo>/layers taken before the first layer test of this file."""
    return _tree_hash(REPO / "layers")


@pytest.fixture(autouse=True)
def _layers(repo_layers_hash: str, layers_copy: Path) -> Path:
    return layers_copy


def wait(client: TestClient, job_id: str, timeout_s: float = 30.0) -> dict[str, Any]:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed"):
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish")


def listed(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/api/layers")
    assert response.status_code == 200
    return {layer["id"]: layer for layer in response.json()}


def refresh(client: TestClient, layer_id: str = FAKE, counties: Any = None) -> Any:
    body = {"counties": [11] if counties is None else counties}
    return client.post(f"/api/layers/{layer_id}/refresh", json=body)


@pytest.fixture
def held(client: TestClient) -> Iterator[threading.Event]:
    """Keep the one worker busy with a job that waits on the yielded event."""
    event = threading.Event()

    def work(_: JobContext) -> dict[str, str]:
        event.wait(10)
        return {}

    client.app.state.runner.submit("compile", None, work)  # type: ignore[attr-defined]
    yield event
    event.set()


def test_listing_layers_shows_status_snapshot_and_steps(client: TestClient) -> None:
    found = listed(client)
    assert list(found) == [
        "counties-census",
        "zoning-verified",
        "property-insurance",
        FAKE,
        "zoning-rules",  # V12: the conftest fixture layer holding the test baseline
    ]
    counties = found["counties-census"]
    assert counties["status"] == "connected"
    assert counties["snapshot"]["rows"] == 67
    assert counties["coverage"] == "statewide"
    assert counties["steps"] == ["map", "scope", "eligibility"]
    assert counties["has_data"] is False
    assert counties["known_limits"]
    assert found["property-insurance"]["status"] == "proposed"
    assert found[FAKE]["snapshot"] is None


def test_each_listed_layer_carries_its_source_url_and_licence(
    client: TestClient, settings: Settings
) -> None:
    """V28b W4-1 (lead 2026-11-22): the Data page's Source column shows the layer's
    own source_url host, never an invented publisher, so the listing carries the
    manifest's source_url and licence (None when the layer has no manifest)."""
    import yaml

    for lid, row in listed(client).items():
        path = settings.layers_dir / lid / "manifest.yaml"
        if not path.is_file() or row["status"] in ("missing", "invalid"):
            assert row["source_url"] is None and row["license"] is None, lid
            continue
        m = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert row["source_url"] == m.get("source_url"), lid
        assert row["license"] == m.get("license"), lid


def test_each_layer_says_how_its_data_is_collected_and_how_to_fetch_it_again(
    client: TestClient, settings: Settings
) -> None:
    """Team lead live check 2026-11-23: the Data page tells how each layer's data was
    collected (the first paragraph of its fetch.py docstring) and how to fetch it again
    (fetch command, join key, refresh cadence, every source file)."""
    import yaml

    fetch = settings.layers_dir / FAKE / "fetch.py"
    fetch.write_text(
        '"""Fetches the fake points\nfrom a synthetic file.\n\nMore detail."""\n'
        + fetch.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    rows = listed(client)
    assert rows[FAKE]["collection"] == "Fetches the fake points from a synthetic file."
    for lid, row in rows.items():
        path = settings.layers_dir / lid / "manifest.yaml"
        if not path.is_file() or row["status"] in ("missing", "invalid"):
            continue
        m = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert row["fetch_command"] == m.get("fetch_command"), lid
        assert row["join_key"] == m.get("join_key"), lid
        assert row["refresh_cadence"] == m.get("refresh_cadence"), lid
        assert row["source_files"] == m.get("source_files", []), lid
        if not (settings.layers_dir / lid / "fetch.py").is_file():
            assert row["collection"] is None, lid


def test_a_layer_folder_deleted_by_hand_shows_status_missing(
    client: TestClient, layers_copy: Path
) -> None:
    shutil.rmtree(layers_copy / "zoning-verified")
    layer = listed(client)["zoning-verified"]
    assert layer["status"] == "missing"
    assert layer["steps"] == ["map", "eligibility"]
    assert "missing" in layer["problem"]
    assert layer["snapshot"] is None and layer["coverage"] is None


def test_removing_a_layer_returns_its_dependents_and_keeps_its_data(
    client: TestClient, settings: Settings, layers_copy: Path
) -> None:
    kept = settings.data_dir / "zoning-verified" / "co_no=11" / "part.parquet"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"not really parquet")
    response = client.delete("/api/layers/zoning-verified")
    assert response.status_code == 200
    body = response.json()
    assert body["removed"]["layer_id"] == "zoning-verified"
    assert body["removed"]["steps"] == ["map", "eligibility"]
    assert body["removed"]["assumption_keys"] == []
    assert "kept" in body["note"]
    assert kept.read_bytes() == b"not really parquet"
    assert not (layers_copy / "zoning-verified").exists()
    assert "zoning-verified" not in listed(client)


def test_removing_an_unknown_or_non_slug_layer_gives_a_plain_refusal(
    client: TestClient,
) -> None:
    unknown = client.delete("/api/layers/no-such-layer")
    assert unknown.status_code == 404
    assert unknown.json() == {
        "code": "no_layer",
        "reason": "There is no layer no-such-layer.",
        "items": [],
    }
    bad = client.delete("/api/layers/Not_A_Slug")
    assert bad.status_code == 404
    assert bad.json()["reason"] == "There is no layer that id."
    dots = client.delete("/api/layers/..%2Fzoning-verified")
    assert dots.status_code == 404
    assert dots.json()["code"] in ("no_layer", "not_found")


def test_removing_a_symlinked_layer_folder_is_refused_and_leaves_its_target(
    client: TestClient, layers_copy: Path, tmp_path: Path
) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    (layers_copy / "linked").symlink_to(target)
    response = client.delete("/api/layers/linked")
    assert response.status_code == 409
    assert response.json()["code"] == "layer_refused"
    assert "symbolic link" in response.json()["reason"]
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_a_removed_layer_is_listed_as_a_blocker_until_accepted_or_added_back(
    client: TestClient, settings: Settings
) -> None:
    assert layers.layer_blockers(settings) == []
    client.delete("/api/layers/zoning-verified")
    assert layers.layer_blockers(settings) == [
        "layer zoning-verified was removed; steps that used it: map, eligibility; "
        "assumption keys that cite it: none"
    ]
    records = client.get("/api/layers/removed").json()
    assert [r["layer_id"] for r in records] == ["zoning-verified"]
    accepted = client.post("/api/layers/removed/zoning-verified/accept")
    assert accepted.status_code == 204
    assert layers.layer_blockers(settings) == []
    again = client.post("/api/layers/removed/zoning-verified/accept")
    assert again.status_code == 404
    assert again.json()["code"] == "no_removed_layer"
    client.delete(f"/api/layers/{FAKE}")
    assert len(layers.layer_blockers(settings)) == 1
    form = FORM | {"id": FAKE, "name": "Fake points again"}
    assert client.post("/api/layers", json=form).status_code == 201
    assert layers.layer_blockers(settings) == []
    assert layers.removed_layers(settings) == []


def test_a_layer_missing_from_its_folder_is_a_blocker(
    client: TestClient, settings: Settings, layers_copy: Path
) -> None:
    shutil.rmtree(layers_copy / "zoning-verified")
    assert layers.layer_blockers(settings) == [
        "layer zoning-verified is missing; steps that used it: map, eligibility; "
        "assumption keys that cite it: none"
    ]


def test_adding_a_layer_returns_it_as_proposed_or_stale(client: TestClient) -> None:
    response = client.post("/api/layers", json=FORM)
    assert response.status_code == 201
    assert response.json()["id"] == "new-open-layer"
    assert response.json()["status"] == "proposed"
    assert listed(client)["new-open-layer"]["steps"] == ["map"]


def test_adding_a_layer_with_a_bad_license_is_refused_with_the_engine_reason(
    client: TestClient, layers_copy: Path
) -> None:
    form = FORM | {"license": "proprietary, all rights reserved"}
    response = client.post("/api/layers", json=form)
    assert response.status_code == 409
    assert response.json()["code"] == "license_refused"
    assert "free_path" in response.json()["reason"]
    assert not (layers_copy / "new-open-layer").exists()


def test_adding_a_layer_with_an_existing_id_is_refused(client: TestClient) -> None:
    response = client.post("/api/layers", json=FORM | {"id": "counties-census"})
    assert response.status_code == 409
    assert response.json()["code"] == "layer_exists"
    assert "already exists" in response.json()["reason"]


def test_adding_a_layer_with_an_unknown_field_is_refused(client: TestClient) -> None:
    response = client.post("/api/layers", json=FORM | {"status": "connected"})
    assert response.status_code == 422
    assert response.json()["code"] == "bad_request"


def test_refreshing_the_fake_layer_for_county_11_ends_done_and_rebuilds_the_store(
    client: TestClient, settings: Settings
) -> None:
    response = refresh(client)
    assert response.status_code == 202
    job = wait(client, response.json()["id"])
    assert job["state"] == "done", job
    assert [s["name"] for s in job["steps"]] == ["fetch", "build store"]
    assert job["steps"][0]["count"] == 3
    assert (settings.data_dir / "b2p.duckdb").is_file()
    layer = listed(client)[FAKE]
    assert layer["has_data"] is True
    assert layer["status"] == "partial"
    assert layer["snapshot"]["rows"] == 3


def test_each_layer_says_when_its_data_was_fetched_from_data_lock(
    client: TestClient,
) -> None:
    """Live test 2026-11-30 BUG-27: the Data page shows "Fetched on" beside the
    source date. fetched_at is the fetch time data.lock recorded for the layer, None
    when data.lock has no row for it (never guessed)."""
    import datetime as dt

    before = dt.datetime.now(dt.UTC).replace(microsecond=0)
    assert all(row["fetched_at"] is None for row in listed(client).values())
    job = wait(client, refresh(client).json()["id"])
    assert job["state"] == "done", job
    rows = listed(client)
    got = dt.datetime.fromisoformat(rows[FAKE]["fetched_at"].replace("Z", "+00:00"))
    assert before <= got <= dt.datetime.now(dt.UTC)
    assert all(r["fetched_at"] is None for lid, r in rows.items() if lid != FAKE)


def test_refreshing_for_a_county_outside_the_sample_is_refused_with_county_not_allowed(
    client: TestClient,
) -> None:
    for counties in ([12], [11, 12]):
        response = refresh(client, counties=counties)
        assert response.status_code == 400
        assert response.json()["code"] == "county_not_allowed"
        assert response.json()["reason"] == (
            "Only the sample county can be fetched (data rule)."
        )
    assert client.get("/api/jobs").json() == []


def test_refreshing_with_no_counties_is_refused_so_statewide_never_runs(
    client: TestClient,
) -> None:
    for body in ({"counties": []}, {}):
        response = client.post(f"/api/layers/{FAKE}/refresh", json=body)
        assert response.status_code in (400, 422)
        assert response.json()["code"] in ("county_not_allowed", "bad_request")
    assert client.get("/api/jobs").json() == []


def test_refreshing_a_proposed_layer_is_refused_with_the_engine_reason(
    client: TestClient,
) -> None:
    response = refresh(client, "property-insurance")
    assert response.status_code == 409
    assert response.json()["code"] == "refresh_refused"
    assert response.json()["reason"] == "Cannot fetch 'property-insurance': proposed."
    unknown = refresh(client, "no-such-layer")
    assert unknown.status_code == 409
    assert unknown.json()["code"] == "refresh_refused"


def test_a_refresh_writes_parquet_only_under_settings_data_dir(
    client: TestClient, settings: Settings
) -> None:
    repo_data = REPO / "data"

    def top_level() -> dict[str, int]:
        if not repo_data.is_dir():
            return {}
        return {e.name: e.stat().st_mtime_ns for e in os.scandir(repo_data)}

    before = top_level()
    job = wait(client, refresh(client).json()["id"])
    assert job["state"] == "done", job
    # Session V03: a fetch writes an immutable object that data/current points at.
    folder = layer_dir(FAKE, settings.data_dir)
    assert folder.is_relative_to(settings.data_dir / "objects" / FAKE)
    assert (folder / "co_no=11" / "part.parquet").is_file()
    assert not (repo_data / FAKE).exists()
    assert top_level() == before


def test_a_refresh_closes_the_cached_store_connection(client: TestClient) -> None:
    before = store.store_generation
    job = wait(client, refresh(client).json()["id"])
    assert job["state"] == "done", job
    assert store.store_generation == before + 1


def test_a_failed_refresh_also_closes_the_cached_store_connection(
    client: TestClient, layers_copy: Path
) -> None:
    (layers_copy / FAKE / "fetch.py").write_text(
        "from b2p.download import ManualStepsNeeded\n\n\n"
        "def fetch(out_dir, counties=None):\n"
        "    raise ManualStepsNeeded('place the file by hand')\n",
        encoding="utf-8",
    )
    before = store.store_generation
    job = wait(client, refresh(client).json()["id"])
    assert job["state"] == "failed"
    assert job["error"]["code"] == "manual_steps"
    assert job["error"]["reason"] == "Place the file by hand."
    assert store.store_generation == before + 1


def test_a_layer_whose_fetch_script_is_gone_ends_failed_with_refresh_refused(
    client: TestClient, layers_copy: Path
) -> None:
    (layers_copy / FAKE / "fetch.py").unlink()
    job = wait(client, refresh(client).json()["id"])
    assert job["state"] == "failed"
    assert job["error"]["code"] == "refresh_refused"
    assert "fetch.py not found" in job["error"]["reason"]


def test_two_refreshes_of_one_layer_back_to_back_both_end_done(
    client: TestClient, held: threading.Event
) -> None:
    first, second = refresh(client).json(), refresh(client).json()
    assert (first["position"], second["position"]) == (2, 3)
    held.set()
    assert wait(client, first["id"])["state"] == "done"
    assert wait(client, second["id"])["state"] == "done"


def test_removing_a_layer_while_its_refresh_is_queued_is_refused_as_busy(
    client: TestClient, held: threading.Event
) -> None:
    job = refresh(client).json()
    response = client.delete(f"/api/layers/{FAKE}")
    assert response.status_code == 409
    assert response.json()["code"] == "layer_busy"
    held.set()
    assert wait(client, job["id"])["state"] == "done"
    assert client.delete(f"/api/layers/{FAKE}").status_code == 200


def test_removing_a_layer_lists_assumption_keys_from_the_settings_assumptions_folder(
    client: TestClient, settings: Settings
) -> None:
    settings.assumptions.parent.joinpath("extra.yaml").write_text(
        "assumptions:\n"
        "  - key: fake_points_share\n"
        "    source: {kind: layer, ref: fake-points, verified: false}\n",
        encoding="utf-8",
    )
    response = client.delete(f"/api/layers/{FAKE}")
    assert response.status_code == 200
    assert response.json()["removed"]["assumption_keys"] == ["fake_points_share"]
    assert layers.layer_blockers(settings) == [
        "layer fake-points was removed; steps that used it: map, eligibility; "
        "assumption keys that cite it: fake_points_share"
    ]


def test_a_broken_layer_index_is_refused_plainly_and_blocks_runs(
    client: TestClient, settings: Settings, layers_copy: Path
) -> None:
    (layers_copy / "index.yaml").write_text("layers: [{id: Bad Id}]\n", "utf-8")
    response = client.get("/api/layers")
    assert response.status_code == 409
    assert response.json()["code"] == "layers_unreadable"
    assert response.json()["items"]
    blockers = layers.layer_blockers(settings)
    assert len(blockers) == 1
    assert blockers[0].startswith("The layer index cannot be read")


def test_the_api_never_touches_the_repo_layers_folder(repo_layers_hash: str) -> None:
    assert _tree_hash(REPO / "layers") == repo_layers_hash
