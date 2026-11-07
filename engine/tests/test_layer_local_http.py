# These tests check that every layer fetcher allows plain http and a loopback peer only
# when its base URL is a loopback host (a test server), not merely an override: an
# override to another https host keeps the full public-https guard. Session V05b made
# them (carried in from the V05a review; millage-dor already did this).
import ast
from pathlib import Path
from typing import Any

import pytest
from b2p.download import is_loopback_url
from synth_script import load_script

ROOT = Path(__file__).resolve().parents[2]
FETCHERS = sorted((ROOT / "layers").glob("*/fetch.py"))


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://127.0.0.1:8000/x", True),
        ("http://LOCALHOST:1/x", True),
        ("https://localhost/x", True),
        ("https://www2.census.gov/geo", False),
        ("https://127.0.0.1.evil.org/x", False),
        ("http://user@127.0.0.1/x", True),  # check_url still refuses the user name
        ("", False),
        ("not a url", False),
    ],
)
def test_is_loopback_url(url: str, local: bool) -> None:
    assert is_loopback_url(url) is local


def _passes(node: ast.keyword) -> str:
    return ast.unparse(node.value)


def test_every_fetcher_derives_allow_local_http_from_a_loopback_check() -> None:
    bad = []
    for path in FETCHERS:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "allow_local_http":
                value = _passes(node)
                if value in ("True",) or "DEFAULT" in value or "!=" in value:
                    bad.append(f"{path.parent.name}: allow_local_http={value}")
        for hard in ("bool(override)", ", True)", "url != ALACHUA_URL"):
            if hard in text:
                bad.append(f"{path.parent.name}: {hard}")
    assert bad == []


def test_an_https_override_off_loopback_keeps_local_http_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fetcher = load_script("counties-census")
    seen: dict[str, Any] = {}

    class Stop(Exception):
        pass

    def fake_download(url: str, dest: Path, **kw: Any) -> Any:
        seen.update(kw, url=url)
        raise Stop

    monkeypatch.setattr(fetcher, "download", fake_download)
    monkeypatch.setenv("B2P_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("B2P_CENSUS_BASE_URL", "https://mirror.example.org/tiger")
    with pytest.raises(Stop):
        fetcher.fetch(tmp_path / "out")
    assert seen["allow_local_http"] is False
    monkeypatch.setenv("B2P_CENSUS_BASE_URL", "http://127.0.0.1:9/tiger")
    with pytest.raises(Stop):
        fetcher.fetch(tmp_path / "out")
    assert seen["allow_local_http"] is True
