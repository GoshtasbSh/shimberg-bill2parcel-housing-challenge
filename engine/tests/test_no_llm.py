"""Tests that a compile with no language model environment makes zero provider calls:
an unrecorded bill fails loudly with a replay miss and never reaches the network, and
the NaviGator provider refuses before any call when no B2P_LLM_* value is set (D-4.3,
ARCH-23). Session V09 made them for the no-LLM CI job; the bill is synthetic."""

from pathlib import Path
from typing import Any

import pytest
from b2p import cli, transport
from b2p.cli import main
from b2p.compiler import provider

LLM_VARS = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
UNRECORDED = (
    "Synthetic Bill SYN-NOLLM-1 (synthetic, never compiled or recorded).\n"
    "Section 1. A local government shall allow two accessory dwelling units on each "
    "single-family lot of at least 9,999 square feet (synthetic).\n"
)


@pytest.fixture
def no_llm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """No B2P_LLM_* variable, no .env in the working folder, and every network or
    model call raises and is counted."""
    for name in LLM_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # the CLI looks for .env here: there is none
    calls: list[str] = []

    def refuse(name: str) -> Any:
        def call(*args: object, **kwargs: object) -> Any:
            calls.append(name)
            raise AssertionError(f"no-LLM compile called {name}")

        return call

    monkeypatch.setattr(provider, "open_url", refuse("provider.open_url"))
    monkeypatch.setattr(transport, "open_url", refuse("transport.open_url"))
    real = provider.navigator_provider

    def counted(*args: Any, **kwargs: Any) -> provider.Ask:
        ask = real(*args, **kwargs)

        def wrapped(request: provider.ChatRequest) -> dict[str, object]:
            calls.append("navigator ask")
            return ask(request)

        return wrapped

    monkeypatch.setattr(cli, "navigator_provider", counted)
    return calls


def bill(tmp_path: Path) -> Path:
    path = tmp_path / "synthetic-unrecorded.txt"
    path.write_text(UNRECORDED, encoding="utf-8")
    return path


def test_an_unrecorded_bill_replay_fails_loudly_with_zero_provider_calls(
    tmp_path: Path, no_llm: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "recordings"
    empty.mkdir()
    code = main(
        [
            "compile",
            str(bill(tmp_path)),
            "--provider",
            "fake",
            "--recordings",
            str(empty),
            "--out",
            str(tmp_path / "draft.yaml"),
            "--statute-cache",
            str(tmp_path / "cache"),
        ]
    )
    err = capsys.readouterr().err
    assert code != 0
    assert "provider_error" in err and "no recording" in err
    assert not (tmp_path / "draft.yaml").exists()
    assert no_llm == []


def test_navigator_with_no_llm_environment_refuses_before_any_call(
    tmp_path: Path, no_llm: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "compile",
            str(bill(tmp_path)),
            "--provider",
            "navigator",
            "--out",
            str(tmp_path / "draft.yaml"),
        ]
    )
    err = capsys.readouterr().err
    assert code != 0
    assert "provider not configured" in err
    assert not (tmp_path / "draft.yaml").exists()
    assert no_llm == []
