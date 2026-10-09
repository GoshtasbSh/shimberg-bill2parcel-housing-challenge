# These tests check that an xlsx is refused before openpyxl parses it when it floods
# elements that are not cells: elements loose in sheetData, cells outside any row, a
# styles part of <xf/> items, one shared string of many runs, a workbook part of many
# sheet entries, or one cell of many children; and that cell and shared string names
# count as items only in the parts openpyxl streams, with no content type or
# relationship routing those parts to a whole read. Session 03 made them after reviews
# found each of these cost hundreds of MB to GB of memory from a few KB of zip.
import importlib.util
import io
import zipfile
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest
from b2p import xlsx_rows, zip_guard
from b2p.xlsx_rows import read_rows
from b2p.zip_guard import check_cells
from synth_xlsx import in_sheet_data, with_member, with_part

LAYERS = Path(__file__).resolve().parents[2] / "layers"
_SST = b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'


def _book() -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["name", "value"])
    sheet.append(["row 0", 0])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _write(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "book.xlsx"
    path.write_bytes(body)
    return path


def _never_open(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    opened: list[Path] = []
    monkeypatch.setattr(
        xlsx_rows.openpyxl, "load_workbook", lambda p, **_: opened.append(p)
    )
    return opened


def _millage_cells() -> Any:
    spec = importlib.util.spec_from_file_location(
        "b2p_test_xlsx_element_caps", LAYERS / "millage-dor" / "xlsx_cells.py"
    )
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_read_rows_refuses_a_million_elements_loose_in_sheet_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _never_open(monkeypatch)
    path = _write(tmp_path, in_sheet_data(_book(), b"<x/>" * 1_000_000))
    with pytest.raises(ValueError, match="elements outside cells"):
        read_rows(path, "Data", 100, 5, max_cells=10_000_000)
    assert opened == []


def test_read_rows_refuses_a_million_cells_outside_any_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _never_open(monkeypatch)
    path = _write(tmp_path, in_sheet_data(_book(), b"<c/>" * 1_000_000))
    with pytest.raises(ValueError, match="elements outside cells"):
        read_rows(path, "Data", 100, 5, max_cells=10_000_000)
    assert opened == []


def test_read_rows_refuses_a_styles_part_of_a_million_xf_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _never_open(monkeypatch)
    flood = b'<cellXfs count="1000000">' + b"<xf/>" * 1_000_000
    path = _write(
        tmp_path, with_part(_book(), "xl/styles.xml", b'<cellXfs count="1">', flood)
    )
    with pytest.raises(ValueError, match="xl/styles.xml.*elements outside cells"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_read_rows_refuses_one_shared_string_of_a_million_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _never_open(monkeypatch)
    table = _SST + b"<si>" + b"<r><t/></r>" * 1_000_000 + b"</si></sst>"
    path = _write(tmp_path, with_member(_book(), "xl/sharedStrings.xml", table))
    with pytest.raises(ValueError, match="more than 100 elements"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_read_rows_refuses_a_workbook_part_of_three_hundred_thousand_sheets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _never_open(monkeypatch)
    sheets = b"<sheets>" + b'<sheet name="s" sheetId="9"/>' * 300_000
    path = _write(tmp_path, with_part(_book(), "xl/workbook.xml", b"<sheets>", sheets))
    with pytest.raises(ValueError, match="xl/workbook.xml.*elements outside cells"):
        read_rows(path, "Data", 100, 5)
    assert opened == []


def test_check_cells_refuses_a_cell_of_more_than_a_hundred_elements(
    tmp_path: Path,
) -> None:
    cell = b"<c>" + b"<x/>" * 101 + b"</c>"
    path = _write(tmp_path, in_sheet_data(_book(), b"<row>" + cell + b"</row>"))
    with pytest.raises(ValueError, match="more than 100 elements"):
        check_cells(path, 5, 1_000)


def test_check_cells_reads_a_cell_of_a_hundred_elements(tmp_path: Path) -> None:
    cell = b"<c>" + b"<x/>" * 100 + b"</c>"
    path = _write(tmp_path, in_sheet_data(_book(), b"<row>" + cell + b"</row>"))
    check_cells(path, 5, 1_000)


def _zip_of(tmp_path: Path, name: str, body: bytes) -> Path:
    """Write a zip of one member, so every element check_cells counts is known."""
    path = tmp_path / "one.xlsx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, body)
    return path


@pytest.mark.parametrize(("cap", "refused"), [(20, True), (21, False)])
def test_check_cells_counts_the_runs_inside_shared_strings_as_other_elements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: int, refused: bool
) -> None:
    table = b"<sst>" + b"<si><r><t/></r></si>" * 10 + b"</sst>"  # 1 + 10 * 2 others
    path = _zip_of(tmp_path, "xl/sharedStrings.xml", table)
    monkeypatch.setattr(zip_guard, "MAX_OTHER_ELEMENTS", cap)
    if refused:
        with pytest.raises(ValueError, match=f"more than {cap} elements outside"):
            check_cells(path, 5, 1_000)
    else:
        check_cells(path, 5, 1_000)


@pytest.mark.parametrize(("cap", "refused"), [(6, True), (7, False)])
def test_check_cells_counts_rows_as_other_elements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: int, refused: bool
) -> None:
    sheet = b"<worksheet><sheetData>" + b"<row/>" * 5 + b"</sheetData></worksheet>"
    path = _zip_of(tmp_path, "xl/worksheets/sheet1.xml", sheet)
    monkeypatch.setattr(zip_guard, "MAX_OTHER_ELEMENTS", cap)
    if refused:
        with pytest.raises(ValueError, match=f"more than {cap} elements outside"):
            check_cells(path, 5, 1_000)
    else:
        check_cells(path, 5, 1_000)


def test_the_other_element_cap_is_two_hundred_thousand() -> None:
    assert zip_guard.MAX_OTHER_ELEMENTS == 200_000


def test_a_part_that_breaks_inside_a_row_leaves_no_open_row_for_the_next_part(
    tmp_path: Path,
) -> None:
    broken = b"<worksheet><sheetData><row>" + b"<c/>" * 4 + b"<oops></worksheet>"
    chain = b"<calcChain>" + b'<c r="A1" i="1"/>' * 3 + b"</calcChain>"
    book = with_member(_book(), "xl/worksheets/broken.xml", broken)
    path = _write(tmp_path, with_member(book, "xl/zz-calcChain.xml", chain))
    check_cells(path, 5, 1_000)


def test_millage_read_sheet_refuses_a_styles_part_of_a_million_xf_items(
    tmp_path: Path,
) -> None:
    flood = b'<cellXfs count="1000000">' + b"<xf/>" * 1_000_000
    path = _write(
        tmp_path, with_part(_book(), "xl/styles.xml", b'<cellXfs count="1">', flood)
    )
    with pytest.raises(ValueError, match="elements outside cells"):
        _millage_cells().read_sheet(path, "Data", 10, 5, 20_000_000)


@pytest.mark.parametrize(("cap", "refused"), [(29, True), (30, False)])
def test_check_cells_counts_si_items_outside_the_shared_strings_part_as_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: int, refused: bool
) -> None:
    # openpyxl reads xl/styles.xml whole, so an <si> there is no shared string.
    styles = b"<styleSheet>" + b'<si a="" b="" c=""/>' * 10 + b"</styleSheet>"
    path = _zip_of(tmp_path, "xl/styles.xml", styles)
    monkeypatch.setattr(zip_guard, "MAX_OTHER_ATTRIBUTES", cap)
    if refused:
        with pytest.raises(ValueError, match=f"more than {cap} attributes outside"):
            check_cells(path, 5, 1_000)
    else:
        check_cells(path, 5, 1_000)


@pytest.mark.parametrize(("cap", "refused"), [(22, True), (23, False)])
def test_check_cells_counts_rows_and_cells_outside_a_worksheet_part_as_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cap: int, refused: bool
) -> None:
    row = b"<row>" + b"<c>" + b"<x/>" * 10 + b"</c>" + b"<c/>" * 10 + b"</row>"
    styles = b"<styleSheet>" + row + b"</styleSheet>"  # 1 + 1 + 11 + 10 others
    path = _zip_of(tmp_path, "xl/styles.xml", styles)
    monkeypatch.setattr(zip_guard, "MAX_OTHER_ELEMENTS", cap)
    if refused:
        with pytest.raises(ValueError, match=f"more than {cap} elements outside"):
            check_cells(path, 50, 1_000)
    else:
        check_cells(path, 50, 1_000)


