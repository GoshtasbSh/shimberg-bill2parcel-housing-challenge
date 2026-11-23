"""Tests of the statewide-job refusal on an exposed bind (ARCH-24 (f), gate 5.8, V27
WP2b): when the bind host is not loopback, a job that would cover any county beyond
Alachua (CO_NO 11) answers 403 statewide_not_on_exposed_server before anything is
queued, on every job route of main (run, layer refresh, sensitivity, calibrate, variant). A
loopback statewide server and an exposed Alachua job are not blocked. Session V27
made them before the code; passwords and hashes are fixture values."""

import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from argon2 import PasswordHasher
from b2p_api import exports, runs
from b2p_api.app import Settings, create_app
from fastapi.testclient import TestClient

USER = "fixture-user"
PASSWORD = "fixture-password-not-real"  # noqa: S105 (test fixture)
HOST = "bill2parcel.example.org"
ALL_INTERFACES = "0.0.0.0"  # noqa: S104 (the exposed bind under test)
CODE = "statewide_not_on_exposed_server"
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


@pytest.fixture
def exposed(settings: Settings, tmp_path: Path) -> Settings:
    """A statewide server (counties beyond 11) on an exposed, logged-in, TLS bind."""
    creds = tmp_path / "creds" / "users.json"
    creds.parent.mkdir()
    creds.write_text(json.dumps({"users": {USER: HASHER.hash(PASSWORD)}}))
    os.chmod(creds, 0o600)
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert.write_text("fixture cert\n", encoding="utf-8")
    key.write_text("fixture key\n", encoding="utf-8")
    os.chmod(key, 0o600)
    return replace(
        settings,
        counties=(1, 11),
        bind_host=ALL_INTERFACES,
        credentials=creds,
        tls_cert=cert,
        tls_key=key,
        public_origin=f"https://{HOST}",
        trusted_hosts=(HOST,),
    )


def _client(s: Settings, host: str = HOST) -> TestClient:
    c = TestClient(
        create_app(s), base_url=f"https://{host}", headers={"X-B2P-Client": "app"}
    )
    return c


def _login(c: TestClient) -> None:
    r = c.post("/api/login", json={"user": USER, "password": PASSWORD})
    assert r.status_code == 204, r.text


def _no_jobs(c: TestClient) -> None:
    assert c.get("/api/jobs").json() == []  # nothing was queued


@pytest.mark.parametrize("counties", [[1], [1, 11], None])
def test_an_exposed_statewide_run_is_refused_before_anything_is_queued(
    exposed: Settings, counties: list[int] | None
) -> None:
    # None: the run takes the server's counties (1 and 11), so it is statewide too
    body: dict[str, Any] = {"rules_version": "1.0.0"}
    if counties is not None:
        body["counties"] = counties
    with _client(exposed) as c:
        _login(c)
        r = c.post("/api/projects/p1/runs", json=body)
        assert r.status_code == 403, r.text
        assert r.json()["code"] == CODE
        _no_jobs(c)


def test_an_exposed_alachua_run_is_not_refused_as_statewide(exposed: Settings) -> None:
    with _client(exposed) as c:
        _login(c)
        r = c.post("/api/projects/p1/runs", json={"counties": [11]})
        assert r.json().get("code") != CODE  # it fails later: no such project


def test_a_loopback_statewide_server_is_not_blocked(settings: Settings) -> None:
    local = replace(settings, counties=(1, 11))
    with _client(local, host="127.0.0.1") as c:
        r = c.post("/api/projects/p1/runs", json={"counties": [1]})
        assert r.json().get("code") != CODE


@pytest.mark.parametrize(("counties", "refused"), [([1], True), ([11], False)])
def test_an_exposed_statewide_layer_refresh_is_refused(
    exposed: Settings, counties: list[int], refused: bool
) -> None:
    with _client(exposed) as c:
        _login(c)
        r = c.post("/api/layers/zoning-rules/refresh", json={"counties": counties})
        assert (r.json().get("code") == CODE) is refused, r.text
        if refused:
            assert r.status_code == 403
            _no_jobs(c)


def _run_of(counties: list[int]) -> SimpleNamespace:
    return SimpleNamespace(counties=counties)


@pytest.mark.parametrize(("counties", "refused"), [([1, 11], True), ([11], False)])
def test_an_exposed_sensitivity_job_on_a_statewide_run_is_refused(
    exposed: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counties: list[int],
    refused: bool,
) -> None:
    monkeypatch.setattr(runs, "project_run", lambda *a: (None, tmp_path, None))
    monkeypatch.setattr(runs, "read_manifest", lambda folder: _run_of(counties))
    monkeypatch.setattr(runs, "_is_2x", lambda folder: False)
    with _client(exposed) as c:
        _login(c)
        r = c.post("/api/projects/p1/runs/r1/sensitivity")
        if refused:
            assert r.status_code == 403 and r.json()["code"] == CODE
            _no_jobs(c)
        else:
            assert r.json()["code"] == "not_a_2x_run"  # the route went on


@pytest.mark.parametrize(("counties", "refused"), [([1, 11], True), ([11], False)])
def test_an_exposed_calibrate_job_on_a_statewide_run_is_refused(
    exposed: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counties: list[int],
    refused: bool,
) -> None:
    monkeypatch.setattr(exports.store, "read_project", lambda *a: None)
    monkeypatch.setattr(exports, "run_dir", lambda *a: tmp_path)
    monkeypatch.setattr(exports, "read_manifest", lambda folder: _run_of(counties))
    with _client(exposed) as c:
        _login(c)
        r = c.post("/api/projects/p1/runs/r1/calibrate")
        if refused:
            assert r.status_code == 403 and r.json()["code"] == CODE
            _no_jobs(c)
        else:
            assert r.status_code == 202  # queued: an Alachua run may calibrate


@pytest.mark.parametrize(("counties", "refused"), [([1, 11], True), ([11], False)])
def test_an_exposed_variant_job_on_a_statewide_run_is_refused(
    exposed: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    counties: list[int],
    refused: bool,
) -> None:
    """The variants route (V25b) queues a whole new run of the parent's counties, so
    an exposed bind refuses it for a statewide parent like every other job route."""
    monkeypatch.setattr(runs, "project_run", lambda *a: (None, tmp_path, None))
    monkeypatch.setattr(runs, "read_manifest", lambda folder: _run_of(counties))
    with _client(exposed) as c:
        _login(c)
        r = c.post(
            "/api/projects/p1/runs/r1/variants", json={"layers": "-zoning-verified"}
        )
        if refused:
            assert r.status_code == 403 and r.json()["code"] == CODE
            _no_jobs(c)
        else:
            assert r.status_code == 202  # queued: an Alachua parent may vary
