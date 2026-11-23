"""A1-2 (lead, 2026-11-23): the parcel summaries refuse an env model or base url that
holds the env key (load_config refuses it), and the refusal never repeats the key.
Session V20-keycheck made this test; the env file is a test file of fake values.
"""

import dataclasses
from pathlib import Path

import pytest
from b2p.public import ChatRequest
from b2p_api import parcels
from b2p_api.app import Settings

KEY = "sk-test-not-real"


@pytest.mark.parametrize("field", ["B2P_LLM_MODEL", "B2P_LLM_BASE_URL"])
def test_the_parcel_summary_refuses_an_env_name_holding_the_key(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    values = {
        "B2P_LLM_BASE_URL": "https://api.ai.it.ufl.edu/v1",
        "B2P_LLM_API_KEY": KEY,
        "B2P_LLM_MODEL": "gemma-4-31b-it",
    }
    values[field] += ("/" if field == "B2P_LLM_BASE_URL" else "-") + KEY
    env = tmp_path / "fake.env"
    env.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    for name in values:
        monkeypatch.delenv(name, raising=False)
    ask = parcels.summary_ask(dataclasses.replace(settings, env_file=env))
    assert ask is not None
    request = ChatRequest.model_construct()  # unread by the refusing ask; no real call
    with pytest.raises(Exception) as caught:
        ask(request)
    assert "cannot be used" in str(caught.value)
    assert KEY not in str(caught.value)
