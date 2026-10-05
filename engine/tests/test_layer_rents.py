# These tests check the rents-hud layer, which reads HUD FY2027 county and ZIP rents.
# Session 03 made them; synthetic workbooks shaped like the HUD files are built at test
# time and served from 127.0.0.1, so no data file is committed and no network is used.
import datetime as dt
import io
import os
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pyarrow.parquet as pq
import pytest
from b2p.download import DownloadError
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, SYN_COUNTIES, Routes, copy_real_layers, local_server
from synth_xlsx import with_dimension, with_row_below

COUNTY = "/FY27_FMRs.xlsx"
SAFMR = "/FY27_safmrs.xlsx"
COUNTY_HEAD = [
    "stusps", "state", "hud_area_code", "countyname", "county_town_name", "metro",
    "hud_area_name", "fips", "pop2024", "fmr_0", "fmr_1", "fmr_2", "fmr_3", "fmr_4",
]  # fmt: skip
# The real SAFMR header cells hold line breaks; 90% and 110% payment standards follow.
SAFMR_HEAD = ["ZIP\nCode", "HUD Area Code", "HUD Fair Market Rent Area Name"]
for n in range(5):
    SAFMR_HEAD += [f"SAFMR\n{n}BR", f"SAFMR\n{n}BR - 90%\nPayment\nStandard"]
    SAFMR_HEAD += [f"SAFMR\n{n}BR - 110%\nPayment\nStandard"]
AREA_A = "METRO99990M99990"
AREA_B = "METRO99991M99991"
AREA_GA = "METRO99992M99992"
FL_FIPS = sorted(s + c for s, c, _ in SYN_COUNTIES if s == "12")
DAY_COUNTY = "Wed, 26 Aug 2026 14:32:43 GMT"
DAY_SAFMR = "Mon, 31 Aug 2026 14:42:22 GMT"
Files = dict[str, bytes]
AGENTS: list[str | None] = []  # the User-Agent of each request HudRoutes answered


def county_rows() -> list[list[Any]]:
    """Return 67 synthetic Florida county rows (A and B share an area) and 2 more."""
    rows: list[list[Any]] = []
    for i, fips in enumerate(FL_FIPS):
        area = {0: AREA_A, 1: AREA_A, 2: AREA_B}.get(i, f"NCNTY{fips}N{fips}")
        name = f"Synthetic Area {area}, FL"
        rent = [900 + i, 1000 + i, 1200 + i, 1500 + i, 1700 + i]
        rows.append(["FL", "12", area, f"Synthetic County {i}", "", 1, name])
        rows[-1] += [f"{fips}99999", 1000 + i, *rent]
    rows.append(["GA", "13", AREA_GA, "Synthetic Outside", "", 1, "Syn GA"])
    rows[-1] += ["1300199999", 5, 1, 2, 3, 4, 5]
    rows.insert(5, ["AL", "01", "NCNTY01001N01001", "Synthetic Far", "", 0, "Syn AL"])
    rows[5] += ["0100199999", 5, 1, 2, 3, 4, 5]
    return rows


def safmr_row(zip_code: Any, area: str, rents: list[Any]) -> list[Any]:
    row = [zip_code, area, f"Synthetic {area}"]
    for rent in rents:
        row += [rent, None if rent is None else 1, None if rent is None else 2]
    return row


def safmr_rows() -> list[list[Any]]:
    """Return ZIP rows: three in area A, 99903 also in area B, one Georgia row."""
    return [
        safmr_row("99901", AREA_A, [1040, 1130, 1350, 1690, 1780]),
        safmr_row("99902", AREA_A, [1120, 1160, 1380, 1690, 1810]),
        safmr_row("99903", AREA_A, [1000, 1100, 1300, 1600, 1700]),
        safmr_row("99903", AREA_B, [800, 900, 1000, 1200, 1400]),
        safmr_row("30001", AREA_GA, [1, 2, 3, 4, 5]),
    ]


def workbook(sheets: dict[str, list[list[Any]]]) -> bytes:
    book = openpyxl.Workbook(write_only=True)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def county_book(rows: list[list[Any]] | None = None) -> bytes:
    fields = [["Field_Name", "Description"], ["stusps", "State Postal Code"]]
    body = [COUNTY_HEAD, *(county_rows() if rows is None else rows)]
    return workbook({"FY27_FMRs": body, "Field_Descriptions": fields})


def safmr_book(rows: list[list[Any]] | None = None) -> bytes:
    return workbook({"SAFMRs": [SAFMR_HEAD, *(safmr_rows() if rows is None else rows)]})


