# These tests check b2p compile --provider anthropic, openai-compatible, local and none,
# the compiler test score line and the README disclosure of every model host.
# Session V05d made them; no test calls a model host (a local stub or fake ask answers).
import getpass
import json
import re
import uuid
from collections.abc import Callable
from http.server import HTTPServer
from pathlib import Path

import pytest
from b2p.compiler import evaluation, provider, user_provider
from b2p.compiler.provider import RECORDED_TARGET, ProviderConfig, llm_hosts
from test_cli_compile import compile_args as base_args
from test_cli_compile import (
    quoting_answer,
    quoting_server,
    run,
)

ROOT = Path(__file__).resolve().parents[2]
BILL = (
    Path(__file__).parent
    / "fixtures"
    / "compiler"
    / "bills"
    / "synthetic-contradiction.txt"
)
KEY_ENV = "B2P_USER_LLM_KEY"
NOT_MEASURED = "not measured for this model"


@pytest.fixture
def canary() -> str:
    return "sk-canary-" + str(uuid.uuid4())


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[ProviderConfig]:
    """Replace chat_provider with a local fake ask; each built config is collected."""
    built: list[ProviderConfig] = []

    def fake_chat(config: ProviderConfig, **_: object) -> provider.Ask:
        built.append(config)

        def ask(request: provider.ChatRequest) -> dict[str, object]:
            return quoting_answer(request.user.rpartition("Clause text:\n")[2])

        return ask

    monkeypatch.setattr(user_provider, "chat_provider", fake_chat)
    return built


