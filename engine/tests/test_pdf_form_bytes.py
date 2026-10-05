# These tests check that the income-limits-fhfc and millage-dor PDF readers count the
# decoded bytes of every form XObject a page reaches, nested ones too, against their
# content cap before pypdf parses any operator. Session 03 made them after a review
# found a 27 KB PDF whose one form held 3,000,000 operators and ran past the time cap.
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from synth import REAL_LAYERS
from synth_pdf import dense_form_pdf


def _load(layer: str, script: str) -> ModuleType:
    path = REAL_LAYERS / layer / script
    spec = importlib.util.spec_from_file_location(f"syn_bytes_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _load("income-limits-fhfc", "fetch.py")
TACD = _load("millage-dor", "pdf_text.py")
OPS = 2_000  # 12,000 decoded form bytes; the page content itself is 7 bytes


def _write(tmp_path: Path, nested: bool = False) -> Path:
    path = tmp_path / "dense.pdf"
    path.write_bytes(dense_form_pdf(OPS, nested))
    return path


def test_limits_reader_counts_a_form_stream_against_the_content_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_CONTENT", 10_000)
    with pytest.raises(ValueError, match="^dense.pdf has more than 10000 content"):
        FHFC.page_texts(_write(tmp_path))


def test_limits_reader_counts_a_nested_form_inside_a_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_CONTENT", 10_000)
    with pytest.raises(ValueError, match="^dense.pdf has more than 10000 content"):
        FHFC.page_texts(_write(tmp_path, nested=True))


def test_limits_reader_reads_a_form_under_the_content_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_CONTENT", 13_000)
    assert FHFC.page_texts(_write(tmp_path)) == [""]


def test_tacd_reader_counts_a_form_stream_against_the_content_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_CONTENT", 10_000)
    with pytest.raises(ValueError, match="^dense.pdf has more than 10000 content"):
        TACD.pages_of(_write(tmp_path))


def test_tacd_reader_counts_a_nested_form_inside_a_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_CONTENT", 10_000)
    with pytest.raises(ValueError, match="^dense.pdf has more than 10000 content"):
        TACD.pages_of(_write(tmp_path, nested=True))


def test_tacd_reader_reads_a_form_under_the_content_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_CONTENT", 13_000)
    assert TACD.pages_of(_write(tmp_path))[0][0] == ""
