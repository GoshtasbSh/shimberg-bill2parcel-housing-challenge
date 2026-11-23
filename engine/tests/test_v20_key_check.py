"""A1-2 (lead, 2026-11-23): load_config refuses a B2P_LLM_MODEL or B2P_LLM_BASE_URL that
holds B2P_LLM_API_KEY, so the CLI, the API compile route and the parcel summaries
(every caller) refuse it in one place, and the refusal never repeats the key.
Session V20-keycheck made these tests; every value is fake.
"""

from pathlib import Path

import pytest
from b2p.cli import main
from b2p.compiler.provider import ProviderError, load_config

KEY = "sk-test-not-real"
GOOD = {
    "B2P_LLM_BASE_URL": "https://api.ai.it.ufl.edu/v1",
    "B2P_LLM_API_KEY": KEY,
    "B2P_LLM_MODEL": "gemma-4-31b-it",
}
BILL = Path(__file__).parent / "fixtures/compiler/bills/synthetic-contradiction.txt"
HELD = "B2P_LLM_MODEL or B2P_LLM_BASE_URL holds the API key"


def _with_key_in(field: str) -> dict[str, str]:
    env = dict(GOOD)
    env[field] += ("/" if field == "B2P_LLM_BASE_URL" else "-") + KEY
    return env


def test_a_config_without_the_key_in_a_name_still_loads() -> None:
    config = load_config(env=GOOD)
    assert config.model == "gemma-4-31b-it"


@pytest.mark.parametrize("field", ["B2P_LLM_MODEL", "B2P_LLM_BASE_URL"])
def test_load_config_refuses_a_model_or_url_holding_the_key(field: str) -> None:
    with pytest.raises(ProviderError) as caught:
        load_config(env=_with_key_in(field))
    assert str(caught.value) == HELD
    assert KEY not in str(caught.value)
    assert caught.value.__context__ is None and caught.value.__cause__ is None


@pytest.mark.parametrize("field", ["B2P_LLM_MODEL", "B2P_LLM_BASE_URL"])
def test_the_env_file_form_is_refused_too(tmp_path: Path, field: str) -> None:
    env = tmp_path / "fake.env"
    env.write_text("".join(f"{k}={v}\n" for k, v in _with_key_in(field).items()))
    with pytest.raises(ProviderError, match=HELD):
        load_config(env={}, env_file=env)


@pytest.mark.parametrize("field", ["B2P_LLM_MODEL", "B2P_LLM_BASE_URL"])
def test_cli_navigator_compile_refuses_it_without_printing_the_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    field: str,
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env is read from the repo
    for name, value in _with_key_in(field).items():
        monkeypatch.setenv(name, value)
    code = main(
        [
            "compile",
            str(BILL),
            "--out",
            str(tmp_path / "draft.yaml"),
            "--provider",
            "navigator",
        ]
    )
    printed = capfd.readouterr()
    assert code != 0
    assert HELD in printed.err
    assert KEY not in printed.out and KEY not in printed.err
    assert not (tmp_path / "draft.yaml").exists()
