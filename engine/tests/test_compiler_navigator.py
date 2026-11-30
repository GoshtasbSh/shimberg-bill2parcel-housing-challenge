# These tests check the NaviGator-only provider: only https://api.ai.it.ufl.edu is
# allowed, each call asks for the answer schema, and a refused schema falls back once
# to a JSON object, logged. The NaviGator-only change (2026-10-13) made them.
import json
import threading
from collections import Counter
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from b2p.cli import main
from b2p.compiler.assemble import compile_bill
from b2p.compiler.extract import (
    PROMPT_VERSION,
    RESPONSE_FORMAT,
    RESPONSE_FORMAT_JSON,
    SYSTEM_PROMPT,
    build_request,
)
from b2p.compiler.provider import (
    NAVIGATOR_HOST,
    Ask,
    ChatRequest,
    ProviderError,
    canonical_json,
    check_base_url,
    load_config,
    recording_key,
    recording_provider,
)
from b2p.compiler.split import Clause

from conftest import TEST_TARGET

BILL = Path(__file__).parent / "fixtures" / "compiler" / "bills"
CONTRADICTION = BILL / "synthetic-contradiction.txt"
ONLY = "only the hosts listed in llm_hosts.yaml are allowed"  # V05c, A1-2
JSON_OBJECT = {"type": "json_object"}
RULE_KEYS = {
    "kind",
    "field",
    "value",
    "unit",
    "threshold",
    "narrowing",
    "lookup_table",
    "evidence_quote",
    "confidence",
    "note",
}


def clause() -> Clause:
    return Clause(
        id="Section 1, 163.9901(2)",
        text="A local government shall allow one accessory dwelling unit.",
        line_start=None,
        line_end=None,
        parent_context="",
        section="163.9901",
    )


def schema_request() -> ChatRequest:
    return build_request(clause(), TEST_TARGET)


Reply = Callable[[dict[str, Any]], tuple[int, bytes]]


def answer_body(content: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


def start(servers: list[HTTPServer], reply: Reply) -> tuple[str, list[dict[str, Any]]]:
    """A stub chat server; every request body is kept in order."""
    bodies: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            bodies.append(body)
            status, payload = reply(body)
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    servers.append(server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/v1", bodies


def refuse_schema(body: dict[str, Any]) -> tuple[int, bytes]:
    """Refuse json_schema the way an OpenAI-compatible server names the parameter."""
    if body["response_format"]["type"] == "json_schema":
        return 400, b'{"error": {"message": "response_format json_schema unsupported"}}'
    return 200, answer_body('{"rules": []}')


def test_the_navigator_host_constant_is_the_uf_navigator_api_host() -> None:
    assert NAVIGATOR_HOST == "api.ai.it.ufl.edu"


def test_the_uf_navigator_base_url_is_allowed() -> None:
    check_base_url("https://api.ai.it.ufl.edu/v1")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.ai.it.ufl.edu.evil.com/v1",
        "https://evil-api.ai.it.ufl.edu/v1",
        "https://ai.it.ufl.edu/v1",
        "https://api.ai.it.ufl.edu./v1",
        "https://api.ai.it.ufl.edu:8443/v1",
    ],
)
def test_any_other_host_or_port_is_refused_naming_the_project_decision(
    url: str,
) -> None:
    # Session V05c (A1-2): the project decision is now the llm_hosts.yaml allowlist.
    with pytest.raises(ProviderError) as info:
        check_base_url(url)
    assert ONLY in str(info.value)


@pytest.mark.parametrize(
    "url", ["https://api.openai.com/v1", "https://api.anthropic.com/v1"]
)
def test_the_other_allowlisted_hosts_are_allowed_since_a1_2(url: str) -> None:
    check_base_url(url)


