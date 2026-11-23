"""A3 audit (lead, 2026-11-22): every engine command that runs a county's data from a
run folder (reproduce, run sweep, run variant, sensitivity) refuses a run whose
counties are not Alachua (11) unless B2P_STATEWIDE=1, as --counties already does; and
no fetch pulls a single download over 100 MB without --allow-large (CLAUDE.md: ask
before any single download over 100 MB). The unlock is set only by monkeypatch here.
Session V20-alachua made them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from b2p import cli, registry


@pytest.fixture(autouse=True)
def _local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)


def _run(tmp: Path, counties: list[int]) -> Path:
    folder = tmp / "run"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"counties": counties}))
    return folder


def _commands(folder: Path) -> list[list[str]]:
    return [
        ["reproduce", str(folder)],
        ["reproduce", str(folder / "manifest.json")],
        ["run", "sweep", str(folder)],
        ["run", "variant", "--parent", str(folder), "--layers=-zoning-verified"],
        ["sensitivity", "--run", str(folder)],
    ]


def test_a_run_of_another_county_is_refused_by_every_run_folder_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _run(tmp_path, [1, 11])
    for argv in _commands(folder):
        assert cli.main(argv) == 2, argv
        err = capsys.readouterr().err
        assert "Alachua only" in err and "B2P_STATEWIDE=1" in err, argv


def test_the_unlock_and_an_alachua_run_pass_the_county_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "a").mkdir()
    alachua = _run(tmp_path / "a", [11])
    for argv in _commands(alachua):
        cli.main(argv)  # fails later (no real run), never on the county guard
        assert "Alachua only" not in capsys.readouterr().err, argv
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    (tmp_path / "o").mkdir()
    other = _run(tmp_path / "o", [1])
    for argv in _commands(other):
        cli.main(argv)
        assert "Alachua only" not in capsys.readouterr().err, argv


class _Fetched(Exception):
    """A patched registry fetch was reached."""


def test_a_layer_listing_a_download_over_100_mb_needs_allow_large(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # nal-prior-dor lists one 872,655,425-byte statewide zip (layers/nal-prior-dor)
    calls: list[str] = []

    def record(layer_id: str, *a: Any, **k: Any) -> Any:
        calls.append(layer_id)
        raise _Fetched

    monkeypatch.setattr(registry, "fetch_layer", record)
    assert cli.main(["data", "fetch", "nal-prior-dor"]) == 1
    err = capsys.readouterr().err
    assert "100 MB" in err and "--allow-large" in err and "872,655,425" in err
    assert calls == []  # refused before any fetch
    cli.main(["data", "fetch", "nal-prior-dor", "--allow-large"])
    assert calls == ["nal-prior-dor"]
    cli.main(["data", "fetch", "zoning-rules"])  # a small layer is not asked about
    assert calls == ["nal-prior-dor", "zoning-rules"]


def test_fetch_all_skips_over_100_mb_layers_unless_allow_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Any] = []

    def capture(counties: Any, max_bytes: Any = None, **k: Any) -> list[Any]:
        seen.append(max_bytes)
        return []

    monkeypatch.setattr(registry, "fetch_all", capture)
    cli.main(["data", "fetch", "--all"])
    cli.main(["data", "fetch", "--all", "--sample"])
    cli.main(["data", "fetch", "--all", "--allow-large"])
    assert seen == [registry.SAMPLE_MAX_BYTES, registry.SAMPLE_MAX_BYTES, None]


def test_a_skipped_layer_names_the_command_that_fetches_it_on_purpose() -> None:
    state = next(s for s in registry.scan() if s.id == "nal-prior-dor")
    text = registry.skipped_problem(state)
    assert "872,655,425" in text
    assert "b2p data fetch nal-prior-dor --counties 11 --allow-large" in text


def test_the_readme_says_make_fetch_skips_large_downloads() -> None:
    root = Path(__file__).resolve().parents[2]
    readme = (root / "README.md").read_text(encoding="utf-8")
    row = next(x for x in readme.splitlines() if x.startswith("| `make fetch` |"))
    assert "100 MB" in row and "--allow-large" in row
