# These tests check that millage-dor names each TACD millage part by the column it sits
# under, and refuses odd files with a clear message. Session 03 made them after a
# review found MSTU-Law unverified; PDFs copy the real 2025 Alachua x layout.
import io
import zipfile
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p.manifests import load_layer
from b2p.registry import fetch_function
from synth import REAL_LAYERS
from synth_millage import (
    COLUMNS,
    LABELS,
    RIGHT,
    TACD,
    TACD_ROWS,
    county_xlsx,
    pdf,
    tacd_lines,
    tacd_pdf,
    tacd_xlsx,
)
from synth_nal import API
from test_layer_millage import ALACHUA_PDF, by_code, data, portal, run, use

__all__ = ["data", "portal"]  # pytest fixtures used by name below
LEE = "2025 Lee TACD.xlsx"


def named(out: Path, code: str) -> dict[str, float]:
    row = by_code(out)[11, code]
    names, parts = row["component_names"], row["components"]
    assert isinstance(names, list) and isinstance(parts, list)
    assert len(names) == len(parts)
    return dict(zip(names, parts, strict=True))


def fetch_with_pdf_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: float
) -> None:
    """Run one fetch of Alachua with a pdf_text limit changed for that fetch only."""
    fetch = fetch_function("millage-dor", REAL_LAYERS)
    monkeypatch.setattr(fetch.__globals__["_PDF"], name, value)
    out = tmp_path / "out"
    out.mkdir()
    fetch(out, [11])


def test_millage_names_the_mstu_law_part_of_an_unincorporated_tacd_code(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    assert named(out, "0200") == {
        "County Operating": 7.6,
        "County Children's Trust": 0.45,
        "County MSTU-Law": 3.5678,
        "Library Operating": 0.9374,
        "School Required Local": 3.003,
        "School Discretionary": 3.248,
        "WMD Saint Johns": 0.1793,
    }


def test_millage_gives_a_city_tacd_code_a_city_part_and_no_mstu_law_part(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    parts = named(out, "3700")
    assert parts["City Operating"] == 6.7297
    assert parts["WMD Suwannee"] == 0.2812
    assert "County MSTU-Law" not in parts


def test_millage_refuses_a_tacd_part_that_does_not_sit_under_exactly_one_column(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    right = [*RIGHT]
    right[3] = 350.0  # 3.5678 now straddles MSTU-Unincorp and MSTU-Law
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(right=right)})
    with pytest.raises(ValueError, match="column"):
        run(tmp_path)


def test_millage_refuses_a_tacd_pdf_whose_column_header_changed(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    labels = LABELS.replace("MSTU-Law", "MSTU-Police")
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(labels=labels)})
    with pytest.raises(ValueError, match="column header"):
        run(tmp_path)


def test_millage_refuses_a_tacd_pdf_whose_header_is_one_run_of_text(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines())})
    with pytest.raises(ValueError, match="column header"):
        run(tmp_path)


def test_millage_refuses_a_tacd_row_whose_parts_do_not_match_their_positions(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    columns = {**COLUMNS, "3600": [0, 1, 5, 7, 8, 10, 10]}  # two parts, one column
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(columns=columns)})
    with pytest.raises(ValueError, match="column"):
        run(tmp_path)


def test_millage_refuses_a_digit_line_that_is_not_a_tacd_row_instead_of_dropping_it(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    odd = [*TACD_ROWS, TACD_ROWS[0].replace("0200 7,826", "0201 7.826")]
    use(portal, county_xlsx(), {ALACHUA_PDF: tacd_pdf(rows=odd)})
    with pytest.raises(ValueError, match="cannot read"):
        run(tmp_path)


def test_millage_stops_reading_a_tacd_pdf_after_its_time_budget(
    portal: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="seconds"):
        fetch_with_pdf_limit(tmp_path, monkeypatch, "MAX_SECONDS", -1.0)


def test_millage_refuses_a_tacd_pdf_with_more_page_content_than_its_cap(
    portal: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="content"):
        fetch_with_pdf_limit(tmp_path, monkeypatch, "MAX_CONTENT", 100)


def test_millage_names_each_tacd_workbook_part_by_its_authority_code_and_name(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [46])
    row = by_code(out)[46, "0002"]
    assert row["component_names"] == ["004 SYN SCHOOL", "005 SYN COUNTY"]


def test_millage_refuses_a_negative_millage_number(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {LEE: tacd_xlsx([["003", "SYN NEG", -1.0]])})
    with pytest.raises(ValueError, match="negative"):
        run(tmp_path, [46])


def patched(workbook: bytes, old: bytes, new: bytes, whole: bool = False) -> bytes:
    """Return the workbook with old replaced by new in its first sheet's XML (or the
    whole sheet XML replaced by new)."""
    src, out = zipfile.ZipFile(io.BytesIO(workbook)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            body = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                body = new if whole else body.replace(old, new)
            dst.writestr(item, body)
    return out.getvalue()


def test_millage_refuses_a_huge_integer_millage_with_a_clear_message(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    big = tacd_xlsx([["003", "SYN BIG", 9.12345]])
    big = patched(big, b"<v>9.12345</v>", b"<v>" + b"9" * 400 + b"</v>")
    use(portal, county_xlsx(), {LEE: big})
    with pytest.raises(ValueError, match="too large"):
        run(tmp_path, [46])


def test_millage_refuses_a_malformed_tacd_workbook_with_a_clear_message(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(
        portal,
        county_xlsx(),
        {LEE: patched(tacd_xlsx(), b"", b"<worksheet><sheetData><row", True)},
    )
    with pytest.raises(ValueError, match="not a readable"):
        run(tmp_path, [46])


def test_millage_refuses_a_deeply_nested_tacd_listing_with_a_clear_message(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    portal[API.format(TACD, "Files")] = b"[" * 200_000
    with pytest.raises(ValueError, match="listing"):
        run(tmp_path)


def test_millage_warns_when_the_base_url_override_is_not_the_dor_host(
    portal: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(tmp_path)
    assert "not floridarevenue.com" in capsys.readouterr().err


def test_millage_keeps_earlier_tacd_rows_saved_without_component_names(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    old, _ = run(tmp_path, [46])
    final = data / "millage-dor"
    final.mkdir(parents=True)
    table = pq.read_table(old / "millage-dor.parquet").drop(["component_names"])
    pq.write_table(table, final / "millage-dor.parquet")
    out, _ = run(tmp_path, [11])
    assert {co for co, _ in by_code(out)} == {11, 46}


def test_millage_manifest_records_the_mstu_law_column_as_verified() -> None:
    m = load_layer(REAL_LAYERS / "millage-dor" / "manifest.yaml")
    limits = " ".join(m.known_limits)
    assert "component_names" in m.fields
    assert "County MSTU-Law" in limits and "NOT VERIFIED" not in limits
