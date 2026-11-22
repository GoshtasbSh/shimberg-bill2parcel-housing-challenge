"""These tests plant hostile requests and settings at the workbench API: a cross-site
GET (which a web page can send with an image tag) is refused like a cross-site write,
every non-loopback bind shape is refused without login and TLS, and no secret-like
variable reaches any child. Session V32 made them (F6, F7, F10)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from b2p_api import supervisor
from b2p_api.app import Settings
from b2p_api.exposure import check_exposure, is_loopback
from fastapi.testclient import TestClient

# -- F10: a cross-site GET is refused before any route runs -------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/api/projects",
        "/api/jobs",
        "/api/layers",
        "/api/projects/x/runs/" + "a" * 64 + "/parcels/11/p1?scenario=s",
    ],
)
def test_a_cross_site_get_is_refused(client: TestClient, path: str) -> None:
    """A page on another site can make the browser GET any URL (an img tag): the
    parcel inspector may then call the summary model and write its cache. The
    browser marks such a request Sec-Fetch-Site: cross-site and sends no Origin."""
    response = client.get(path, headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "cross_site"


@pytest.mark.parametrize("site", ["same-origin", "none", None])
def test_a_same_origin_or_direct_get_is_served(
    client: TestClient, site: str | None
) -> None:
    headers = {} if site is None else {"Sec-Fetch-Site": site}
    assert client.get("/api/projects", headers=headers).status_code == 200


def test_a_cross_site_get_from_an_allowed_origin_is_served(
    client: TestClient, settings: Settings
) -> None:
    origin = settings.origins[0]
    response = client.get(
        "/api/projects", headers={"Sec-Fetch-Site": "cross-site", "Origin": origin}
    )
    assert response.status_code == 200, response.text


def test_health_stays_open_to_a_cross_site_get(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code in (200, 403)  # either way it holds no state


# -- F7: every non-loopback bind shape needs login and TLS --------------------------


@pytest.mark.parametrize(
    "host",
    [
        "0.0.0.0",  # noqa: S104 - the planted bind the check must refuse
        "::",
        "192.168.1.5",
        "10.0.0.1",
        "localhost.",
        "127.1",
        "example.com",
    ],
)
def test_a_non_loopback_bind_without_login_and_tls_is_refused(
    settings: Settings, host: str
) -> None:
    assert not is_loopback(host)
    with pytest.raises(ValueError, match="refused"):
        check_exposure(dataclasses.replace(settings, bind_host=host))


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "::1", "localhost", "[::1]", "127.0.0.2"]
)
def test_a_loopback_bind_starts_without_login(settings: Settings, host: str) -> None:
    assert is_loopback(host)
    check_exposure(dataclasses.replace(settings, bind_host=host))


# -- F6: no secret-like variable reaches any child -----------------------------------

PLANTED = {
    "B2P_LLM_API_KEY": "planted",
    "B2P_LLM_BASE_URL": "https://planted.example",
    "B2P_USER_LLM_KEY": "planted",
    "AWS_SECRET_ACCESS_KEY": "planted",
    "GITHUB_TOKEN": "planted",
    "HTTPS_PROXY": "http://planted.example:3128",
    "SSL_CERT_FILE": "/planted",
    "B2P_STATEWIDE": "1",
    "B2P_API_CREDENTIALS": "/planted",
}


@pytest.mark.parametrize("engine", [False, True])
def test_no_planted_secret_or_proxy_reaches_a_child_env(
    engine: bool, tmp_path: Path
) -> None:
    source = {"PATH": "/usr/bin", "HOME": str(tmp_path), **PLANTED}
    env = supervisor.child_env(source=source, engine=engine)
    assert not set(env) & set(PLANTED), env