def test_check_cells_refuses_a_content_type_that_makes_a_worksheet_the_workbook(
    tmp_path: Path,
) -> None:
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    types = b'<Types><Override PartName="/xl/worksheets/sheet1.xml" ContentType="%s"/>'
    path = _zip_of(tmp_path, "[Content_Types].xml", types % main.encode() + b"</Types>")
    with pytest.raises(ValueError, match="xl/worksheets/sheet1.xml"):
        check_cells(path, 5, 1_000)


@pytest.mark.parametrize(
    "target", ["sharedStrings.xml", "/xl/sharedStrings.xml", "xl/sharedStrings.xml"]
)
def test_check_cells_refuses_a_relationship_that_reads_shared_strings_whole(
    tmp_path: Path, target: str
) -> None:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    rels = b'<Relationships><Relationship Id="r" Type="%s" Target="%s"/>' % (
        (kind + "externalLink").encode(),
        target.encode(),
    )
    path = _zip_of(tmp_path, "xl/_rels/workbook.xml.rels", rels + b"</Relationships>")
    with pytest.raises(ValueError, match="xl/sharedStrings.xml"):
        check_cells(path, 5, 1_000)


def test_check_cells_refuses_a_chartsheet_relationship_to_a_worksheet_part(
    tmp_path: Path,
) -> None:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    rels = b'<Relationships><Relationship Id="r" Type="%s" Target="%s"/>' % (
        (kind + "chartsheet").encode(),
        b"worksheets/sheet1.xml",
    )
    path = _zip_of(tmp_path, "xl/_rels/workbook.xml.rels", rels + b"</Relationships>")
    with pytest.raises(ValueError, match="xl/worksheets/sheet1.xml"):
        check_cells(path, 5, 1_000)


