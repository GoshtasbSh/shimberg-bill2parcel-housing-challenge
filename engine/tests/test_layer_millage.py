# These tests check the millage-dor layer: county millage and taxing authority codes.
# Session 03 made them; a fake DOR portal on 127.0.0.1 serves synthetic workbooks, PDFs.
import datetime as dt
from collections.abc import Iterator, Sequence
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p.manifests import Snapshot, load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers, local_server
from synth_millage import (
    ALACHUA,
    COUNTY_FILE,
    HEADER,
    TACD_ROWS,
    county_rows,
    county_xlsx,
    millage_routes,
    pdf,
    tacd_lines,
    tacd_xlsx,
)
from synth_nal import Portal

ALACHUA_PDF = "2025 Alachua TACD.pdf"
STANDARD = {ALACHUA_PDF: pdf(tacd_lines()), "2025 Lee TACD.xlsx": tacd_xlsx()}


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.delenv("B2P_MILLAGE_DOR_BASE_URL", raising=False)
    return folder


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    """Serve the standard fake portal; a test may replace the routes it holds."""
    routes = millage_routes(county_xlsx(), STANDARD)
    with local_server(routes, Portal) as base:
        monkeypatch.setenv("B2P_MILLAGE_DOR_BASE_URL", base)
        yield routes


def use(portal: dict[str, bytes], county: bytes, tacd: dict[str, bytes]) -> None:
    portal.clear()
    portal.update(millage_routes(county, tacd))


def run(
    tmp_path: Path, counties: Sequence[int] | None = (11,)
) -> tuple[Path, Snapshot]:
    """Run the real millage-dor fetch.py into a fresh folder; Alachua by default."""
    wanted = None if counties is None else list(counties)
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return out, fetch_function("millage-dor", REAL_LAYERS)(out, wanted)


def rows(out: Path, kind: str) -> list[dict[str, object]]:
    table = pq.read_table(out / "millage-dor.parquet").to_pylist()
    return [r for r in table if r["kind"] == kind]


def by_code(out: Path) -> dict[tuple[int, str], dict[str, object]]:
    return {(r["co_no"], r["tax_auth_cd"]): r for r in rows(out, "tacd")}  # type: ignore[misc]