class HudRoutes(Routes):
    """Serves the routes with one Last-Modified per file and records each User-Agent."""

    def do_GET(self) -> None:
        AGENTS.append(self.headers.get("User-Agent"))
        body = self.server.routes.get(self.path)  # type: ignore[attr-defined]
        if body is None:
            self.send_error(404, "no synthetic file here")
            return
        self.send_response(202 if body == b"" else 200)
        self.send_header("Content-Length", str(len(body)))
        stamp = DAY_SAFMR if self.path == SAFMR else DAY_COUNTY
        self.send_header("Last-Modified", stamp)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def routes(monkeypatch: pytest.MonkeyPatch) -> Iterator[Files]:
    files = {COUNTY: county_book(), SAFMR: safmr_book()}
    AGENTS.clear()
    with local_server(files, HudRoutes) as base:
        monkeypatch.setenv("B2P_RENTS_HUD_BASE_URL", base)
        yield files


def run() -> list[dict[str, Any]]:
    """Run the copied rents-hud fetch into a folder beside the data folder; read it."""
    out = Path(os.environ["B2P_DATA_DIR"]).parent / "out"
    out.mkdir(exist_ok=True)
    fetch_function("rents-hud")(out, [11])
    return list(pq.read_table(out / "rents-hud.parquet").to_pylist())


def test_fetch_keeps_the_67_florida_county_rows_and_drops_other_states() -> None:
    counties = [r for r in run() if r["kind"] == "county"]
    assert [r["county_fips"] for r in counties] == FL_FIPS
    assert {r["zip"] for r in counties} == {None}
    assert counties[0]["hud_area_code"] == AREA_A


def test_fetch_keeps_zip_rows_of_florida_hud_areas_only() -> None:
    zips = [r for r in run() if r["kind"] == "zip"]
    pairs = [(r["hud_area_code"], r["zip"]) for r in zips]
    assert pairs == [
        (AREA_A, "99901"),
        (AREA_A, "99902"),
        (AREA_A, "99903"),
        (AREA_B, "99903"),
    ]
    assert {r["county_fips"] for r in zips} == {None}


def test_fetch_reads_the_safmr_rents_under_headers_with_line_breaks() -> None:
    row = next(r for r in run() if r["zip"] == "99901")
    rents = [row[f"fmr_{n}"] for n in range(5)]
    assert rents == [1040, 1130, 1350, 1690, 1780]


def test_fetch_writes_the_planned_columns_with_year_and_effective_date() -> None:
    first = run()[0]
    assert list(first) == [
        "kind", "county_fips", "zip", "hud_area_code", "hud_area_name",
        "fmr_0", "fmr_1", "fmr_2", "fmr_3", "fmr_4", "fiscal_year", "effective_date",
    ]  # fmt: skip
    assert (first["fiscal_year"], first["effective_date"]) == (
        2027,
        dt.date(2026, 10, 1),
    )
    assert [first[f"fmr_{n}"] for n in range(5)] == [900, 1000, 1200, 1500, 1700]


def test_manifest_fields_match_the_written_columns(layers: Path) -> None:
    columns = list(run()[0])
    assert load_layer(layers / "rents-hud" / "manifest.yaml").fields == columns


def test_a_zip_stored_as_a_number_is_written_with_five_digits(routes: Files) -> None:
    routes[SAFMR] = safmr_book([safmr_row(601, AREA_A, [1, 2, 3, 4, 5])])
    zips = [r["zip"] for r in run() if r["kind"] == "zip"]
    assert zips == ["00601"]


def test_a_blank_rent_cell_stays_null_and_is_never_zero(routes: Files) -> None:
    routes[SAFMR] = safmr_book([safmr_row("99901", AREA_A, [None, 2, 3, 4, 5])])
    row = next(r for r in run() if r["kind"] == "zip")
    assert (row["fmr_0"], row["fmr_1"]) == (None, 2)


def test_a_rent_that_is_not_a_whole_number_is_refused(routes: Files) -> None:
    routes[SAFMR] = safmr_book([safmr_row("99901", AREA_A, ["N/A", 2, 3, 4, 5])])
    with pytest.raises(ValueError, match="'N/A' is not a whole number"):
        run()


def test_a_title_row_above_the_header_is_skipped(routes: Files) -> None:
    title = [["FY 2027 Small Area Fair Market Rents"]]
    routes[SAFMR] = workbook({"SAFMRs": [*title, SAFMR_HEAD, *safmr_rows()]})
    assert len([r for r in run() if r["kind"] == "zip"]) == 4


def test_a_sheet_missing_a_required_column_is_refused_with_its_name(
    routes: Files,
) -> None:
    head = [h for h in COUNTY_HEAD if h != "fmr_3"]
    rows = [r[:12] + r[13:] for r in county_rows()]
    routes[COUNTY] = workbook({"FY27_FMRs": [head, *rows]})
    with pytest.raises(ValueError, match="fmr_3"):
        run()


