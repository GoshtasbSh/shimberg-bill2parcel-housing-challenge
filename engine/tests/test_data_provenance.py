"""Tests of docs/DATA_PROVENANCE.md (TL-5, challenge template docs/DATA_PROVENANCE.md),
which tools/data_provenance.py generates from data.lock and the layer manifests.

They check that the committed file equals the generator's output, that every current
data.lock source has a row with its URL, dates, licence class, category and release
status, that the release column agrees with b2p.release, and that every category comes
from the reviewed table. Session V34 made them (2026-11-22).
"""

import importlib.util
from pathlib import Path
from types import ModuleType

from b2p import release
from b2p.datalock import LockRow, current_rows, read_lock

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "DATA_PROVENANCE.md"


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "data_provenance_tool", ROOT / "tools" / "data_provenance.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rows() -> list[LockRow]:
    return list(current_rows(read_lock(ROOT / "data.lock")).values())


def test_the_committed_file_equals_the_generator_output() -> None:
    assert TARGET.read_text(encoding="utf-8") == tool().render(ROOT), (
        "docs/DATA_PROVENANCE.md is stale: run make docs"
    )


def test_the_check_mode_fails_on_a_stale_file(tmp_path: Path) -> None:
    stale = tmp_path / "DATA_PROVENANCE.md"
    stale.write_text("# stale\n", encoding="utf-8")
    assert tool().main(["--check", str(stale)]) == 1
    assert stale.read_text(encoding="utf-8") == "# stale\n"


def test_every_current_lock_source_has_a_row_with_its_url_and_dates() -> None:
    text = tool().render(ROOT)
    for row in _rows():
        line = next(
            (x for x in text.splitlines() if x.startswith(f"| `{row.source}` |")), None
        )
        assert line is not None, row.source
        assert str(row.url) in line, row.source
        assert row.fetched_at.date().isoformat() in line, row.source
        assert row.licence_class in line, row.source


def test_the_release_column_agrees_with_b2p_release() -> None:
    t = tool()
    for row in _rows():
        held = release.withheld(row)
        want = "ships (release asset)" if held is None else f"withheld: {held.short}"
        assert t.release_status(row) == want, row.source
    shipped = {r.source for r in _rows() if release.withheld(r) is None}
    assert shipped == set(release.SHIPPABLE_LAYERS)


def test_every_source_has_a_reviewed_category() -> None:
    t = tool()
    for row in _rows():
        assert t.category(row.source) in t.CATEGORIES, row.source


def test_counsel_sources_never_read_as_shipped() -> None:
    t = tool()
    for row in _rows():
        if row.source.startswith(release.COUNSEL_PREFIXES):
            assert t.release_status(row) == "withheld: counsel", row.source