def test_millage_reads_sixty_seven_county_rows(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    county = rows(out, "county")
    assert sorted(r["co_no"] for r in county) == list(range(11, 78))
    assert all(r["tax_auth_cd"] is None for r in county)


def test_millage_county_row_keeps_alachua_components_by_name(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    [row] = [r for r in rows(out, "county") if r["co_no"] == 11]
    assert row["total_millage"] == 20.8894
    assert row["cw_county_operating"] == 7.6
    assert row["cw_school_operating"] == 6.251
    assert row["ltcw_municipal"] == 3.9911
    assert row["cw_subtotal"] == 15.2384
    assert row["tax_year"] == 2025


def test_millage_keeps_a_blank_levy_cell_as_null_not_zero(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    [row] = [r for r in rows(out, "county") if r["co_no"] == 11]
    assert ALACHUA[1] is None
    assert row["cw_county_debt_service"] is None


def test_millage_maps_dade_and_footnoted_names_to_dor_numbers(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    names = {r["co_no"]: r["county"] for r in rows(out, "county")}
    assert (names[23], names[58], names[59]) == ("Miami-Dade", "Orange", "Osceola")


def test_millage_refuses_a_county_table_that_does_not_add_up(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    bad = county_rows()
    bad[5][-1] = bad[5][-1] + 0.5
    use(portal, county_xlsx(bad), STANDARD)
    with pytest.raises(ValueError, match="does not add up"):
        run(tmp_path)


def test_millage_refuses_a_county_table_missing_a_county(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(county_rows()[:-1]), STANDARD)
    with pytest.raises(ValueError, match="67 counties"):
        run(tmp_path)


def test_millage_refuses_a_county_table_whose_header_changed(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(header=[*HEADER[:-1], "Total"]), STANDARD)
    with pytest.raises(ValueError, match="header"):
        run(tmp_path)


def test_millage_refuses_an_html_page_in_place_of_the_county_workbook(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, b"<html><body>Sorry, something went wrong</body></html>", STANDARD)
    with pytest.raises(ValueError, match="not a readable"):
        run(tmp_path)


def test_millage_reads_the_alachua_tacd_totals(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    codes = by_code(out)
    assert sorted(c for _, c in codes) == ["0200", "3600", "3700", "5700"]
    assert codes[11, "3600"]["total_millage"] == 22.1474
    assert codes[11, "3700"]["total_millage"] == 22.2493
    assert codes[11, "3600"]["name"] == "Gainesville"
    assert codes[11, "3600"]["parcel_count"] == 35076


def test_millage_keeps_tacd_components_in_published_order(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path)
    row = by_code(out)[11, "3700"]
    assert row["components"] == [7.6, 0.45, 0.9374, 3.003, 3.248, 6.7297, 0.2812]
    assert row["cw_county_operating"] is None


def test_millage_refuses_a_tacd_pdf_for_another_county(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines("BAKER"))})
    with pytest.raises(ValueError, match="ALACHUA"):
        run(tmp_path)


def test_millage_refuses_a_tacd_row_whose_parts_miss_the_total(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    wrong = [TACD_ROWS[1].replace("22.1474", "22.1475")]
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines(rows=wrong))})
    with pytest.raises(ValueError, match="does not add up"):
        run(tmp_path)


def test_millage_refuses_a_tacd_line_it_cannot_read(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    odd = [*TACD_ROWS, "4600 1,237 Hawthorne see note 25.4177"]
    use(portal, county_xlsx(), {ALACHUA_PDF: pdf(tacd_lines(rows=odd))})
    with pytest.raises(ValueError, match="cannot read"):
        run(tmp_path)


def test_millage_reads_a_tacd_workbook_with_district_code_and_millage(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    out, _ = run(tmp_path, [46])
    codes = by_code(out)
    assert codes[46, "0001"]["total_millage"] == 9.7603
    assert codes[46, "0002"]["components"] == [2.248, 3.7623]


def test_millage_refuses_a_tacd_workbook_with_an_unknown_layout(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {"2025 Lee TACD.xlsx": county_xlsx()})
    with pytest.raises(ValueError, match="layout"):
        run(tmp_path, [46])


def test_millage_refuses_an_old_xls_tacd_file_with_a_clear_message(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    use(portal, county_xlsx(), {"2025 Baker TACD.xls": b"\xd0\xcf\x11\xe0"})
    with pytest.raises(ValueError, match=r"\.xls"):
        run(tmp_path, [12])


def test_millage_refuses_a_requested_county_without_a_tacd_file(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="no TACD file"):
        run(tmp_path, [12])


def test_millage_skips_unreadable_tacd_files_when_fetching_every_county(
    portal: dict[str, bytes], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tacd = {**STANDARD, "2025 Baker TACD.xls": b"\xd0\xcf\x11\xe0"}
    use(portal, county_xlsx(), tacd)
    out, _ = run(tmp_path, None)
    assert {co for co, _ in by_code(out)} == {11, 46}
    assert "12 Baker" in capsys.readouterr().err


def test_millage_refuses_a_workbook_that_unpacks_too_large(
    portal: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function("millage-dor", REAL_LAYERS)
    monkeypatch.setitem(fetch.__globals__, "MAX_UNZIPPED_BYTES", 1_000)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="limit"):
        fetch(out, [11])


def test_millage_snapshot_date_is_the_newest_file_date(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    _, snap = run(tmp_path)
    assert snap.date == dt.date(2025, 9, 23)  # Last-Modified of the fake server


def test_millage_deletes_the_raw_downloads(
    portal: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    run(tmp_path)
    left = [p.name for p in (data / "tmp").rglob("*") if p.is_file()]
    assert left == []


def test_millage_keeps_tacd_rows_of_counties_fetched_earlier(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer("millage-dor", [46], layers)
    state = fetch_layer("millage-dor", [11], layers)
    assert state.status == "connected"
    final = Path(str(tmp_path / "data")) / "millage-dor"
    assert {co for co, _ in by_code(final)} == {11, 46}


def test_millage_fetch_failure_keeps_the_old_data(
    portal: dict[str, bytes], tmp_path: Path
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer("millage-dor", [11], layers)
    use(portal, county_xlsx(county_rows()[:-1]), STANDARD)
    with pytest.raises(ValueError):
        fetch_layer("millage-dor", [11], layers)
    final = tmp_path / "data" / "millage-dor"
    assert len(rows(final, "county")) == 67
    manifest = load_layer(layers / "millage-dor" / "manifest.yaml")
    assert manifest.status == "connected"


def test_millage_manifest_states_the_join_rule_and_the_missing_license() -> None:
    m = load_layer(REAL_LAYERS / "millage-dor" / "manifest.yaml")
    assert m.license.startswith("no license stated by publisher (checked https://")
    assert "tax_auth_cd" in m.join_key and "millage_source" in m.join_key
    assert m.status == "stale" and m.snapshot is None
    assert m.source_url is not None
    assert m.source_url.endswith(COUNTY_FILE.rsplit("/", 1)[1])