@pytest.mark.parametrize(
    "url",
    ["http://api.ai.it.ufl.edu/v1", "http://127.0.0.1:8000/v1", "http://localhost/v1"],
)
def test_plain_http_is_refused_even_to_navigator_or_this_machine(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("B2P_LOCAL_MODE", raising=False)
    with pytest.raises(ProviderError) as info:
        check_base_url(url)
    assert ONLY in str(info.value) or "B2P_LOCAL_MODE=1" in str(info.value)


def test_load_config_refuses_a_base_url_that_is_not_allowlisted(
    provider_env: dict[str, str], sentinel: str
) -> None:
    env = provider_env | {"B2P_LLM_BASE_URL": "https://api.example.com/v1"}
    with pytest.raises(ProviderError) as info:
        load_config(env)
    assert ONLY in str(info.value)
    assert sentinel not in str(info.value)


def test_the_response_format_is_a_json_schema_of_one_rules_list() -> None:
    assert RESPONSE_FORMAT["type"] == "json_schema"
    schema = RESPONSE_FORMAT["json_schema"]["schema"]
    assert schema["required"] == ["rules"]
    assert schema["properties"]["rules"]["type"] == "array"


def test_the_rule_schema_requires_every_key_the_prompt_asks_for() -> None:
    rule = RESPONSE_FORMAT["json_schema"]["schema"]["properties"]["rules"]["items"]
    assert set(rule["required"]) == RULE_KEYS
    assert set(rule["properties"]) == RULE_KEYS


def test_the_rule_schema_kind_is_one_of_the_five_kinds() -> None:
    rule = RESPONSE_FORMAT["json_schema"]["schema"]["properties"]["rules"]["items"]
    kinds = {"parameter", "exemption", "principle", "scope", "date"}
    assert set(rule["properties"]["kind"]["enum"]) == kinds


def test_the_rule_schema_field_is_free_text_so_new_fields_stay_flagged() -> None:
    rule = RESPONSE_FORMAT["json_schema"]["schema"]["properties"]["rules"]["items"]
    assert "enum" not in rule["properties"]["field"]


def test_every_request_carries_the_response_format_it_is_keyed_by() -> None:
    assert schema_request().response_format == RESPONSE_FORMAT


def test_the_prompt_version_is_extract_v2() -> None:
    assert PROMPT_VERSION == "extract-v2"


def test_the_recording_key_changes_with_the_system_prompt() -> None:
    req = schema_request()
    other = recording_key(
        TEST_TARGET,
        req.prompt_version,
        req.clause_id,
        clause().text,
        SYSTEM_PROMPT + " ",
        req.user,
        RESPONSE_FORMAT_JSON,
    )
    assert other != req.key


def test_the_recording_key_changes_with_the_response_format() -> None:
    req = schema_request()
    other = recording_key(
        TEST_TARGET,
        req.prompt_version,
        req.clause_id,
        clause().text,
        req.system,
        req.user,
        "null",
    )
    assert other != req.key


def test_the_recording_key_changes_with_the_user_message() -> None:
    req = schema_request()
    other = recording_key(
        TEST_TARGET,
        req.prompt_version,
        req.clause_id,
        clause().text,
        req.system,
        req.user + " ",
        RESPONSE_FORMAT_JSON,
    )
    assert other != req.key


def test_a_call_sends_the_schema_response_format_and_temperature_zero(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, bodies = start(servers, lambda _: (200, answer_body('{"rules": []}')))
    navigator(base)(schema_request())
    assert bodies[0]["response_format"] == RESPONSE_FORMAT
    assert bodies[0]["temperature"] == 0


def test_a_call_counts_the_json_schema_mode(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, _ = start(servers, lambda _: (200, answer_body('{"rules": []}')))
    modes: Counter[str] = Counter()
    navigator(base, modes=modes)(schema_request())
    assert modes == Counter({"json_schema": 1})


def test_a_refused_schema_is_retried_once_as_a_json_object(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, bodies = start(servers, refuse_schema)
    assert navigator(base)(schema_request()) == {"rules": []}
    assert [b["response_format"] for b in bodies] == [RESPONSE_FORMAT, JSON_OBJECT]


def test_a_refused_schema_is_counted_as_the_json_object_fallback(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, _ = start(servers, refuse_schema)
    modes: Counter[str] = Counter()
    navigator(base, modes=modes)(schema_request())
    assert list(modes) == ["json_object (json_schema refused)"]


def test_after_a_refused_schema_later_calls_ask_for_a_json_object_directly(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, bodies = start(servers, refuse_schema)
    ask = navigator(base)
    ask(schema_request())
    ask(schema_request())
    assert [b["response_format"] for b in bodies] == [
        RESPONSE_FORMAT,
        JSON_OBJECT,
        JSON_OBJECT,
    ]


def test_a_400_that_does_not_name_response_format_is_not_retried(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, bodies = start(servers, lambda _: (400, b'{"error": "bad model"}'))
    with pytest.raises(ProviderError) as info:
        navigator(base)(schema_request())
    assert "HTTP 400" in str(info.value)
    assert len(bodies) == 1


def test_a_refused_json_object_fallback_raises_provider_error(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    base, bodies = start(servers, lambda _: (400, b"response_format unsupported"))
    with pytest.raises(ProviderError):
        navigator(base)(schema_request())
    assert len(bodies) == 2


def test_a_request_without_a_response_format_sends_none(
    servers: list[HTTPServer], navigator: Callable[..., Ask], chat_request: ChatRequest
) -> None:
    base, bodies = start(servers, lambda _: (200, answer_body('{"rules": []}')))
    modes: Counter[str] = Counter()
    navigator(base, modes=modes)(chat_request)
    assert "response_format" not in bodies[0]
    assert modes == Counter({"none": 1})


def test_a_recording_names_the_json_mode_of_its_answer(
    servers: list[HTTPServer], navigator: Callable[..., Ask], tmp_path: Path
) -> None:
    base, _ = start(servers, refuse_schema)
    modes: Counter[str] = Counter()
    ask = recording_provider(
        navigator(base, modes=modes), tmp_path, produced_by="t", modes=modes
    )
    req = schema_request()
    ask(req)
    saved = json.loads((tmp_path / f"{req.key}.json").read_text(encoding="utf-8"))
    assert saved["json_mode"] == "json_object (json_schema refused)"


def test_the_compile_log_records_the_json_modes_used(tmp_path: Path) -> None:
    modes: Counter[str] = Counter()

    def ask(request: ChatRequest) -> dict[str, object]:
        modes["json_schema"] += 1
        return {"rules": []}

    log = compile_bill(
        [CONTRADICTION],
        ask,
        provider="navigator",
        model="m",
        target=TEST_TARGET,
        rules_id="t",
        title="t",
        out=tmp_path / "d.yaml",
        log=tmp_path / "log.json",
        json_modes=modes,
    )
    saved = json.loads((tmp_path / "log.json").read_text(encoding="utf-8"))
    assert log.json_modes == saved["json_modes"] == {"json_schema": 5}


def test_the_cli_refuses_the_old_openai_provider_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(CONTRADICTION), "--provider", "openai"]
    with pytest.raises(SystemExit) as info:
        main(argv + ["--out", str(tmp_path / "d.yaml")])
    assert info.value.code == 2
    assert "navigator" in capsys.readouterr().err


def test_the_cli_prints_the_json_mode_and_labels_recordings_as_navigator(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    servers: list[HTTPServer],
    route_cli: Callable[[str], None],
    sentinel: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("B2P_LLM_API_KEY", sentinel)
    monkeypatch.setenv("B2P_LLM_MODEL", "test-model")
    base, _ = start(servers, lambda _: (200, answer_body('{"rules": []}')))
    route_cli(base)
    folder = tmp_path / "rec"
    argv = ["compile", str(CONTRADICTION), "--provider", "navigator"]
    main(argv + ["--record", str(folder), "--out", str(tmp_path / "d.yaml")])
    assert "json mode: json_schema 5" in capsys.readouterr().out
    first = json.loads(next(folder.glob("*.json")).read_text(encoding="utf-8"))
    label = f"UF NaviGator test-model ({NAVIGATOR_HOST}), prompt {PROMPT_VERSION}"
    assert first["produced_by"] == label


def test_the_hashed_response_format_text_is_the_canonical_json_of_the_one_sent() -> (
    None
):
    assert canonical_json(schema_request().response_format) == RESPONSE_FORMAT_JSON


# J10 round 3 (live test 2026-11-30 BUG-15): every HTTP post counts, the json_object
# re-post after a refused schema included; the compile log's reader calls add them.
def test_take_posts_counts_each_http_post_of_the_last_ask(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    from b2p.compiler.provider import take_posts

    base, _ = start(servers, refuse_schema)
    ask = navigator(base)
    take_posts()
    ask(schema_request())
    assert take_posts() == 2
    assert take_posts() == 0  # reading clears it
    ask(schema_request())  # the json_object is asked directly now
    assert take_posts() == 1


def test_a_failed_post_still_counts(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    from b2p.compiler.provider import take_posts

    base, _ = start(servers, lambda _: (400, b'{"error": "bad model"}'))
    take_posts()
    with pytest.raises(ProviderError):
        navigator(base)(schema_request())
    assert take_posts() == 1


def test_a_reader_log_counts_the_re_post_after_a_refused_schema(
    servers: list[HTTPServer], navigator: Callable[..., Ask]
) -> None:
    import threading as th

    from b2p.compiler.assemble import ReaderLog, _tallied

    base, _ = start(servers, refuse_schema)
    row = ReaderLog(role="reader 1", label="m", host="h", model="m")
    _tallied(navigator(base), row, th.Lock())(schema_request())
    assert row.calls == 2