@pytest.fixture
def clean(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in (KEY_ENV, "B2P_LOCAL_MODE", "B2P_LLM_BASE_URL", "B2P_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def args(tmp_path: Path, *extra: str) -> list[str]:
    return base_args(tmp_path, *extra)


def test_help_names_the_key_variable_the_prompt_flag_and_the_none_exit_code(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        run(["compile", "--help"], capsys)
    text = capsys.readouterr().out
    assert KEY_ENV in text and "--key-prompt" in text and "--base-url" in text
    assert "anthropic" in text and "none" in text and "local" in text
    assert f"exit code {user_provider.NO_MODEL_EXIT}" in " ".join(text.split())


def test_anthropic_reads_the_key_from_the_env_var_and_prints_not_measured(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, canary)
    a = args(tmp_path, "--provider", "anthropic", "--model", "claude-test")
    code, out, _ = run(a, capsys)
    assert code == 0
    assert calls[0].base_url == "https://api.anthropic.com/v1"
    assert calls[0].model == "claude-test"
    assert calls[0].api_key.get_secret_value() == canary
    assert (
        f"compiler test score for api.anthropic.com claude-test: {NOT_MEASURED}" in out
    )


def test_openai_compatible_defaults_to_the_openai_url(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, canary)
    a = args(tmp_path, "--provider", "openai-compatible", "--model", "m1")
    code, out, _ = run(a, capsys)
    assert code == 0
    assert calls[0].base_url == "https://api.openai.com/v1"
    assert "compiler test score for api.openai.com m1" in out


def test_openai_compatible_refuses_a_host_off_the_allowlist(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, canary)
    a = args(
        tmp_path, "--provider", "openai-compatible", "--model", "m", "--base-url",
        "https://evil.example.com/v1",
    )  # fmt: skip
    code, out, err = run(a, capsys)
    assert code != 0 and not calls
    assert "evil.example.com" in err and canary not in out + err


@pytest.mark.parametrize("provider_name", ["anthropic", "openai-compatible", "local"])
def test_a_model_is_required(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    provider_name: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, "sk-canary-x")
    code, _, err = run(args(tmp_path, "--provider", provider_name), capsys)
    assert code != 0 and not calls
    assert "--model" in err


def test_a_remote_host_without_a_key_fails_in_one_line(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    calls: list[ProviderConfig],
) -> None:
    a = args(tmp_path, "--provider", "anthropic", "--model", "m")
    code, out, err = run(a, capsys)
    assert code != 0 and not calls
    assert len(err.strip().splitlines()) == 1 and KEY_ENV in err


def test_a_key_in_dot_env_in_the_current_folder_is_never_used(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    (tmp_path / ".env").write_text(
        f"B2P_LLM_API_KEY={canary}\nB2P_USER_LLM_KEY={canary}\n"
        "B2P_LLM_BASE_URL=https://api.anthropic.com/v1\nB2P_LLM_MODEL=m\n",
        encoding="utf-8",
    )

    def spy(*_: object, **__: object) -> None:
        raise AssertionError("load_config must not run for a user provider")

    monkeypatch.setattr(provider, "load_config", spy)
    monkeypatch.setattr("b2p.cli.load_config", spy)
    a = args(tmp_path, "--provider", "anthropic", "--model", "m")
    code, out, err = run(a, capsys)
    assert code != 0 and not calls
    assert canary not in out + err


def test_key_prompt_reads_the_key_with_getpass_and_ignores_the_env_var(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, "sk-canary-from-env")
    asked: list[str] = []

    def fake_getpass(prompt: str = "", stream: object = None) -> str:
        asked.append(prompt)
        return canary

    monkeypatch.setattr(getpass, "getpass", fake_getpass)
    a = args(tmp_path, "--provider", "anthropic", "--model", "m", "--key-prompt")
    code, out, err = run(a, capsys)
    assert code == 0 and len(asked) == 1
    assert calls[0].api_key.get_secret_value() == canary
    assert canary not in out + err


def test_local_needs_local_mode_and_a_loopback_base_url(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
) -> None:
    loop = [
        "--provider",
        "local",
        "--model",
        "m",
        "--base-url",
        "http://127.0.0.1:9/v1",
    ]
    code, _, err = run(args(tmp_path, *loop), capsys)
    assert code != 0 and not calls and "B2P_LOCAL_MODE" in err
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    code, out, _ = run(args(tmp_path, *loop), capsys)
    assert code == 0  # no key needed for a loopback model
    assert calls[0].api_key.get_secret_value() == ""
    assert "compiler test score for 127.0.0.1 m" in out
    calls.clear()
    remote = [
        "--provider",
        "local",
        "--model",
        "m",
        "--base-url",
        "https://api.openai.com/v1",
    ]
    code, _, err = run(args(tmp_path, *remote, "--force"), capsys)
    assert code != 0 and not calls and "loopback" in err
    code, _, err = run(
        args(tmp_path, "--provider", "local", "--model", "m", "--force"), capsys
    )
    assert code != 0 and "--base-url" in err


def test_none_builds_no_provider_reads_no_key_or_env_file_and_exits_with_the_none_code(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    (tmp_path / ".env").write_text(f"B2P_LLM_API_KEY={canary}\n", encoding="utf-8")
    seen: list[str] = []

    def spy(*_: object, **__: object) -> None:
        seen.append("called")
        raise AssertionError("no provider work on provider none")

    for target in (
        "b2p.cli.load_config",
        "b2p.cli.navigator_provider",
        "b2p.cli.fake_provider",
        "b2p.cli.recording_provider",
        "b2p.compiler.user_provider.read_key",
        "b2p.compiler.user_provider.build_user_ask",
        "b2p.compiler.provider.read_env_file",
    ):
        monkeypatch.setattr(target, spy)
    code, out, err = run(args(tmp_path, "--provider", "none"), capsys)
    assert code == user_provider.NO_MODEL_EXIT and code not in (0, 1, 2)
    assert "docs/hand-written-rules.md" in err and len(err.strip().splitlines()) == 1
    assert not seen and not calls and not (tmp_path / "draft.yaml").exists()
    assert canary not in out + err


@pytest.mark.parametrize(
    "extra, message",
    [
        (["--provider", "none", "--record", "r"], "--record"),
        (["--provider", "none", "--model", "m"], "--model"),
        (["--provider", "anthropic", "--model", "m", "--recordings", "r"], "--recordings"),  # noqa: E501
        (["--provider", "anthropic", "--model", "m", "--base-url", "https://x.com/v1"], "--base-url"),  # noqa: E501
        (["--provider", "navigator", "--model", "m"], "--model"),
        (["--provider", "navigator", "--key-prompt"], "--key-prompt"),
        (["--provider", "fake", "--recordings", "r", "--record", "o"], "--record"),
    ],
)  # fmt: skip
def test_flags_that_do_not_fit_the_provider_are_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    calls: list[ProviderConfig],
    extra: list[str],
    message: str,
) -> None:
    code, _, err = run(args(tmp_path, *extra), capsys)
    assert code == 1 and message in err and not calls


def test_record_labels_name_the_host_and_a_local_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    servers: list[HTTPServer],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, canary)
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    url = quoting_server(servers)
    rec = tmp_path / "rec"
    a = args(
        tmp_path, "--provider", "local", "--model", "m", "--base-url", url,
        "--record", str(rec), "--log", str(tmp_path / "log.json"),
    )  # fmt: skip
    code, out, err = run(a, capsys)
    assert code == 0
    labels = {
        json.loads(p.read_text("utf-8"))["produced_by"] for p in rec.glob("*.json")
    }
    assert labels and all(x.startswith("local model m (127.0.0.1)") for x in labels)
    for path in [tmp_path / "log.json", tmp_path / "draft.yaml", *rec.glob("*.json")]:
        assert canary not in path.read_text("utf-8")
    assert canary not in out + err


def test_record_label_for_a_host_uses_its_llm_hosts_label(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    calls: list[ProviderConfig],
    canary: str,
) -> None:
    monkeypatch.setenv(KEY_ENV, canary)
    rec = tmp_path / "rec"
    a = args(
        tmp_path,
        "--provider",
        "anthropic",
        "--model",
        "claude-test",
        "--record",
        str(rec),
    )
    code, out, err = run(a, capsys)
    assert code == 0
    labels = {
        json.loads(p.read_text("utf-8"))["produced_by"] for p in rec.glob("*.json")
    }
    host = llm_hosts()["api.anthropic.com"]
    assert labels and all(
        x.startswith(f"{host.label} claude-test (api.anthropic.com)") for x in labels
    )
    assert all(canary not in p.read_text("utf-8") for p in rec.glob("*.json"))


def test_navigator_still_prints_a_score_line_and_not_measured_for_other_models(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clean: None,
    servers: list[HTTPServer],
    route_cli: Callable[[str], None],
    sentinel: str,
) -> None:
    monkeypatch.setenv("B2P_LLM_API_KEY", sentinel)
    monkeypatch.setenv("B2P_LLM_MODEL", "test-model")
    route_cli(quoting_server(servers))
    code, out, _ = run(args(tmp_path, "--provider", "navigator"), capsys)
    assert code == 0
    assert (
        f"compiler test score for api.ai.it.ufl.edu test-model: {NOT_MEASURED}" in out
    )


def test_compiler_score_returns_totals_only_for_the_recorded_target() -> None:
    got = evaluation.compiler_score(RECORDED_TARGET.host, RECORDED_TARGET.model)
    assert isinstance(got, dict)
    committed = json.loads(
        (ROOT / "evidence" / "compiler-accuracy.json").read_text("utf-8")
    )
    assert got["all"]["gold"] == committed["totals"]["all"]["gold"]
    assert got["all"]["recall"] == committed["totals"]["all"]["recall"]
    assert "per_field" not in got["all"]
    assert (
        evaluation.compiler_score("api.anthropic.com", RECORDED_TARGET.model)
        == NOT_MEASURED
    )
    assert (
        evaluation.compiler_score(RECORDED_TARGET.host, "other-model") == NOT_MEASURED
    )


def test_compiler_score_with_no_artifact_is_not_measured(tmp_path: Path) -> None:
    missing = tmp_path / "none.json"
    got = evaluation.compiler_score(
        RECORDED_TARGET.host, RECORDED_TARGET.model, path=missing
    )
    assert got == NOT_MEASURED


def test_the_fake_replay_prints_the_measured_score_of_the_recorded_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], clean: None
) -> None:
    from test_cli_compile import fake_args

    code, out, _ = run(fake_args(tmp_path), capsys)
    assert code == 0
    line = next(x for x in out.splitlines() if x.startswith("compiler test score for"))
    assert "api.ai.it.ufl.edu gemma-4-31b-it" in line and NOT_MEASURED not in line


def test_compiler_score_is_exported_for_the_api() -> None:
    from b2p import public

    assert public.compiler_score is evaluation.compiler_score


def test_the_committed_accuracy_file_is_not_touched_by_a_compile(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    clean: None,
    calls: list[ProviderConfig],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = (ROOT / "evidence" / "compiler-accuracy.json").read_bytes()
    monkeypatch.setenv(KEY_ENV, "sk-canary-x")
    run(args(tmp_path, "--provider", "anthropic", "--model", "m"), capsys)
    assert (ROOT / "evidence" / "compiler-accuracy.json").read_bytes() == before


def test_every_allowlisted_host_has_a_readme_row_with_terms_or_not_found() -> None:
    readme = (ROOT / "README.md").read_text("utf-8")
    section = readme.split("## Disclosure of AI and external services")[1].split(
        "\n## "
    )[0]
    rows = [r for r in section.splitlines() if r.startswith("|")]
    for entry in llm_hosts().values():
        matching = [r for r in rows if f"`{entry.host}`" in r]
        assert matching, f"{entry.host} has no README disclosure row"
        row = matching[0]
        assert entry.label in row
        assert entry.adapter in row
        assert re.search(r"https://\S+", row) or "NOT FOUND" in row
        assert re.search(r"20\d\d-\d\d-\d\d", row), "opened date missing"
    assert "local loopback model" in section and "no external call" in section