def test_fewer_than_67_florida_counties_is_refused(routes: Files) -> None:
    routes[COUNTY] = county_book(county_rows()[1:])
    with pytest.raises(ValueError, match="66 Florida counties"):
        run()


def test_a_repeated_florida_county_row_is_refused(routes: Files) -> None:
    rows = county_rows()
    routes[COUNTY] = county_book([*rows, rows[0]])
    with pytest.raises(ValueError, match="more than once"):
        run()


def test_an_empty_202_answer_is_refused_as_a_bot_challenge(routes: Files) -> None:
    routes[COUNTY] = b""
    with pytest.raises(ValueError, match="empty answer"):
        run()


def test_an_html_page_instead_of_the_workbook_is_refused(routes: Files) -> None:
    routes[SAFMR] = b"<!doctype html><html><body>Service unavailable</body></html>"
    with pytest.raises(DownloadError, match="not a readable zip"):
        run()


def test_a_workbook_with_invalid_xml_is_refused_with_a_clear_message(
    routes: Files,
) -> None:
    good = zipfile.ZipFile(io.BytesIO(routes[COUNTY]))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as broken:
        for item in good.infolist():
            body = good.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                body = body.replace(b"<sheetData>", b"<sheetData><row r='1'><c", 1)
            broken.writestr(item, body)
    routes[COUNTY] = buffer.getvalue()
    with pytest.raises(ValueError, match="could not be read as an Excel workbook"):
        run()


def test_a_small_area_sheet_stated_wider_than_the_column_cap_is_refused(
    routes: Files,
) -> None:
    routes[SAFMR] = with_dimension(routes[SAFMR], "A1:XFD60")
    with pytest.raises(ValueError, match="16384 columns, more than the cap"):
        run()


def test_a_county_sheet_with_data_below_the_row_cap_is_refused(routes: Files) -> None:
    routes[COUNTY] = with_row_below(routes[COUNTY], 100_001)
    with pytest.raises(ValueError, match="more than 100000 rows"):
        run()


def test_fetch_sends_a_browser_compatible_user_agent() -> None:
    run()
    assert AGENTS == ["Mozilla/5.0 (compatible; bill2parcel-b2p)"] * 2


def test_fetch_refuses_plain_http_to_a_remote_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("B2P_RENTS_HUD_BASE_URL", "http://example.org/fmr")
    with pytest.raises(ValueError, match="only https"):
        run()


def test_fetch_deletes_the_downloaded_workbooks(layers: Path, data: Path) -> None:
    fetch_layer("rents-hud", [11], layers)
    assert (data / "rents-hud" / "rents-hud.parquet").is_file()
    assert [p.name for p in data.rglob("*.xlsx*")] == []


def test_fetch_layer_marks_rents_hud_connected_with_the_later_file_date(
    layers: Path,
) -> None:
    state = fetch_layer("rents-hud", [11], layers)
    saved = load_layer(layers / "rents-hud" / "manifest.yaml")
    assert (state.status, saved.coverage) == ("connected", "statewide")
    assert saved.snapshot is not None
    assert (saved.snapshot.date, saved.snapshot.rows) == (dt.date(2026, 8, 31), 71)


def test_a_failed_fetch_keeps_the_old_rents_and_manifest(
    routes: Files, layers: Path, data: Path
) -> None:
    fetch_layer("rents-hud", None, layers)
    parquet = data / "rents-hud" / "rents-hud.parquet"
    manifest = layers / "rents-hud" / "manifest.yaml"
    before = (parquet.read_bytes(), manifest.read_text(encoding="utf-8"))
    routes[COUNTY] = b""
    with pytest.raises(ValueError):
        fetch_layer("rents-hud", None, layers)
    assert (parquet.read_bytes(), manifest.read_text(encoding="utf-8")) == before


def test_manifest_source_url_is_the_county_workbook_the_fetch_downloads() -> None:
    module = fetch_function("rents-hud", REAL_LAYERS).__globals__
    manifest = load_layer(REAL_LAYERS / "rents-hud" / "manifest.yaml")
    assert manifest.source_url == f"{module['DEFAULT_BASE']}/{module['COUNTY_FILE']}"


def test_manifest_keeps_the_hud_landing_page_in_known_limits() -> None:
    manifest = load_layer(REAL_LAYERS / "rents-hud" / "manifest.yaml")
    page = "https://www.huduser.gov/portal/datasets/fmr.html"
    assert any(page in limit for limit in manifest.known_limits)
