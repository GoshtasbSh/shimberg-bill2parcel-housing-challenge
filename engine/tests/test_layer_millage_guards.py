# These tests check that the millage-dor fetch refuses hostile or broken files quickly.
# Session 03 made them after a review: long PDF lines, sparse wide workbooks, odd
# listings, infinite or absurd numbers, the title phrase repeated on one line and the
# local http switch, on the layer tests' fake portal.
import contextlib
import io
import json
import tracemalloc
import zipfile
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from b2p.registry import fetch_function
from synth import REAL_LAYERS
from synth_millage import (
    TACD,
    TACD_ROWS,
    county_rows,
    county_xlsx,
    pdf,
    tacd_lines,
    tacd_pdf,
    tacd_xlsx,
)
from synth_nal import API
from test_layer_millage import ALACHUA_PDF, STANDARD, data, portal, rows, run, use
from test_layer_millage_columns import LEE

__all__ = ["data", "portal"]  # pytest fixtures used by name below


def sparse(book: openpyxl.Workbook, sheet_title: str, rows: int) -> bytes:
    """Return the workbook with one cell in the last column (XFD) of many new rows."""
    sheet = book[sheet_title]
    start = sheet.max_row + 1
    for row in range(start, start + rows):
        sheet.cell(row=row, column=16384, value=1)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def peak_bytes(tmp_path: Path, counties: list[int]) -> int:
    tracemalloc.start()
    with contextlib.suppress(ValueError):
        run(tmp_path, counties)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return peak


class Spy:
    """Wraps a compiled pattern and records the length of every text it runs on."""

    def __init__(self, pattern: Any, seen: list[int]) -> None:
        self.pattern, self.seen = pattern, seen

    def __getattr__(self, name: str) -> Any:
        def call(text: str, *args: Any) -> Any:
            self.seen.append(len(text))
            return getattr(self.pattern, name)(text, *args)

        return call


def longest_text_a_pattern_saw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    """Run one Alachua fetch, expect a 'longer than' refusal, return the longest text
    any TACD line pattern ran on (0 when none ran). This counts work instead of timing
    it, so a busy machine cannot make the test fail."""
    fetch = fetch_function("millage-dor", REAL_LAYERS)
    columns, seen = fetch.__globals__["_PDF"]._COLUMNS, [0]
    for name in ("_START", "_LEAD", "_PART", "_TITLE", "_ROLL"):
        monkeypatch.setattr(columns, name, Spy(getattr(columns, name), seen))
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="longer than"):
        fetch(out, [11])
    return max(seen)


def test_millage_refuses_a_tacd_line_longer_than_any_real_row_without_hanging(
    portal: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hostile = "3600 1 X " + "1.0000 " * 12000 + "12000.0000"  # adds up
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines(rows=[hostile]))})
    assert longest_text_a_pattern_saw(tmp_path, monkeypatch) <= 300


def test_millage_refuses_a_tacd_line_that_repeats_the_title_phrase_without_hanging(
    portal: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hostile = "TAXING AUTHORITY CODE DESCRIPTION - " * 25000  # no COUNTY: slow regex
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf([hostile])})
    assert longest_text_a_pattern_saw(tmp_path, monkeypatch) <= 300


def test_millage_shortens_a_refused_tacd_line_in_its_error_message(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    odd = "12 " + "x" * 290  # starts with a digit, is not a row, fits the line cap
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines(rows=[odd]))})
    with pytest.raises(ValueError, match="cannot read the TACD line") as caught:
        run(tmp_path)
    assert len(str(caught.value)) < 200


def test_millage_refuses_a_millage_above_its_chosen_ceiling(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    big = tacd_xlsx([["003", "SYN BIG", 1e300, 1e300]])  # adds up, still absurd
    use(portal, county_xlsx(), {LEE: big})
    with pytest.raises(ValueError, match="above"):
        run(tmp_path, [46])


def test_millage_still_reads_a_tacd_name_that_ends_in_a_number(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    row = TACD_ROWS[1].replace("Gainesville", "Gainesville Unit 2")
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(rows=[row])})
    out, _ = run(tmp_path)
    [tacd] = rows(out, "tacd")
    assert tacd["name"] == "Gainesville Unit 2"
    assert tacd["total_millage"] == 22.1474


def test_millage_reads_a_sparse_wide_county_sheet_in_little_memory(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    book = openpyxl.load_workbook(io.BytesIO(county_xlsx()))
    use(portal, sparse(book, "Millage Rates", 300), STANDARD)
    assert peak_bytes(tmp_path, [11]) < 20_000_000


def test_millage_refuses_a_tacd_workbook_with_too_many_rows_in_little_memory(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    from synth_millage import tacd_xlsx

    book = openpyxl.load_workbook(io.BytesIO(tacd_xlsx()))
    hostile = sparse(book, "Auth Matrix", 6000)
    use(portal, county_xlsx(), {"2025 Lee TACD.xlsx": hostile})
    with pytest.raises(ValueError, match="more than"):
        run(tmp_path, [46])
    assert peak_bytes(tmp_path, [46]) < 40_000_000


def test_millage_refuses_a_tacd_listing_entry_that_is_not_an_object(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    portal[API.format(TACD, "Files")] = json.dumps({"value": ["oops"]}).encode()
    with pytest.raises(ValueError, match="listing"):
        run(tmp_path)


def infinite(workbook: bytes, marker: str) -> bytes:
    """Return the workbook with every stored marker number replaced by 1e309 (inf)."""
    src, out = zipfile.ZipFile(io.BytesIO(workbook)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            body = src.read(item.filename)
            dst.writestr(
                item, body.replace(f"<v>{marker}</v>".encode(), b"<v>1e309</v>")
            )
    return out.getvalue()


def test_millage_refuses_an_infinite_millage_number(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    bad: list[list[Any]] = county_rows()
    bad[3][6] = bad[3][7] = bad[3][14] = 9.12345
    use(portal, infinite(county_xlsx(bad), "9.12345"), STANDARD)
    with pytest.raises(ValueError, match="finite"):
        run(tmp_path)


def test_millage_allows_local_http_only_for_a_local_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fetch = fetch_function("millage-dor", REAL_LAYERS)
    seen: list[bool] = []

    def record(*args: object, allow_local_http: bool, **kwargs: object) -> None:
        seen.append(allow_local_http)
        raise ValueError("stop after the first download")

    monkeypatch.setitem(fetch.__globals__, "download", record)
    out = tmp_path / "out"
    out.mkdir()
    for base in (
        "https://mirror.example.org",
        "http://127.0.0.1:9",
        "http://localhost:9",
    ):
        monkeypatch.setenv("B2P_MILLAGE_DOR_BASE_URL", base)
        with pytest.raises(ValueError, match="stop"):
            fetch(out, [11])
    assert seen == [False, True, True]
