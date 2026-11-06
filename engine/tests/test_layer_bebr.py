# These tests check the bebr-projections layer, BEBR county population projections.
# Session 03 made them; synthetic Bulletin 203 and 202 workbooks are served from
# 127.0.0.1 and no test touches the network.
import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from b2p.download import DownloadError
from b2p.manifests import load_layer
from b2p.registry import fetch_function, fetch_layer
from synth import REAL_LAYERS, copy_real_layers, layer_path, local_server
from synth_bebr import households_xlsx, projections_xlsx
from synth_xlsx import with_dimension, with_row_below

LAYER = "bebr-projections"
PROJ = "/2026/02/projections_2026.xlsx"
HOUSE = "/2025/12/households_2025.xlsx"
OUT = f"{LAYER}.parquet"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    served = {PROJ: projections_xlsx(), HOUSE: households_xlsx()}
    with local_server(served) as base:
        monkeypatch.setenv("B2P_BEBR_BASE_URL", base)
        yield served


def run(tmp_path: Path) -> dict[str, dict[str, object]]:
    """Run the real fetch into a fresh folder; return its rows keyed by county FIPS."""
    out = tmp_path / "out"
    out.mkdir()
    fetch_function(LAYER, REAL_LAYERS)(out, [11])
    rows = pq.read_table(out / OUT).to_pylist()
    return {str(r["county_fips"]): r for r in rows}


