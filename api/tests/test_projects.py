"""Tests for the API settings, error shape, request guards and project routes.

Session 08 made them. Every test runs on a temp workspace and never reads the repo .env.
"""

import dataclasses
import os
import re
from pathlib import Path

import b2p
import pytest
from b2p.compiler.provider import ProviderError, load_config
from b2p_api import store
from b2p_api.app import (
    REAL_LABEL,
    REPO,
    SAMPLE_LABEL,
    Settings,
    create_app,
    load_settings,
)
from fastapi.testclient import TestClient

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SAMPLE_DATA = REPO / "workspace" / "sample" / "data"


def _create(client: TestClient, title: str = "Live Local") -> dict[str, object]:
    response = client.post("/api/projects", json={"title": title})
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def _env_app(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(settings.data_dir))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(settings.layers_dir))


def test_creating_a_project_returns_it_with_a_generated_id(client: TestClient) -> None:
    body = _create(client, "Live Local Act")
    assert str(body["id"]).startswith("live-local-act-")
    assert ID_PATTERN.match(str(body["id"]))
    assert body["title"] == "Live Local Act"
    assert body["label"] == SAMPLE_LABEL
    assert body["bill"] is None
    assert body["rules_versions"] == []
    assert body["settings"] == {"summary_enabled": True}


def test_a_created_project_is_listed_and_can_be_read_back(client: TestClient) -> None:
    made = _create(client)
    listed = client.get("/api/projects").json()
    assert listed == [
        {
            "id": made["id"],
            "title": "Live Local",
            "created_at": made["created_at"],
            "label": SAMPLE_LABEL,
            "has_bill": False,
            "latest_rules_version": None,
            "published_run_id": None,
            "run_count": 0,
        }
    ]
    assert client.get(f"/api/projects/{made['id']}").json() == made