def test_check_cells_reads_shared_strings_and_a_sheet_routed_as_excel_routes_them(
    tmp_path: Path,
) -> None:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    ml = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    path = tmp_path / "book.xlsx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            f'<Types><Override PartName="/xl/worksheets/sheet1.xml" '
            f'ContentType="{ml}worksheet+xml"/><Override '
            f'PartName="/xl/sharedStrings.xml" ContentType="{ml}sharedStrings+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships><Relationship Id="1" Type="{kind}worksheet" '
            f'Target="worksheets/sheet1.xml"/><Relationship Id="2" '
            f'Type="{kind}sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/sharedStrings.xml", "<sst>" + "<si><t>a</t></si>" * 9 + "</sst>"
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            "<worksheet><sheetData>"
            + "<row><c><v>1</v></c></row>" * 9
            + "</sheetData></worksheet>",
        )
    check_cells(path, 5, 1_000)


def test_check_cells_judges_a_relationship_by_its_type_not_a_content_type_attribute(
    tmp_path: Path,
) -> None:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    rels = b'<Relationships><Relationship Id="r" Type="%s" ContentType="%s" ' % (
        (kind + "chartsheet").encode(),
        b"x.worksheet+xml",
    )
    rels += b'Target="worksheets/sheet1.xml"/></Relationships>'
    path = _zip_of(tmp_path, "xl/_rels/workbook.xml.rels", rels)
    with pytest.raises(ValueError, match="chartsheet"):
        check_cells(path, 5, 1_000)
