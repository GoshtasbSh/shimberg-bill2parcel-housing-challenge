# These tests check the make fetch-sample and make fetch targets and docs/data.md.
# Session 02 made them; they read the Makefile and the docs and never touch the network.
import re
import shlex
from pathlib import Path

import pytest
from b2p import cli, registry
from b2p.manifests import load_layer
from b2p.registry import LayerState, read_index

ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = ROOT / "Makefile"
DATA_DOC = ROOT / "docs" / "data.md"
PREFIX = ["uv", "run", "b2p"]


def recipe(target: str) -> list[str]:
    """Return the command lines of one Makefile target, without the leading tab."""
    lines = MAKEFILE.read_text(encoding="utf-8").splitlines()
    start = lines.index(f"{target}:") + 1
    body = []
    for line in lines[start:]:
        if not line.startswith("\t"):
            break
        body.append(line[1:].lstrip("@"))
    return body


def phony() -> set[str]:
    text = MAKEFILE.read_text(encoding="utf-8")
    found = re.search(r"^\.PHONY:(.*)$", text, re.MULTILINE)
    assert found is not None
    return set(found[1].split())


# Session F7 for V34 (G1): the max_bytes each target's fetch_all call asked for.
caps: list[int | None] = []


def run_target(target: str, monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Run the target's b2p line through the real parser with fetch_all recorded."""
    [line] = recipe(target)
    argv = shlex.split(line)
    assert argv[:3] == PREFIX
    calls: list[object] = []
    caps.clear()

    def fake_fetch_all(
        counties: list[int] | None = None, max_bytes: int | None = None
    ) -> list[LayerState]:
        calls.append(counties)
        caps.append(max_bytes)
        return []

    # b2p data fetch imports fetch_all from b2p.registry when it runs.
    monkeypatch.setattr(registry, "fetch_all", fake_fetch_all)
    assert cli.main(argv[3:]) == 0
    return calls


def test_fetch_sample_target_fetches_alachua_for_every_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert "fetch-sample" in phony()
    assert run_target("fetch-sample", monkeypatch) == [[11]]
    assert caps == [100_000_000]  # G1: the sample fetch skips any download over 100 MB


def test_fetch_target_fetches_alachua_only_on_the_local_machine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A3 (team lead, 2026-11-06): make fetch is Alachua only unless B2P_STATEWIDE=1."""
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    assert "fetch" in phony()
    assert run_target("fetch", monkeypatch) == [[11]]
    # V20-alachua (lead, 2026-11-22): make fetch is capped at 100 MB too; a larger
    # single download needs --allow-large (CLAUDE.md: ask first)
    assert caps == [100_000_000]


def test_fetch_target_fetches_every_county_only_on_the_statewide_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert run_target("fetch", monkeypatch) == [None]


def sections(text: str) -> dict[str, str]:
    """Return the body under each '## heading' of a markdown text, by heading."""
    parts = re.split(r"^## +(.+)$", text, flags=re.MULTILINE)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def test_docs_data_lists_every_layer_with_license_and_refresh() -> None:
    by_heading = sections(DATA_DOC.read_text(encoding="utf-8"))
    entries = read_index(ROOT / "layers")
    assert len(entries) >= 5
    for entry in entries:
        m = load_layer(ROOT / "layers" / entry.id / "manifest.yaml")
        bodies = [b for h, b in by_heading.items() if h.split()[0] == entry.id]
        assert len(bodies) == 1, f"docs/data.md needs one section for {entry.id}"
        flat = " ".join(bodies[0].split())
        assert f"License: {m.license}" in flat, entry.id
        assert f"Refresh: {m.refresh_cadence}" in flat, entry.id
        if m.source_url:
            assert m.source_url in flat, entry.id
        if m.fetch_command:
            assert m.fetch_command in flat, entry.id


def test_docs_data_names_the_data_folder_and_geodatabase_variables() -> None:
    text = DATA_DOC.read_text(encoding="utf-8")
    for name in ("B2P_DATA_DIR", "B2P_FGIO_GDB", "B2P_FGIO_LAYER", "incoming/nal-dor"):
        assert name in text, name


def test_docs_data_states_the_layer_count_of_the_index_and_its_parts() -> None:
    text = " ".join(DATA_DOC.read_text(encoding="utf-8").split())
    count = len(read_index(ROOT / "layers"))
    assert f"The index lists {count} layers" in text
    assert "property-insurance" in text.split(f"The index lists {count} layers")[1]
