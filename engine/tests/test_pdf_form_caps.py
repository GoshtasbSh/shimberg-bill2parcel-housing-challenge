# These tests check that the income-limits-fhfc and millage-dor PDF readers stop a page
# that draws one form XObject many times, by form calls and by characters while reading.
# Session 03 made them; the hostile PDF is synthetic and written into tmp_path.
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from synth import REAL_LAYERS
from synth_pdf import form_calls_pdf


def _load(layer: str, script: str) -> ModuleType:
    path = REAL_LAYERS / layer / script
    spec = importlib.util.spec_from_file_location(f"syn_caps_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FHFC = _load("income-limits-fhfc", "fetch.py")
TACD = _load("millage-dor", "pdf_text.py")


def _write(tmp_path: Path, calls: int, text_len: int) -> Path:
    path = tmp_path / "forms.pdf"
    path.write_bytes(form_calls_pdf(calls, text_len))
    return path


# Run one reader in a child process and print how much its peak resident memory grew
# while reading; ru_maxrss is bytes on macOS and kilobytes on Linux.
_CHILD = """
import importlib.util, resource, sys
spec = importlib.util.spec_from_file_location("reader", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
scale = 1 if sys.platform == "darwin" else 1024
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale
try:
    getattr(module, sys.argv[2])(__import__("pathlib").Path(sys.argv[3]))
except ValueError as exc:
    print(exc)
print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale - before)
"""


def _growth(script: Path, reader: str, pdf: Path) -> tuple[str, int]:
    """Return the reader's error message and its peak memory growth in bytes."""
    args = [sys.executable, "-c", _CHILD, str(script), reader, str(pdf)]
    out = subprocess.run(  # noqa: S603 - this interpreter and test-made paths only
        args, capture_output=True, text=True, check=True, timeout=120
    )
    message, grew = out.stdout.strip().splitlines()[-2:]
    return message, int(grew)


def test_limits_reader_refuses_a_page_drawing_forms_more_often_than_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_FORM_CALLS", 3)
    with pytest.raises(ValueError, match="^forms.pdf draws forms more than 3 times"):
        FHFC.page_texts(_write(tmp_path, 4, 10))


def test_limits_reader_reads_a_page_drawing_forms_up_to_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FHFC, "MAX_FORM_CALLS", 3)
    assert FHFC.page_texts(_write(tmp_path, 3, 10))[0].count("A") >= 30


def test_limits_reader_stops_at_the_character_cap_while_a_page_is_read(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, 100, 100_000)  # 10,000,000 characters if read whole
    script = REAL_LAYERS / "income-limits-fhfc" / "fetch.py"
    message, grew = _growth(script, "page_texts", path)
    assert message == "forms.pdf holds more than 1000000 characters"
    assert grew < 100_000_000


def test_tacd_reader_refuses_a_page_drawing_forms_more_often_than_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_FORM_CALLS", 3)
    with pytest.raises(ValueError, match="^forms.pdf draws forms more than 3 times"):
        TACD.pages_of(_write(tmp_path, 4, 10))


def test_tacd_reader_reads_a_page_drawing_forms_up_to_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_FORM_CALLS", 3)
    assert TACD.pages_of(_write(tmp_path, 3, 10))[0][0].count("A") >= 30


def test_tacd_reader_stops_at_the_character_cap_while_a_page_is_read(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, 100, 100_000)
    script = REAL_LAYERS / "millage-dor" / "pdf_text.py"
    message, grew = _growth(script, "pages_of", path)
    assert message == "forms.pdf holds more than 1000000 characters"
    assert grew < 100_000_000


def test_tacd_reader_refuses_a_pdf_with_more_pages_than_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(TACD, "MAX_PAGES", 0)
    with pytest.raises(ValueError, match="^forms.pdf has more than 0 pages"):
        TACD.pages_of(_write(tmp_path, 1, 10))


@pytest.mark.parametrize(
    ("module", "read"), [(FHFC, FHFC.page_texts), (TACD, TACD.pages_of)]
)
def test_both_readers_name_the_file_when_a_page_reaches_too_many_forms(
    module: ModuleType, read: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_FORM_CALLS", 0)
    with pytest.raises(
        ValueError, match="^forms.pdf reaches more than 0 form XObjects"
    ):
        read(_write(tmp_path, 1, 10))  # type: ignore[operator]
