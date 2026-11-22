"""Tests of the workbench exposure rules (ARCH-24, AM4', D-4.12). Session V27 WP2a wrote
them before the code: the server refuses a non-loopback bind without a login credential
and TLS, every API call needs a login once a credential file is set, the session cookie
is HttpOnly, Secure and SameSite=Strict, login and live evaluate are rate limited,
and on an exposed bind compile routes return 403, wildcard hosts refuse start and
CORS allows only the public origin. Passwords and hashes here are fixture values
made in the test.
"""

import json
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from argon2 import PasswordHasher
from b2p_api import exposure
from b2p_api.app import (
    ENGINE_DIR_VARS,
    TRUSTED_HOSTS,
    Settings,
    create_app,
    load_settings,
)
from fastapi.testclient import TestClient

FIXTURE_USER = "fixture-user"
FIXTURE_PASSWORD = "fixture-password-not-real"  # noqa: S105 (test fixture)
PUBLIC = "https://bill2parcel.example.org"
ALL_INTERFACES = "0.0.0.0"  # noqa: S104 (the exposed bind under test)
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


@pytest.fixture
def creds(tmp_path: Path) -> Path:
    path = tmp_path / "creds" / "users.json"
    path.parent.mkdir()
    users = {FIXTURE_USER: HASHER.hash(FIXTURE_PASSWORD)}
    path.write_text(json.dumps({"users": users}), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


@pytest.fixture
def tls(tmp_path: Path) -> tuple[Path, Path]:
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert.write_text("fixture cert\n", encoding="utf-8")
    key.write_text("fixture key\n", encoding="utf-8")
    os.chmod(key, 0o600)
    return cert, key


def _client(s: Settings, host: str = "127.0.0.1") -> TestClient:
    return TestClient(
        create_app(s), base_url=f"https://{host}", headers={"X-B2P-Client": "app"}
    )


def _login(c: TestClient, password: str = FIXTURE_PASSWORD) -> int:
    r = c.post("/api/login", json={"user": FIXTURE_USER, "password": password})
    return int(r.status_code)


# start rules --------------------------------------------------------------------------


def test_default_settings_bind_loopback_and_hosts_from_config() -> None:
    s = load_settings({})
    assert s.bind_host == "127.0.0.1"
    assert s.trusted_hosts == TRUSTED_HOSTS
    s2 = load_settings({"B2P_API_TRUSTED_HOSTS": "127.0.0.1, localhost, ::1"})
    assert s2.trusted_hosts == ("127.0.0.1", "localhost", "::1")


@pytest.mark.parametrize("host", [ALL_INTERFACES, "192.168.1.20", "::", "example.org"])
def test_start_refused_on_non_loopback_without_credential_and_tls(
    settings: Settings, creds: Path, tls: tuple[Path, Path], host: str
) -> None:
    bare = replace(settings, bind_host=host, public_origin=PUBLIC)
    with pytest.raises(ValueError, match="credential"):
        create_app(bare)
    no_tls = replace(bare, credentials=creds)
    with pytest.raises(ValueError, match="TLS"):
        create_app(no_tls)
    no_cred = replace(bare, tls_cert=tls[0], tls_key=tls[1])
    with pytest.raises(ValueError, match="credential"):
        create_app(no_cred)
    create_app(replace(no_tls, tls_cert=tls[0], tls_key=tls[1]))


def test_exposed_start_needs_an_https_public_origin(
    settings: Settings, creds: Path, tls: tuple[Path, Path]
) -> None:
    s = replace(
        settings,
        bind_host=ALL_INTERFACES,
        credentials=creds,
        tls_cert=tls[0],
        tls_key=tls[1],
    )
    with pytest.raises(ValueError, match="public origin"):
        create_app(s)
    with pytest.raises(ValueError, match="https"):
        create_app(replace(s, public_origin="http://bill2parcel.example.org"))


@pytest.mark.parametrize("hosts", [("*",), ("127.0.0.1", "*.example.org")])
def test_wildcard_trusted_host_refuses_start(
    settings: Settings, hosts: tuple[str, ...]
) -> None:
    with pytest.raises(ValueError, match="wildcard"):
        create_app(replace(settings, trusted_hosts=hosts))
    with pytest.raises(ValueError, match="wildcard"):
        load_settings({"B2P_API_TRUSTED_HOSTS": ",".join(hosts)})


def test_credential_file_readable_by_others_or_inside_repo_is_refused(
    settings: Settings, creds: Path
) -> None:
    os.chmod(creds, 0o644)
    with pytest.raises(ValueError, match="readable"):
        create_app(replace(settings, credentials=creds))
    inside = exposure.REPO / "engine" / "users.json"
    with pytest.raises(ValueError, match="outside the repo"):
        exposure.check_credential_path(inside)


def test_credential_file_with_a_non_argon2id_hash_is_refused(
    settings: Settings, creds: Path
) -> None:
    creds.write_text(json.dumps({"users": {"u": "plain"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="argon2id"):
        create_app(replace(settings, credentials=creds))


# login and cookies --------------------------------------------------------------------


def test_401_without_login_and_health_stays_open(
    settings: Settings, creds: Path
) -> None:
    with _client(replace(settings, credentials=creds)) as c:
        assert c.get("/api/health").status_code == 200
        r = c.get("/api/projects")
        assert r.status_code == 401
        assert r.json()["code"] == "login_required"
        assert _login(c, "wrong-password") == 401
        assert c.get("/api/projects").status_code == 401


def test_login_sets_strict_cookie_and_unlocks_the_api(
    settings: Settings, creds: Path
) -> None:
    with _client(replace(settings, credentials=creds)) as c:
        r = c.post(
            "/api/login", json={"user": FIXTURE_USER, "password": FIXTURE_PASSWORD}
        )
        assert r.status_code == 204
        cookie = r.headers["set-cookie"]
        assert cookie.startswith(f"{exposure.COOKIE}=")
        flags = {p.strip().lower() for p in cookie.split(";")[1:]}
        assert {"httponly", "secure", "samesite=strict", "path=/"} <= flags
        assert c.get("/api/projects").status_code == 200
        assert c.post("/api/logout").status_code == 204
        assert c.get("/api/projects").status_code == 401


def test_unknown_user_and_forged_cookie_are_refused(
    settings: Settings, creds: Path
) -> None:
    with _client(replace(settings, credentials=creds)) as c:
        r = c.post("/api/login", json={"user": "nobody", "password": FIXTURE_PASSWORD})
        assert r.status_code == 401
        c.cookies.set(exposure.COOKIE, "forged-token")
        assert c.get("/api/projects").status_code == 401


def test_cross_site_guard_still_refuses_a_logged_in_write_without_header(
    settings: Settings, creds: Path
) -> None:
    with _client(replace(settings, credentials=creds)) as c:
        assert _login(c) == 204
        r = c.post("/api/projects", json={"name": "x"}, headers={"X-B2P-Client": ""})
        assert r.status_code == 403
        assert r.json()["code"] == "cross_site"


# rate limits --------------------------------------------------------------------------


def test_429_after_the_login_limit(settings: Settings, creds: Path) -> None:
    s = replace(settings, credentials=creds, login_per_min=3)
    with _client(s) as c:
        codes = [_login(c, "wrong-password") for _ in range(3)]
        assert codes == [401, 401, 401]
        r = c.post(
            "/api/login", json={"user": FIXTURE_USER, "password": FIXTURE_PASSWORD}
        )
        assert r.status_code == 429
        assert r.json()["code"] == "rate_limited"
        assert int(r.headers["retry-after"]) >= 1


def test_429_after_the_live_evaluate_limit(settings: Settings, creds: Path) -> None:
    s = replace(settings, credentials=creds, evaluate_per_min=2)
    app = create_app(s)

    @app.get("/api/projects/{pid}/evaluate")
    def fake_evaluate(pid: str) -> dict[str, str]:  # stands in for V25's live evaluate
        return {"pid": pid}

    with TestClient(
        app, base_url="https://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        assert _login(c) == 204
        codes = [c.get("/api/projects/p1/evaluate").status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        assert c.get("/api/projects").status_code == 200


def test_sliding_window_frees_after_a_minute() -> None:
    limiter = exposure.SlidingWindow(limit=2, window_s=60.0)
    assert limiter.hit("a", now=0.0) and limiter.hit("a", now=1.0)
    assert not limiter.hit("a", now=2.0)
    assert limiter.hit("b", now=2.0)
    assert limiter.hit("a", now=61.5)


# exposed bind -------------------------------------------------------------------------


def _exposed(settings: Settings, creds: Path, tls: tuple[Path, Path]) -> Settings:
    return replace(
        settings,
        bind_host=ALL_INTERFACES,
        credentials=creds,
        tls_cert=tls[0],
        tls_key=tls[1],
        public_origin=PUBLIC,
        trusted_hosts=("bill2parcel.example.org",),
    )


def test_exposed_compile_routes_return_403(
    settings: Settings, creds: Path, tls: tuple[Path, Path]
) -> None:
    with _client(_exposed(settings, creds, tls), host="bill2parcel.example.org") as c:
        assert _login(c) == 204
        r = c.post("/api/projects/p1/compile", json={})
        assert r.status_code == 403
        assert r.json()["code"] == "not_on_exposed_server"
        assert c.get("/api/projects/p1/compile/log").status_code == 403


def test_exposed_statewide_job_route_returns_403(
    settings: Settings, creds: Path, tls: tuple[Path, Path]
) -> None:
    """V25 WP3 (ARCH-24 (f), AM4'): statewide jobs are off on an exposed server."""
    with _client(_exposed(settings, creds, tls), host="bill2parcel.example.org") as c:
        assert _login(c) == 204
        r = c.post("/api/projects/p1/amendments/statewide", json={})
        assert r.status_code == 403
        assert r.json()["code"] == "not_on_exposed_server"


def test_loopback_statewide_job_route_is_not_blocked(settings: Settings) -> None:
    with _client(settings) as c:
        r = c.post("/api/projects/p1/amendments/statewide", json={})
        assert r.status_code != 403


def test_loopback_compile_route_is_not_blocked(settings: Settings) -> None:
    with _client(settings) as c:
        assert c.post("/api/projects/p1/compile", json={}).status_code != 403


def test_exposed_cors_allows_only_the_public_origin(
    settings: Settings, creds: Path, tls: tuple[Path, Path]
) -> None:
    with _client(_exposed(settings, creds, tls), host="bill2parcel.example.org") as c:
        pre = {"Access-Control-Request-Method": "POST"}
        bad = c.options(
            "/api/projects", headers={"Origin": "https://evil.example", **pre}
        )
        assert bad.status_code == 400
        assert "access-control-allow-origin" not in bad.headers
        local = c.options(
            "/api/projects", headers={"Origin": "http://localhost:5173", **pre}
        )
        assert "access-control-allow-origin" not in local.headers
        good = c.options("/api/projects", headers={"Origin": PUBLIC, **pre})
        assert good.headers["access-control-allow-origin"] == PUBLIC


def test_exposed_host_not_in_config_is_refused(
    settings: Settings, creds: Path, tls: tuple[Path, Path]
) -> None:
    with _client(_exposed(settings, creds, tls), host="127.0.0.1") as c:
        assert c.get("/api/health").status_code == 400


def test_main_serves_tls_on_the_configured_host(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    creds: Path,
    tls: tuple[Path, Path],
) -> None:
    from b2p_api import app as app_module

    s = _exposed(settings, creds, tls)
    seen: dict[str, object] = {}
    monkeypatch.setattr(app_module, "load_settings", lambda: s)
    monkeypatch.setattr(app_module, "_serve_problem", lambda *_: None)
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    assert app_module.main(["serve", "--port", "8443"]) == 0
    assert seen["host"] == ALL_INTERFACES
    assert seen["ssl_certfile"] == str(tls[0]) and seen["ssl_keyfile"] == str(tls[1])


# R1 weak argon2id parameters (lead checker 2026-11-16) --------------------------------


@pytest.mark.parametrize(("m", "t"), [(8192, 1), (8192, 3), (19456, 1)])
def test_weak_argon2id_parameters_are_refused(
    settings: Settings, creds: Path, m: int, t: int
) -> None:
    weak = PasswordHasher(time_cost=t, memory_cost=m, parallelism=1).hash("x")
    creds.write_text(json.dumps({"users": {"u": weak}}), encoding="utf-8")
    with pytest.raises(ValueError, match="weaker than m=19456 KiB, t=2"):
        exposure.load_users(creds)
    with pytest.raises(ValueError, match="weaker"):
        create_app(replace(settings, credentials=creds))


def test_owasp_minimum_argon2id_parameters_are_accepted(creds: Path) -> None:
    assert list(exposure.load_users(creds)) == [FIXTURE_USER]


# R2 every route needs a login (lead checker 2026-11-16) -------------------------------


def _route_cases() -> list[tuple[str, str]]:
    """Every (method, path) the app serves, path parameters filled with x; built from
    app.routes, so a new route is covered without editing this test."""
    from b2p_api.app import REPO, SAMPLE_LABEL

    tmp = Path("/nonexistent-v27-routes")
    s = Settings(
        workspace=tmp / "w",
        sample=True,
        # create_app refuses settings that differ from these variables when set
        data_dir=Path(os.environ.get("B2P_DATA_DIR") or tmp / "d").resolve(),
        layers_dir=Path(os.environ.get("B2P_LAYERS_DIR") or tmp / "l").resolve(),
        assumptions=tmp / "a.yaml",
        origins=("http://localhost:5173",),
        env_file=tmp / "no.env",
        counties=(11,),
        label=SAMPLE_LABEL,
        statute_cache=tmp / "s",
        recordings_dir=tmp / "r",
        summary_recordings_dir=tmp / "sr",
    )
    assert REPO.is_dir()
    # create_app exports the engine folder variables; put them back after listing, so
    # no later test reads this fake layers folder
    saved = {name: os.environ.get(name) for name in ENGINE_DIR_VARS}
    try:
        routes = create_app(s).routes
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    cases = []
    for path, methods in _walk(routes, ""):
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        for method in sorted(methods - {"HEAD", "OPTIONS"}):
            cases.append((method, concrete))
    return sorted(set(cases))


def _walk(routes: list[Any], prefix: str) -> list[tuple[str, set[str]]]:
    """Flatten routes, including FastAPI 0.141 included routers (kept lazy)."""
    found: list[tuple[str, set[str]]] = []
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            found += _walk(inner.routes, prefix + route.include_context.prefix)
        elif (path := getattr(route, "path", None)) is not None:
            found.append(
                (prefix + path, set(getattr(route, "methods", None) or {"GET"}))
            )
    return found


ROUTE_CASES = _route_cases()


def test_route_list_covers_the_api() -> None:
    paths = {p for _, p in ROUTE_CASES}
    assert "/api/projects/x/compile/log" in paths
    assert "/api/projects/x/compile" in paths
    assert len(ROUTE_CASES) >= 30


@pytest.mark.parametrize(
    ("method", "path"),
    [c for c in ROUTE_CASES if c[1] not in exposure.OPEN_PATHS],
    ids=lambda v: str(v),
)
def test_every_route_but_the_open_ones_answers_401_without_login(
    settings: Settings, creds: Path, method: str, path: str
) -> None:
    app = create_app(replace(settings, credentials=creds))
    with TestClient(
        app, base_url="https://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as c:
        r = c.request(method, path)
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.json()["code"] == "login_required"


def test_open_paths_are_exactly_health_and_login() -> None:
    assert frozenset({"/api/health", "/api/login"}) == exposure.OPEN_PATHS


# Q3 proxy in front of an open loopback server (lead decision 2026-11-16) --------------


@pytest.mark.parametrize(
    "header",
    [
        {"X-Forwarded-For": "203.0.113.9"},
        {"Forwarded": "for=203.0.113.9"},
        {"X-Real-IP": "203.0.113.9"},
        {"Via": "1.1 proxy.example"},
        {"X-Forwarded-Host": "bill2parcel.example.org"},
        {"X-Forwarded-Proto": "https"},
        {"True-Client-IP": "203.0.113.9"},
        {"X-Original-Forwarded-For": "203.0.113.9"},
        {"x-forwarded-for": "203.0.113.9"},
        {"VIA": "1.1 proxy.example"},
    ],
)
def test_open_loopback_refuses_a_proxied_request(
    settings: Settings, header: dict[str, str]
) -> None:
    with TestClient(
        create_app(settings),
        base_url="http://127.0.0.1",
        headers={"X-B2P-Client": "app"},
    ) as c:
        assert c.get("/api/health").status_code == 200
        r = c.get("/api/health", headers=header)
        assert r.status_code == 403
        assert r.json()["code"] == "proxied_without_login"


def test_open_loopback_refuses_a_non_loopback_host_even_if_trusted(
    settings: Settings,
) -> None:
    s = replace(settings, trusted_hosts=("127.0.0.1", "localhost", "bill2parcel.lan"))
    with TestClient(create_app(s), base_url="http://bill2parcel.lan") as c:
        r = c.get("/api/health")
        assert r.status_code == 403
        assert r.json()["code"] == "proxied_without_login"
    for host in ("localhost:5173", "127.0.0.1:8000"):
        with TestClient(create_app(s), base_url=f"http://{host}") as c:
            assert c.get("/api/health").status_code == 200


def test_loopback_with_login_allows_a_proxy_header(
    settings: Settings, creds: Path
) -> None:
    with _client(replace(settings, credentials=creds)) as c:
        r = c.get("/api/health", headers={"X-Forwarded-For": "203.0.113.9"})
        assert r.status_code == 200
