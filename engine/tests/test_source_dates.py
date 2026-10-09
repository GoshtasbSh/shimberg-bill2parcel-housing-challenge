# These tests check that seven Session 03 fetches refuse a source file sent without a
# Last-Modified header, so a snapshot date is always a server date and never the day
# of the fetch. Session 03 made them; the files are synthetic and served from 127.0.0.1.
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from b2p.registry import fetch_function
from synth import REAL_LAYERS, Routes, local_server
from synth_bebr import households_xlsx, projections_xlsx
from synth_fhfc import fhfc_pdf
from synth_millage import COUNTY_FILE, TACD, county_xlsx, millage_routes, tacd_pdf
from synth_nal import Portal
from test_layer_construction_cost import standard_routes
from test_layer_income_limits import FHFC
from test_layer_permits import annual_file
from test_layer_rents import county_book, safmr_book
from test_layer_transit import RTS, gtfs_zip

NO_DATE = "without a Last-Modified date; the old data is kept"


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    yield folder
    left = [p for p in (folder / "tmp").rglob("*") if p.is_file()]
    assert left == [], f"files left in the data tmp folder: {left}"


def run(layer: str, tmp_path: Path, counties: list[int] | None = None) -> Any:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return fetch_function(layer, REAL_LAYERS)(out, counties)


@contextmanager
def serve(
    monkeypatch: pytest.MonkeyPatch,
    env: str,
    routes: dict[str, bytes],
    undated: str,
    handler: type[Routes] = Routes,
) -> Iterator[None]:
    """Serve routes with one path sent undated and point the layer's base URL at it."""
    with local_server(routes, handler, undated={undated}) as base:
        monkeypatch.setenv(env, base)
        yield


def test_rents_refuse_a_small_area_file_without_a_date_when_the_county_file_has_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = {"/FY27_FMRs.xlsx": county_book(), "/FY27_safmrs.xlsx": safmr_book()}
    with (
        serve(monkeypatch, "B2P_RENTS_HUD_BASE_URL", routes, "/FY27_safmrs.xlsx"),
        pytest.raises(ValueError, match=f"FY27_safmrs.xlsx came {NO_DATE}"),
    ):
        run("rents-hud", tmp_path)


def test_transit_reports_a_feed_without_a_date_as_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        serve(monkeypatch, "B2P_TRANSIT_GTFS_BASE_URL", {RTS: gtfs_zip()}, RTS),
        pytest.raises(ValueError, match=f"every GTFS feed failed.*{NO_DATE}"),
    ):
        run("transit-gtfs", tmp_path, [11])


def test_bebr_refuses_a_household_workbook_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    house = "/2025/12/households_2025.xlsx"
    routes = {"/2026/02/projections_2026.xlsx": projections_xlsx()}
    routes[house] = households_xlsx()
    with (
        serve(monkeypatch, "B2P_BEBR_BASE_URL", routes, house),
        pytest.raises(ValueError, match=f"households_2025.xlsx came {NO_DATE}"),
    ):
        run("bebr-projections", tmp_path)


def test_construction_cost_refuses_the_latest_year_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = "B2P_CONSTRUCTION_COST_BPS_BASE_URL"
    with (
        serve(monkeypatch, env, standard_routes(), "/County/co2025a.txt"),
        pytest.raises(ValueError, match=f"co2025a.txt came {NO_DATE}"),
    ):
        run("construction-cost-bps", tmp_path)


def test_permits_refuse_the_latest_year_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = {f"/co{y}a.txt": annual_file(y) for y in range(2015, 2026)}
    with (
        serve(monkeypatch, "B2P_PERMITS_BPS_BASE_URL", routes, "/co2025a.txt"),
        pytest.raises(ValueError, match=f"co2025a.txt came {NO_DATE}"),
    ):
        run("permits-bps", tmp_path, [11])


def millage(monkeypatch: pytest.MonkeyPatch, undated: str) -> Any:
    routes = millage_routes(county_xlsx(), {"2025 Alachua TACD.pdf": tacd_pdf()})
    env = "B2P_MILLAGE_DOR_BASE_URL"
    return serve(monkeypatch, env, routes, undated, Portal)


def test_millage_refuses_a_county_workbook_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        millage(monkeypatch, COUNTY_FILE),
        pytest.raises(ValueError, match=f"millage_taxes_levied.xlsx came {NO_DATE}"),
    ):
        run("millage-dor", tmp_path, [11])


def test_millage_refuses_a_requested_tacd_file_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        millage(monkeypatch, f"{TACD}/2025 Alachua TACD.pdf"),
        pytest.raises(ValueError, match=f"2025 Alachua TACD.pdf came {NO_DATE}"),
    ):
        run("millage-dor", tmp_path, [11])


def test_millage_snapshot_keeps_the_county_workbook_date_when_a_tacd_file_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with millage(monkeypatch, f"{TACD}/2025 Alachua TACD.pdf"):
        snapshot = run("millage-dor", tmp_path, None)
    assert snapshot.date.isoformat() == "2025-09-23"  # synth LAST_MODIFIED


def test_income_limits_refuse_a_pdf_without_a_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes, env = {FHFC.PDF_PATH: fhfc_pdf()}, "B2P_INCOME_LIMITS_FHFC_BASE_URL"
    with (
        serve(monkeypatch, env, routes, FHFC.PDF_PATH),
        pytest.raises(ValueError, match=f"income-limits-fhfc.pdf came {NO_DATE}"),
    ):
        run("income-limits-fhfc", tmp_path)


def test_income_limits_snapshot_date_is_the_served_last_modified_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A regression guard: it passed before the fix too; the effective date it must
    # not fall back to is 2026-05-01.
    routes, env = {FHFC.PDF_PATH: fhfc_pdf()}, "B2P_INCOME_LIMITS_FHFC_BASE_URL"
    with serve(monkeypatch, env, routes, "/none"):
        snapshot = run("income-limits-fhfc", tmp_path)
    assert snapshot.date.isoformat() == "2025-09-23"  # synth LAST_MODIFIED