def test_project_json_is_written_with_a_temp_file_and_rename(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Path, Path]] = []
    real = os.replace

    def record(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        calls.append((Path(src), Path(dst)))
        real(src, dst)

    monkeypatch.setattr(store.os, "replace", record)
    made = _create(client)
    target = settings.workspace / "projects" / str(made["id"]) / "project.json"
    assert [dst for _, dst in calls] == [target]
    src = calls[0][0]
    assert src.parent == target.parent and src != target and not src.exists()


def test_an_unknown_project_id_gives_404_with_code_no_project(
    client: TestClient,
) -> None:
    response = client.get("/api/projects/nothing-here-abc123")
    assert response.status_code == 404
    assert response.json()["code"] == "no_project"


@pytest.mark.parametrize("bad", ["..", "../x", "a/b", "%2e%2e", "a" * 300])
def test_a_project_id_with_dots_or_slashes_is_refused_before_touching_the_disk(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    touched: list[str] = []
    for name in ("resolve", "exists", "is_dir", "is_file", "read_text", "read_bytes"):
        real = getattr(Path, name)

        def spy(self: Path, *args: object, _real: object = real) -> object:
            touched.append(str(self))
            return _real(self, *args)  # type: ignore[operator]

        monkeypatch.setattr(Path, name, spy)
    response = client.get(f"/api/projects/{bad}")
    assert response.status_code == 404
    assert response.json()["code"] in {"no_project", "not_found"}
    assert not [p for p in touched if "projects" in p]


def test_a_project_folder_that_is_a_symlink_outside_the_workspace_is_refused(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "project.json").write_text("{}", encoding="utf-8")
    projects = settings.workspace / "projects"
    projects.mkdir(exist_ok=True)
    (projects / "evil-abc123").symlink_to(outside)
    response = client.get("/api/projects/evil-abc123")
    assert response.status_code == 404
    assert response.json()["code"] == "no_project"
    assert client.get("/api/projects").json() == []


@pytest.mark.parametrize(
    "title", ["", "   ", "a\x00b", "line\nbreak", "x" * 121, "x" * 1_000_000]
)
def test_a_blank_or_control_character_title_is_refused_with_bad_request(
    client: TestClient, title: str
) -> None:
    response = client.post("/api/projects", json={"title": title})
    assert response.status_code == 422
    assert response.json()["code"] == "bad_request"


@pytest.mark.parametrize("title", [r"\u202eevil", r"a\u2066b", r"\ud800"])
def test_a_title_with_bidi_overrides_or_lone_surrogates_is_refused(
    client: TestClient, title: str
) -> None:
    body = ('{"title": "' + title + '"}').encode()
    headers = {"Content-Type": "application/json"}
    response = client.post("/api/projects", content=body, headers=headers)
    assert response.status_code == 422
    assert response.json()["code"] == "bad_request"


def test_validation_errors_use_the_api_error_shape(client: TestClient) -> None:
    response = client.post("/api/projects", json={"name": "x"})
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"code", "reason", "items"}
    assert body["code"] == "bad_request"
    assert body["reason"] == "The request is not valid."
    assert any(line.startswith("body.title: ") for line in body["items"])


def test_cors_allows_localhost_5173_and_no_other_origin(client: TestClient) -> None:
    good = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"
    for origin in ("https://evil.test", "http://localhost:5173.evil.test"):
        bad = client.get("/api/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in bad.headers
        preflight = client.options(
            "/api/projects",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in preflight.headers


def test_cors_origins_come_from_b2p_api_origins_as_a_comma_list(
    tmp_path: Path,
) -> None:
    s = load_settings(
        {
            "B2P_WORKSPACE": str(tmp_path),
            "B2P_API_ORIGINS": " http://localhost:3000 , http://127.0.0.1:5173,",
        }
    )
    assert s.origins == ("http://localhost:3000", "http://127.0.0.1:5173")


def test_a_wildcard_origin_is_refused_at_startup(
    settings: Settings, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="wildcard"):
        load_settings({"B2P_WORKSPACE": str(tmp_path), "B2P_API_ORIGINS": "*"})
    with pytest.raises(ValueError, match="wildcard"):
        create_app(dataclasses.replace(settings, origins=("https://*.test",)))


def test_an_unexpected_error_returns_500_without_the_exception_text(
    settings: Settings,
) -> None:
    app = create_app(settings)

    def boom() -> None:
        raise RuntimeError("secret detail sk-12345")

    app.add_api_route("/api/boom", boom)
    with TestClient(
        app, base_url="http://127.0.0.1", raise_server_exceptions=False
    ) as test_client:
        response = test_client.get("/api/boom")
    assert response.status_code == 500
    assert response.json() == {
        "code": "internal",
        "reason": "Something went wrong on the server; the log has details.",
        "items": [],
    }
    assert "sk-12345" not in response.text


def test_health_reports_the_engine_version_and_the_sample_label(
    client: TestClient,
) -> None:
    assert client.get("/api/health").json() == {
        "status": "ok",
        "label": SAMPLE_LABEL,
        "engine_version": b2p.__version__,
    }


@pytest.mark.parametrize("title", ["!!!", "مسکن", "   ---   "])
def test_a_title_with_no_ascii_letters_or_digits_gets_a_p_hex_id(title: str) -> None:
    assert re.fullmatch(r"p-[0-9a-f]{6}", store.new_project_id(title))


def test_a_title_with_punctuation_runs_gets_single_dashes_and_no_dash_at_either_end() -> (  # noqa: E501
    None
):
    made = store.new_project_id("--Live  Local!! (2026) Act, Café--")
    assert re.fullmatch(r"live-local-2026-act-cafe-[0-9a-f]{6}", made)
    long = store.new_project_id("word " * 30)
    slug = long[:-7]
    assert len(slug) <= 40 and not slug.endswith("-") and "--" not in long
    assert ID_PATTERN.match(long)


def test_settings_read_the_env_file_from_b2p_api_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "custom.env"
    s = load_settings(
        {"B2P_WORKSPACE": str(tmp_path), "B2P_API_ENV_FILE": str(env_file)}
    )
    assert s.env_file == env_file
    assert load_settings({"B2P_WORKSPACE": str(tmp_path)}).env_file == REPO / ".env"
    with pytest.raises(ValueError, match="absolute"):
        load_settings({"B2P_WORKSPACE": str(tmp_path), "B2P_API_ENV_FILE": "x.env"})


def test_the_test_settings_never_read_the_repo_env_file(settings: Settings) -> None:
    assert settings.env_file.resolve() != (REPO / ".env").resolve()
    assert not settings.env_file.exists()
    assert not any(name.startswith("B2P_LLM_") for name in os.environ)
    with pytest.raises(ProviderError, match="provider not configured"):
        load_config(env_file=settings.env_file)


def test_sample_mode_uses_workspace_sample_and_its_own_data_folder() -> None:
    s = load_settings({})
    assert s.sample is True
    assert s.workspace == REPO / "workspace" / "sample"
    assert s.data_dir == SAMPLE_DATA
    assert s.layers_dir == s.workspace / "layers"
    assert s.assumptions == SAMPLE_DATA / "test-inputs" / "illustrative.yaml"
    assert s.statute_cache == SAMPLE_DATA / "statutes"
    assert s.counties == (11,)
    assert s.origins == ("http://localhost:5173",)
    assert load_settings({"B2P_DATA_DIR": str(SAMPLE_DATA)}).data_dir == SAMPLE_DATA


def test_sample_mode_refuses_a_b2p_data_dir_outside_the_sample_folder(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Sample mode uses its own data folder"):
        load_settings({"B2P_DATA_DIR": str(tmp_path)})


def test_a_real_workspace_defaults_its_data_folder_to_b2p_data_dir_else_repo_data(
    tmp_path: Path,
) -> None:
    s = load_settings({"B2P_WORKSPACE": str(tmp_path / "ws")})
    assert s.sample is False
    assert s.workspace == tmp_path / "ws"
    assert s.data_dir == (REPO / "data").resolve()
    # J3 BUG-30: a real workspace runs the fitted 2.x set by default
    assert s.assumptions == (REPO / "assumptions" / "fl-2026q3-v2.yaml").resolve()
    other = load_settings(
        {"B2P_WORKSPACE": str(tmp_path / "ws"), "B2P_DATA_DIR": str(tmp_path / "d")}
    )
    assert other.data_dir == tmp_path / "d"


def test_the_label_is_alachua_sample_for_any_data_folder_but_the_sample_one(
    tmp_path: Path,
) -> None:
    ws = str(tmp_path / "ws")
    assert load_settings({}).label == SAMPLE_LABEL
    assert load_settings({"B2P_WORKSPACE": ws}).label == REAL_LABEL
    assert (
        load_settings({"B2P_WORKSPACE": ws, "B2P_DATA_DIR": str(tmp_path)}).label
        == REAL_LABEL
    )
    assert (
        load_settings({"B2P_WORKSPACE": ws, "B2P_DATA_DIR": str(SAMPLE_DATA)}).label
        == SAMPLE_LABEL
    )


def test_create_app_sets_b2p_data_dir_and_b2p_layers_dir_from_settings(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    moved = dataclasses.replace(
        settings, data_dir=tmp_path / "d2", layers_dir=tmp_path / "l2"
    )
    _env_app(moved, monkeypatch)
    monkeypatch.setenv("B2P_DATA_DIR", "")
    monkeypatch.setenv("B2P_LAYERS_DIR", "")
    create_app(moved)
    assert os.environ["B2P_DATA_DIR"] == str(tmp_path / "d2")
    assert os.environ["B2P_LAYERS_DIR"] == str(tmp_path / "l2")


def test_create_app_refuses_a_conflicting_b2p_data_dir_already_in_the_environment(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path / "elsewhere"))
    with pytest.raises(ValueError, match="B2P_DATA_DIR"):
        create_app(settings)
    assert os.environ["B2P_DATA_DIR"] == str(tmp_path / "elsewhere")


def test_a_second_app_on_the_same_workspace_is_refused_while_the_first_holds_the_lock(
    client: TestClient, settings: Settings
) -> None:
    second = TestClient(create_app(settings), base_url="http://127.0.0.1")
    with (
        pytest.raises(RuntimeError, match="Another API server"),
        second,
    ):
        pass
    assert client.get("/api/health").status_code == 200


def test_the_workspace_lock_is_released_when_the_app_stops(settings: Settings) -> None:
    for _ in range(2):
        with TestClient(create_app(settings), base_url="http://127.0.0.1") as c:
            assert c.get("/api/health").status_code == 200


@pytest.mark.parametrize("host", ["evil.test", "127.0.0.1.evil.test"])
def test_a_request_with_an_untrusted_host_header_is_refused(
    client: TestClient, host: str
) -> None:
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.json()["code"] == "bad_host"
    assert (
        client.get("/api/health", headers={"Host": "localhost:8000"}).status_code == 200
    )


def test_a_post_without_an_allowed_origin_or_the_client_header_is_refused_with_cross_site(  # noqa: E501
    client: TestClient,
) -> None:
    client.headers.pop("X-B2P-Client")
    attempts = [
        client.post("/api/projects", files={"title": ("t.txt", b"x")}),
        client.post(
            "/api/projects",
            json={"title": "x"},
            headers={"Origin": "https://evil.test"},
        ),
        client.post(
            "/api/projects",
            content=b'{"title": "x"}',
            headers={
                "Content-Type": "text/plain",
                "Origin": "http://localhost:5173.evil.test",
            },
        ),
    ]
    for response in attempts:
        assert response.status_code == 403
        assert response.json() == {
            "code": "cross_site",
            "reason": "Requests from other websites are refused.",
            "items": [],
        }
    assert client.get("/api/projects").json() == []


def test_a_post_with_the_allowed_origin_or_the_client_header_is_accepted(
    client: TestClient,
) -> None:
    assert _create(client)["title"] == "Live Local"
    client.headers.pop("X-B2P-Client")
    response = client.post(
        "/api/projects",
        json={"title": "From the app"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 201


def test_patching_project_settings_saves_them(client: TestClient) -> None:
    made = _create(client)
    response = client.patch(
        f"/api/projects/{made['id']}/settings", json={"summary_enabled": False}
    )
    assert response.status_code == 200
    assert response.json()["settings"] == {"summary_enabled": False}
    read = client.get(f"/api/projects/{made['id']}").json()
    assert read["settings"] == {"summary_enabled": False}


def test_an_unknown_route_uses_the_api_error_shape(client: TestClient) -> None:
    response = client.get("/api/nowhere")
    assert response.status_code == 404
    assert set(response.json()) == {"code", "reason", "items"}


def test_a_real_workspace_gets_a_copy_of_the_repo_layers_when_its_layers_folder_is_absent(  # noqa: E501
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    real = dataclasses.replace(
        settings, sample=False, layers_dir=settings.workspace / "layers"
    )
    _env_app(real, monkeypatch)
    create_app(real)
    copied = real.layers_dir
    assert (copied / "index.yaml").read_bytes() == (
        REPO / "layers" / "index.yaml"
    ).read_bytes()
    assert (copied / "nal-dor" / "fetch.py").is_file()
    assert not list(copied.rglob("__pycache__"))
