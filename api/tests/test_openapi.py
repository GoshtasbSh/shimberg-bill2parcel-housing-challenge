"""Tests for the OpenAPI schema that app/src/api/types.ts is generated from.

Session 08 made them. The schema must list every endpoint of master plan section 4,
answer every error with the one ApiError shape and reuse the engine models instead of
copying them, so the app's types follow the engine.
"""

import inspect
import json
import subprocess
import sys
from typing import Any

import b2p.compiler.assemble
import b2p.compiler.ingest
import b2p.evidence
import b2p.manifests
import b2p.rules
import pytest
from b2p_api.app import Settings, create_app
from pydantic import BaseModel

# Master plan section 4: projects; bill upload or URL; compile job; draft patch, bulk
# approve, commit; layers list, add, remove, refresh; runs create, status, list, get,
# counties, diff, publish; parcel search and inspector; exports; evidence, calibration.
P = "/api/projects/{project_id}"
R = P + "/runs/{run_id}"
SECTION_4 = {
    ("get", "/api/projects"),
    ("post", "/api/projects"),
    ("get", P),
    ("post", P + "/bill"),
    ("post", P + "/bill/text"),
    ("post", P + "/bill/url"),
    ("post", P + "/compile"),
    ("get", P + "/compile/log"),
    ("get", P + "/draft"),
    ("patch", P + "/draft/rules/{rule_id}"),
    ("post", P + "/draft/approve-high-confidence"),
    ("post", P + "/rules/commit"),
    ("get", "/api/layers"),
    ("post", "/api/layers"),
    ("delete", "/api/layers/{layer_id}"),
    ("post", "/api/layers/{layer_id}/refresh"),
    ("get", "/api/jobs/{job_id}"),
    ("get", "/api/jobs"),
    ("post", P + "/runs"),
    ("get", P + "/runs"),
    ("get", R),
    ("get", R + "/counties"),
    ("get", R + "/diff"),
    ("post", R + "/publish"),
    ("get", R + "/parcels"),
    ("get", R + "/parcels/{co_no}/{parcel_id}"),
    ("get", R + "/exports/{kind}"),
    ("get", "/api/evidence"),
    ("get", "/api/evidence/compiler-accuracy"),
    ("post", R + "/calibrate"),
    ("get", R + "/calibration"),
}
ENGINE_MODULES = (
    b2p.manifests,
    b2p.rules,
    b2p.evidence,
    b2p.compiler.assemble,
    b2p.compiler.ingest,
)


@pytest.fixture
def schema(settings: Settings) -> dict[str, Any]:
    """The app's OpenAPI schema, built without running the lifespan."""
    result: dict[str, Any] = create_app(settings).openapi()
    return result


def engine_models() -> dict[str, type[BaseModel]]:
    out: dict[str, type[BaseModel]] = {}
    for module in ENGINE_MODULES:
        for name, value in vars(module).items():
            if (
                inspect.isclass(value)
                and issubclass(value, BaseModel)
                and value.__module__.startswith("b2p.")
            ):
                out[name] = value
    return out


def test_the_openapi_schema_lists_every_endpoint_of_master_plan_section_4(
    schema: dict[str, Any],
) -> None:
    listed = {(m, p) for p, ops in schema["paths"].items() for m in ops}
    assert sorted(SECTION_4 - listed) == []


def test_every_error_response_in_the_schema_uses_api_error(
    schema: dict[str, Any],
) -> None:
    wrong = []
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            for status, response in op["responses"].items():
                if status[0] not in "45":
                    continue
                ref = response.get("content", {}).get("application/json", {})
                if ref.get("schema", {}).get("$ref") != "#/components/schemas/ApiError":
                    wrong.append(f"{method} {path} {status}")
    assert wrong == []
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    exports = schema["paths"][R + "/exports/{kind}"]["get"]["responses"]
    assert "501" in exports


def test_engine_models_appear_once_in_the_schema_and_are_not_redefined(
    schema: dict[str, Any],
) -> None:
    schemas = schema["components"]["schemas"]
    engine = engine_models()
    used = {name for name in engine if name in schemas}
    for name in ("RunManifest", "RulesFile", "EvidenceLibrary", "Study", "CompileLog"):
        assert name in used, name
    assert [n for n in schemas if n.endswith(("-Input", "-Output"))] == []
    engine_fields = {
        frozenset(engine[n].model_fields) for n in used if engine[n].model_fields
    }
    copies = [
        name
        for name, body in schemas.items()
        if name not in engine and frozenset(body.get("properties", {})) in engine_fields
    ]
    assert copies == []


def test_the_openapi_command_prints_the_schema_without_starting_the_server(
    settings: Settings, tmp_path: Any
) -> None:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path),
        "B2P_WORKSPACE": str(settings.workspace),
        "B2P_DATA_DIR": str(settings.data_dir),
        "B2P_LAYERS_DIR": str(settings.layers_dir),
        "B2P_API_ENV_FILE": str(settings.env_file),
    }
    # close_fds=False and no cwd make subprocess use posix_spawn: fork from this test
    # process, whose DuckDB and pyarrow threads may run, can crash the child on macOS.
    done = subprocess.run(
        [sys.executable, "-m", "b2p_api.app", "openapi"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
        close_fds=False,
    )
    assert R + "/calibration" in json.loads(done.stdout)["paths"]
    assert not (settings.workspace / ".api.lock").exists()


# Session V09 (ARCH-17): the openapi Figure component is the figure.v1.json Figure.


def _as_components(value: Any) -> Any:
    """Return value with figure.v1.json $defs refs spelled as openapi component refs."""
    if isinstance(value, dict):
        return {
            k: (
                v.replace("#/$defs/", "#/components/schemas/")
                if isinstance(v, str) and v.startswith("#/$defs/")
                else _as_components(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_as_components(v) for v in value]
    return value


def test_the_openapi_figure_component_equals_figure_v1_json(
    schema: dict[str, Any],
) -> None:
    from pathlib import Path

    committed = json.loads(
        (
            Path(__file__).resolve().parents[2] / "docs" / "schemas" / "figure.v1.json"
        ).read_text(encoding="utf-8")
    )
    components = schema["components"]["schemas"]
    for name, body in committed["$defs"].items():
        assert components.get(name) == _as_components(body), name
    figure = components["Figure"]
    assert figure["discriminator"]["propertyName"] == "level"
    assert {o["$ref"] for o in figure["oneOf"]} == {
        "#/components/schemas/StateFigure",
        "#/components/schemas/CountyFigure",
    }