def test_fetch_writes_one_row_per_florida_county(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    rows = run(tmp_path)
    assert len(rows) == 67
    assert all(code.startswith("12") for code in rows)


def test_alachua_ceiling_is_medium_2030_growth_over_five_years_over_household_size(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    alachua = run(tmp_path)["12001"]
    assert alachua["est_2025"] == 298_485
    assert alachua["medium_2030"] == 314_600
    assert alachua["avg_household_size_2025"] == 2.32
    expected = (314_600 - 298_485) / 5 / 2.32
    assert alachua["ceiling_units_per_year"] == pytest.approx(expected, abs=1e-9)


def test_low_medium_and_high_series_are_kept_for_every_projection_year(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    alachua = run(tmp_path)["12001"]
    assert [alachua[f"low_{y}"] for y in (2030, 2050)] == [295_400, 279_600]
    assert [alachua[f"medium_{y}"] for y in (2035, 2040, 2045)] == [
        326_500,
        334_700,
        340_500,
    ]
    assert [alachua[f"high_{y}"] for y in (2030, 2035)] == [333_900, 358_100]


def test_households_come_from_the_2025_estimate_columns(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    assert run(tmp_path)["12001"]["households_2025"] == 120_809


def test_saint_and_footnoted_county_names_match_their_dor_counties(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    rows = run(tmp_path)
    assert (rows["12109"]["co_no"], rows["12109"]["county"]) == (65, "Saint Johns")
    assert (rows["12086"]["co_no"], rows["12086"]["county"]) == (23, "Miami-Dade")
    assert rows["12086"]["households_2025"] == 400 * 23


def test_the_state_total_row_is_not_kept(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    assert all(r["est_2025"] != 23_000_000 for r in run(tmp_path).values())


def test_a_blank_projection_cell_stays_null_and_so_does_the_ceiling(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(blank=(11, "Medium", 0))
    alachua = run(tmp_path)["12001"]
    assert alachua["medium_2030"] is None
    assert alachua["ceiling_units_per_year"] is None
    assert alachua["medium_2035"] == 326_500


def test_a_county_missing_from_the_projections_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(skip=frozenset({40}))
    with pytest.raises(ValueError, match="66 of 67 counties"):
        run(tmp_path)


def test_a_county_missing_from_the_households_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = households_xlsx(skip=frozenset({11}))
    with pytest.raises(ValueError, match="ALACHUA"):
        run(tmp_path)


def test_an_unknown_county_name_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(extra=[("NOWHERE     ", 5)])
    with pytest.raises(ValueError, match="NOWHERE"):
        run(tmp_path)


def test_changed_projection_years_stop_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(years=[2031, 2035, 2040, 2045, 2050])
    with pytest.raises(ValueError, match="2030"):
        run(tmp_path)


def test_a_household_table_for_another_year_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = households_xlsx(header="Estimates, April 1, 2026")
    with pytest.raises(ValueError, match="April 1, 2025"):
        run(tmp_path)


def test_a_missing_sheet_stops_the_fetch(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = projections_xlsx(sheet="Sheet1")
    with pytest.raises(ValueError, match="no sheet"):
        run(tmp_path)


def test_a_projection_sheet_stated_wider_than_the_column_cap_is_refused(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[PROJ] = with_dimension(routes[PROJ], "A1:XFD400")
    with pytest.raises(ValueError, match="16384 columns, more than the cap"):
        run(tmp_path)


def test_a_household_sheet_with_data_below_the_row_cap_is_refused(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = with_row_below(routes[HOUSE], 2_001)
    with pytest.raises(ValueError, match="more than 2000 rows"):
        run(tmp_path)


def test_an_html_page_instead_of_a_workbook_is_refused(
    routes: dict[str, bytes], tmp_path: Path
) -> None:
    routes[HOUSE] = b"<!doctype html><html><body>Not Found</body></html>"
    with pytest.raises(DownloadError, match="not a readable zip"):
        run(tmp_path)


def test_a_workbook_over_the_size_cap_is_refused(
    routes: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function(LAYER, REAL_LAYERS)
    monkeypatch.setitem(fetch.__globals__, "MAX_XLSX_BYTES", 1_000)
    with pytest.raises(DownloadError, match="byte limit"):
        fetch(tmp_path, None)


def test_downloaded_workbooks_are_deleted_after_conversion(
    routes: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    run(tmp_path)
    assert [p.name for p in data.rglob("*.xlsx*")] == []


def test_downloaded_workbooks_are_deleted_when_the_fetch_fails(
    routes: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    routes[PROJ] = projections_xlsx(skip=frozenset({11}))
    with pytest.raises(ValueError):
        run(tmp_path)
    assert [p.name for p in data.rglob("*.xlsx*")] == []


def test_b2p_data_fetch_marks_the_layer_connected_statewide(
    routes: dict[str, bytes],
    tmp_path: Path,
    data: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    state = fetch_layer(LAYER, [11], layers)
    assert (state.status, state.manifest and state.manifest.coverage) == (
        "connected",
        "statewide",
    )
    snap = state.manifest.snapshot if state.manifest else None
    assert snap is not None and (snap.rows, snap.date) == (67, dt.date(2025, 9, 23))
    assert (layer_path(data, LAYER) / OUT).is_file()


def test_a_failed_fetch_keeps_the_old_data_and_manifest(
    routes: dict[str, bytes], tmp_path: Path, data: Path
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    fetch_layer(LAYER, None, layers)
    before = (layers / LAYER / "manifest.yaml").read_text(encoding="utf-8")
    routes[PROJ] = projections_xlsx(skip=frozenset({11}))
    with pytest.raises(ValueError):
        fetch_layer(LAYER, None, layers)
    assert (layers / LAYER / "manifest.yaml").read_text(encoding="utf-8") == before
    assert pq.read_metadata(layer_path(data, LAYER) / OUT).num_rows == 67


def test_manifest_states_the_ceiling_formula_and_its_step() -> None:
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    assert "take_up" in manifest.consumer_steps
    assert "ceiling_units_per_year" in manifest.fields
    assert any("(medium_2030 - est_2025) / 5" in k for k in manifest.known_limits)


def test_manifest_source_url_is_the_projection_workbook_the_fetch_downloads() -> None:
    module = fetch_function(LAYER, REAL_LAYERS).__globals__
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    assert manifest.source_url == f"{module['DEFAULT_BASE']}/{module['PROJECTIONS']}"


def test_manifest_keeps_the_bebr_landing_page_in_known_limits() -> None:
    manifest = load_layer(REAL_LAYERS / LAYER / "manifest.yaml")
    page = (
        "https://bebr.ufl.edu/projections-of-florida-population-by-county-"
        "2030-2050-with-estimates-for-2025/"
    )
    assert any(page in limit for limit in manifest.known_limits)
