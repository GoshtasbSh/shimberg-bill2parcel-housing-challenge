"""Tests of GET /api/llm/providers, the read-only list the Settings screen (A1-2, frame
W8) draws its provider picker from: the allowlisted hosts with their base urls, local
mode, the server's default model and the measured compiler score. Session V28b made
them; no response ever holds a key, and every key here is a fake canary."""

from typing import Any

import pytest
from b2p.public import RECORDED_TARGET, check_base_url, compiler_score, llm_hosts
from fastapi.testclient import TestClient

CANARY = "v28b-canary-key-0123456789abcdef"
URL = "/api/llm/providers"
# engine/b2p/compiler/llm_hosts.yaml (seven hosts added by the team lead 2026-11-29)
YAML_IDS = [
    "navigator", "anthropic", "openai", "groq", "openrouter",
    "gemini", "mistral", "together", "cerebras", "fireworks",
]  # fmt: skip


def get(client: TestClient, **headers: str) -> dict[str, Any]:
    res = client.get(URL, headers=headers)
    assert res.status_code == 200, res.text
    assert CANARY not in res.text
    body: dict[str, Any] = res.json()
    return body


def test_it_lists_every_allowlisted_host_with_a_base_url_the_api_accepts(
    client: TestClient,
) -> None:
    body = get(client)
    assert [h["id"] for h in body["hosts"]] == YAML_IDS
    for h in body["hosts"]:
        assert set(h) == {"id", "label", "host", "base_url", "adapter"}
        # Team lead 2026-11-29: each host's documented path (Groq /openai/v1, ...).
        assert h["base_url"] == llm_hosts()[h["host"]].base_url
        assert check_base_url(h["base_url"]).host == h["host"]
    assert body["hosts"][0]["label"] == "UF NaviGator (default)"
    assert body["local_mode"] is False


def test_without_model_settings_the_default_is_the_recorded_replay(
    client: TestClient,
) -> None:
    assert get(client)["default"] == {
        "kind": "replay", "host": None, "model": None, "server_key": False,
    }  # fmt: skip


def test_with_model_settings_the_default_names_host_and_model_never_the_key(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_LLM_BASE_URL", "https://api.ai.it.ufl.edu/v1")
    monkeypatch.setenv("B2P_LLM_MODEL", "gemma-4-31b-it")
    monkeypatch.setenv("B2P_LLM_API_KEY", CANARY)
    body = get(client)
    assert body["default"] == {
        "kind": "navigator", "host": "api.ai.it.ufl.edu", "model": "gemma-4-31b-it",
        "server_key": True,
    }  # fmt: skip


def test_the_score_is_the_measured_target_only(client: TestClient) -> None:
    scores = get(client)["scores"]
    want = compiler_score(RECORDED_TARGET.host, RECORDED_TARGET.model)
    assert isinstance(want, dict)
    assert scores == [
        {
            "host": RECORDED_TARGET.host,
            "model": RECORDED_TARGET.model,
            "precision": want["all"]["precision"],
            "recall": want["all"]["recall"],
            "matched": want["all"]["matched"],
            "gold": want["all"]["gold"],
            "inputs": want["all"]["inputs"],
        }
    ]


def test_local_mode_is_reported(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_LOCAL_MODE", "1")
    assert get(client)["local_mode"] is True


def test_a_key_sent_to_it_is_neither_needed_nor_echoed(client: TestClient) -> None:
    body = get(client, **{"X-B2P-LLM-Key": CANARY})
    assert "key" not in {k.lower() for k in body}
