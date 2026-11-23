"""Tests for parcel search and the parcel inspector: results, the SVG sketch and the
checked model-written summary.

Session 08 made them. Searches and inspections run against a run on the session's
synthetic parcel store; the SVG tests that need odd shapes or ids build a tiny store of
their own, and the model is a spy, the recorded fixtures or a slow loopback stub.
"""

import dataclasses
import hashlib
import http.client
import json
import re
import shutil
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pytest
import shapely
from b2p.assumptions import load_assumptions
from b2p.compiler.provider import ChatRequest
from b2p.draws import draw_frame
from b2p.hazard import inspect_lot
from b2p.histograms import FinanceTerms
from b2p.options import BUILD_OPTIONS
from b2p.runnames import DEFAULT_SCENARIOS
from b2p.store import build_store
from b2p_api import parcels, store
from b2p_api.app import (
    RECORDINGS,
    REPO,
    SUMMARY_RECORDINGS,
    Settings,
    copy_layers,
    create_app,
)
from fastapi.testclient import TestClient
from synth_store import write_illustrative_assumptions, write_polygon_part

Waiter = Callable[..., dict[str, Any]]
RUN = {"benchmarks": list(DEFAULT_SCENARIOS), "draws": 16, "seed": 3}
SCENARIO = "adu-benchmark"
OPTIONS = set(BUILD_OPTIONS)  # the registry (V13, b2p.options)
CLEAN, DIRTY = "SYN-11010", "SYN-11012"
NAVIGATOR_URL = "https://api.ai.it.ufl.edu/v1"
NO_MODEL = "summary not available: no model configured"
DROPPED = (
    "The model-written summary was removed because it stated a number that is not "
    "in the engine output."
)
HEX_JSON = re.compile(r"^[0-9a-f]{64}\.json$")


@pytest.fixture
def settings(
    settings: Settings,
    sample_store: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Settings:
    """The conftest settings on the sample store, with a test-owned assumptions file."""
    folder = tmp_path / "assumptions"
    folder.mkdir()
    assumptions = write_illustrative_assumptions(folder / "illustrative.yaml")
    monkeypatch.setenv("B2P_DATA_DIR", str(sample_store))
    return dataclasses.replace(
        settings,
        data_dir=sample_store,
        assumptions=assumptions,
        recordings_dir=RECORDINGS,
    )


@pytest.fixture(autouse=True)
def _helpers(
    layers_copy: Path,
    project_maker: Callable[[TestClient], str],
    job_waiter: Waiter,
) -> None:
    """Fill the temp layers folder and bind the conftest helpers for this module."""
    global make_run_project, wait_job
    make_run_project, wait_job = project_maker, job_waiter


make_run_project: Callable[[TestClient], str]
wait_job: Waiter


def make_run(client: TestClient) -> tuple[str, str]:
    pid = make_run_project(client)
    response = client.post(f"/api/projects/{pid}/runs", json=RUN)
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["id"])
    assert job["state"] == "done", job
    return pid, str(job["result"]["run_id"])


@pytest.fixture
def run(client: TestClient) -> tuple[str, str]:
    """A project with a done run of its rules and every benchmark on county 11."""
    return make_run(client)


def search(client: TestClient, run: tuple[str, str], q: str, **params: Any) -> Any:
    pid, run_id = run
    return client.get(
        f"/api/projects/{pid}/runs/{run_id}/parcels", params={"q": q, **params}
    )


def inspect(
    client: TestClient,
    run: tuple[str, str],
    parcel_id: str = CLEAN,
    co_no: int | str = 11,
    scenario: str = SCENARIO,
    **params: Any,
) -> Any:
    pid, run_id = run
    quoted = urllib.parse.quote(parcel_id, safe="")
    return client.get(
        f"/api/projects/{pid}/runs/{run_id}/parcels/{co_no}/{quoted}",
        params={"scenario": scenario, **params},
    )


def ok(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def refused(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert body["code"] == code, body
    return body


def options_rows(s: Settings, pid: str, run_id: str, scenario: str) -> list[dict]:
    folder = store.project_dir(s, pid) / "runs" / run_id / "deterministic"
    (path,) = folder.glob(f"*/{scenario}/options.parquet")
    con = duckdb.connect()
    try:
        cur = con.execute("SELECT * FROM read_parquet(?)", [str(path)])
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]
    finally:
        con.close()


class Spy:
    """A summary ask that answers a fixed text and keeps every request."""

    def __init__(self, text: str | Callable[[ChatRequest], str]) -> None:
        self.text = text
        self.requests: list[ChatRequest] = []

    def __call__(self, request: ChatRequest) -> dict[str, object]:
        self.requests.append(request)
        text = self.text(request) if callable(self.text) else self.text
        return {"summary": text}


@pytest.fixture
def spy_model(monkeypatch: pytest.MonkeyPatch) -> Callable[[Any], Spy]:
    def use(text: Any) -> Spy:
        spy = Spy(text)
        monkeypatch.setattr(parcels, "summary_ask", lambda s: spy)
        return spy

    return use


def change_settings(client: TestClient, **changes: Any) -> Settings:
    """Replace the settings the app serves with (only for parcel reads in a test)."""
    app = client.app
    new = dataclasses.replace(app.state.settings, **changes)  # type: ignore[attr-defined]
    app.state.settings = new  # type: ignore[attr-defined]
    return new


# Search


def test_searching_by_address_finds_a_sample_parcel(
    client: TestClient, run: tuple[str, str]
) -> None:
    hits = ok(search(client, run, "  7 synthetic st "))
    assert hits, "the address search found nothing"
    assert any(h["address"] == "7 SYNTHETIC ST" for h in hits)
    for h in hits:
        assert "7 SYNTHETIC ST" in h["address"]
        assert (h["co_no"], h["county_fips"]) == (11, "12001")
        assert set(h) == {"parcel_id", "co_no", "county_fips", "address", "city", "zip"}


def test_searching_by_parcel_id_finds_the_exact_parcel_first(
    client: TestClient, run: tuple[str, str]
) -> None:
    hits = ok(search(client, run, CLEAN))
    assert hits[0]["parcel_id"] == CLEAN
    prefix = ok(search(client, run, "SYN-1101"))
    assert [h["parcel_id"] for h in prefix] == [f"SYN-1101{i}" for i in range(10)]


def test_search_results_are_limited_to_the_run_counties_and_the_limit(
    client: TestClient, run: tuple[str, str]
) -> None:
    hits = ok(search(client, run, "SYNTHETIC", limit=5))
    assert len(hits) == 5
    assert {h["co_no"] for h in hits} == {11}
    # "00042" is a parcel id in both counties; the run has county 11 only.
    assert [(h["co_no"], h["parcel_id"]) for h in ok(search(client, run, "00042"))][
        0
    ] == (11, "00042")
    assert all(h["co_no"] == 11 for h in ok(search(client, run, "00042")))
    assert len(ok(search(client, run, "SYNTHETIC"))) == 20
    refused(search(client, run, "SYNTHETIC", limit=51), 422, "bad_request")
    refused(search(client, run, "SYNTHETIC", limit=0), 422, "bad_request")


def test_a_search_with_percent_or_underscore_matches_them_literally(
    client: TestClient, run: tuple[str, str]
) -> None:
    for q in ("%%", "__", "_ SYNTHETIC", "SYN_1101", "SYN%", "\\\\"):
        assert ok(search(client, run, q)) == [], q


def test_a_search_with_sql_quote_characters_is_harmless(
    client: TestClient, run: tuple[str, str]
) -> None:
    for q in ("' OR 1=1 --", "'; DROP VIEW parcels; --", '") OR ("1"="1', "7' ST"):
        assert ok(search(client, run, q)) == [], q
    assert ok(search(client, run, CLEAN))[0]["parcel_id"] == CLEAN


def test_a_one_character_or_1000_character_query_is_refused_with_bad_request(
    client: TestClient, run: tuple[str, str]
) -> None:
    for q in ("7", "x" * 1000, "      ", " a ", "x" * 101):
        refused(search(client, run, q), 400, "bad_request")
    assert ok(search(client, run, "x" * 100)) == []


# Inspector


def test_the_inspector_returns_one_result_per_option_with_causing_rules(
    client: TestClient, run: tuple[str, str], settings: Settings
) -> None:
    body = ok(inspect(client, run, summary="false"))
    assert (body["parcel_id"], body["co_no"], body["county_fips"]) == (
        CLEAN,
        11,
        "12001",
    )
    assert body["scenario"] == SCENARIO and body["label"] == settings.label
    shown = [r["option"] for r in body["results"]]
    shown += [n["option"] for n in body["not_computed"]]
    assert sorted(shown) == sorted(OPTIONS)
    rows = {
        r["option"]: r
        for r in options_rows(settings, *run, SCENARIO)
        if r["parcel_id"] == CLEAN
    }
    for result in body["results"]:
        row = rows[result["option"]]
        expected = [x for x in str(row["causing_rules"] or "").split(", ") if x]
        assert result["causing_rules"] == expected
        assert result["allowed_under_bill"] == row["allowed_under_bill"]
        assert result["breakeven_cost_multiplier"] == pytest.approx(
            row["breakeven_cost_multiplier"]
        )


def run_terms(s: Settings, pid: str, run_id: str) -> FinanceTerms:
    """The loan terms of the run's deterministic run.json (V14b financing block)."""
    folder = store.project_dir(s, pid) / "runs" / run_id / "deterministic"
    (path,) = folder.glob("*/run.json")
    return FinanceTerms.from_report(json.loads(path.read_bytes())["financing"])


def test_the_inspector_p_profit_is_between_0_and_1_and_comes_from_the_run_draws(
    client: TestClient, run: tuple[str, str], settings: Settings
) -> None:
    """V17 WP3 (ARCH-11): each option's share of the run's own draws with margin
    g >= 0, read by the hazard inspector (b2p.hazard.inspect_lot) from the row's
    own financed numbers; the break-even p_profit of b2p.simulate is retired."""
    body = ok(inspect(client, run, summary="false"))
    assert body["results"], "the sample parcel has computed options"
    frame = draw_frame(
        load_assumptions(settings.assumptions), RUN["draws"], RUN["seed"]
    )
    terms = run_terms(settings, *run)
    rows = {
        r["option"]: r
        for r in options_rows(settings, *run, SCENARIO)
        if r["parcel_id"] == CLEAN
    }
    for result in body["results"]:
        assert 0 <= result["p_profit"] <= 1
        r = rows[result["option"]]
        millage = r.get("effective_millage", r["total_millage"])
        assert r["total_millage"] > 0
        flood = r.get("insurance_value_flood") or 0.0
        wind = r.get("insurance_value_wind") or 0.0
        fin = [
            [
                r["value"] + (flood + terms.w0 * wind),
                r["cost_hard_soft"],
                max(r["cost_total"] - r["cost_hard_soft"], 0.0),
                r["threshold"],
                flood,
                wind,
            ]
        ]
        sale = [r.get("valuation") == "for_sale"]
        want = inspect_lot(frame, terms, [result["option"]], fin, [millage], sale)
        assert result["p_profit"] == want[0]


def test_a_run_written_before_financed_margins_lists_its_options_as_not_computed(
    client: TestClient, run: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run.json with no financing block (before V14b) has no margin to read: every
    computed option is listed with the reason, never a share from another rule."""
    monkeypatch.setattr(parcels, "_run_report", lambda _path: {})
    body = ok(inspect(client, run, summary="false"))
    assert body["results"] == []
    reasons = {m["reason"] for m in body["not_computed"]}
    assert parcels.NO_MARGIN in reasons


def test_the_api_reads_no_retired_take_up_veto_or_break_even_draws() -> None:
    """ARCH-11, D-4.10 (V17 WP3 checker item): no module of the API calls the
    break-even p_profit or reads a take-up or veto draw; the inspector goes through
    the hazard path only."""
    src = Path(__file__).resolve().parents[1] / "b2p_api"
    bad = re.compile(r"take_up|\bveto\b|p_profit\(|b2p\.simulate|feasible_rule")
    hits = [
        f"{f.name}:{i}"
        for f in sorted(src.rglob("*.py"))
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        if bad.search(line)
    ]
    assert hits == []
    assert "inspect_lot" in (src / "parcels.py").read_text(encoding="utf-8")


def parse_svg(svg: str) -> ET.Element:
    """Parse the API's own SVG; it never holds a DOCTYPE or an entity declaration."""
    assert "<!DOCTYPE" not in svg and "<!ENTITY" not in svg
    return ET.fromstring(svg)  # noqa: S314 (our own output, checked above)


def svg_of(client: TestClient, run: tuple[str, str], parcel_id: str = CLEAN) -> str:
    return str(ok(inspect(client, run, parcel_id, summary="false"))["svg"])


def test_the_inspector_svg_has_the_parcel_and_its_neighbors_and_no_script(
    client: TestClient, run: tuple[str, str]
) -> None:
    svg = svg_of(client, run)
    root = parse_svg(svg)
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    assert root.find("{http://www.w3.org/2000/svg}title").text == CLEAN  # type: ignore[union-attr]
    paths = root.findall("{http://www.w3.org/2000/svg}path")
    kinds = [p.get("class") for p in paths]
    # Every synthetic county 11 polygon is the same box, so the other 39 are neighbors.
    assert kinds.count("parcel") == 1 and kinds.count("neighbor") == 39
    lowered = svg.lower()
    for bad in ("<script", "href", "url(", "javascript:", "<foreignobject", "<style"):
        assert bad not in lowered
    assert not re.search(r"\son[a-z]+\s*=", lowered)
    assert len(svg.encode("utf-8")) <= 200_000


def tiny_store(
    tmp_path: Path, rows: list[tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """Write a store holding only county 11 polygons (id, shapely geometry) rows."""
    data = tmp_path / "tiny"
    write_polygon_part(data, 11, [(pid, -82.3, 29.6) for pid, _ in rows])
    part = data / "parcels-fgio" / "co_no=11" / "part.parquet"
    import pyarrow.parquet as pq

    table = pq.read_table(part)
    wkb = pa.array([shapely.to_wkb(g) for _, g in rows], pa.binary())
    table = table.set_column(table.schema.get_field_index("geometry"), "geometry", wkb)
    pq.write_table(table, part)
    build_store(data)
    return Settings(
        workspace=tmp_path / "ws",
        sample=True,
        data_dir=data,
        layers_dir=tmp_path / "layers",
        assumptions=tmp_path / "a.yaml",
        origins=("http://localhost:5173",),
        env_file=tmp_path / "no.env",
        counties=(11,),
        label="synthetic sample (illustrative)",
        statute_cache=data / "statutes",
        recordings_dir=RECORDINGS,
        summary_recordings_dir=tmp_path / "summaries",
    )


def sketch(s: Settings, parcel_id: str) -> str:
    cur = store.store_cursor(s)
    try:
        return parcels.parcel_svg(s, cur, 11, parcel_id)
    finally:
        cur.close()


def test_the_svg_escapes_a_parcel_id_with_angle_brackets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    odd = '<b onload="x">&\'</b>'
    s = tiny_store(
        tmp_path,
        [(odd, shapely.box(0, 0, 20, 30)), ("N1", shapely.box(25, 0, 45, 30))],
        monkeypatch,
    )
    svg = sketch(s, odd)
    assert "<b" not in svg and "&lt;b onload=" in svg
    root = parse_svg(svg)
    title = root.find("{http://www.w3.org/2000/svg}title")
    assert title is not None and title.text == odd and not title.attrib
    assert {el.tag.split("}")[1] for el in root.iter()} == {"svg", "title", "path"}


NUMBER_ONLY = re.compile(r"^-?\d+(\.\d+)?$")
PATH_D = re.compile(r"^(?:[MLZ]|-?\d+(?:\.\d+)?)(?: (?:[MLZ]|-?\d+(?:\.\d+)?))*$")
ALLOWED_ATTRS = {
    "svg": {"viewBox", "width", "height", "preserveAspectRatio", "role"},
    "title": set(),
    "path": {
        "class",
        "d",
        "fill",
        "stroke",
        "stroke-width",
        "fill-rule",
        "fill-opacity",
    },
}


def test_the_sketch_is_in_web_mercator_with_its_lon_lat_box_for_a_basemap(
    client: TestClient, run: tuple[str, str]
) -> None:
    # Lead walk 2026-11-23: the parcel map had no basemap. The sketch is drawn in Web
    # Mercator (EPSG:3857, as map tiles are) and map_box gives the lon/lat of its
    # viewBox, so the page lays tiles under it at the exact place.
    import pyproj

    body = ok(inspect(client, run, CLEAN, summary="false"))
    west, south, east, north = body["map_box"]
    assert -180 < west < east < 180 and -85 < south < north < 85
    to_m = pyproj.Transformer.from_crs(4326, 3857, always_xy=True)
    (x0, x1), (y0, y1) = to_m.transform([west, east], [south, north])
    vb = [float(v) for v in parse_svg(body["svg"]).attrib["viewBox"].split()]
    assert vb[:2] == [0.0, 0.0]
    assert abs(vb[2] - (x1 - x0)) <= 0.02 and abs(vb[3] - (y1 - y0)) <= 0.02


def test_the_svg_contains_only_numbers_in_its_coordinates(
    client: TestClient, run: tuple[str, str]
) -> None:
    root = parse_svg(svg_of(client, run))
    for el in root.iter():
        tag = el.tag.split("}")[1]
        assert set(el.attrib) <= ALLOWED_ATTRS[tag], el.attrib
        if tag == "path":
            assert PATH_D.match(el.attrib["d"]), el.attrib["d"][:80]
        if tag == "svg":
            assert all(NUMBER_ONLY.match(v) for v in el.attrib["viewBox"].split())


def test_a_51_part_parcel_is_simplified_to_at_most_500_vertices_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = [
        shapely.Point(i * 40.0, 0).buffer(15, quad_segs=64) for i in range(51)
    ]  # 51 parts of 257 vertices each
    big = shapely.MultiPolygon(parts)
    neighbors = [
        (f"N{i}", shapely.Point(i * 40.0, 50).buffer(10, 256)) for i in range(70)
    ]
    s = tiny_store(tmp_path, [("BIG", big), *neighbors], monkeypatch)
    svg = sketch(s, "BIG")
    paths = parse_svg(svg).findall("{http://www.w3.org/2000/svg}path")
    for p in paths:
        numbers = [t for t in p.attrib["d"].split() if t not in ("M", "L", "Z")]
        assert len(numbers) // 2 <= 500
    assert [p.get("class") for p in paths].count("neighbor") <= 60
    assert len(svg.encode("utf-8")) <= 200_000


def test_a_parcel_with_no_neighbors_gives_an_svg_of_that_parcel_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = tiny_store(
        tmp_path,
        [("ALONE", shapely.box(0, 0, 20, 30)), ("FAR", shapely.box(500, 0, 520, 30))],
        monkeypatch,
    )
    paths = parse_svg(sketch(s, "ALONE")).findall("{http://www.w3.org/2000/svg}path")
    assert [p.get("class") for p in paths] == ["parcel"]


# Summary


def test_the_summary_is_labeled_model_written(
    client: TestClient, run: tuple[str, str], spy_model: Callable[[Any], Spy]
) -> None:
    spy_model(f"Parcel {CLEAN} lies in county 11.")
    summary = ok(inspect(client, run))["summary"]
    assert summary["status"] == "ok"
    assert summary["model_written"] is True
    assert summary["text"] == f"Parcel {CLEAN} lies in county 11."


def test_summary_false_turns_the_summary_off(
    client: TestClient, run: tuple[str, str], spy_model: Callable[[Any], Spy]
) -> None:
    spy = spy_model("Parcel text.")
    summary = ok(inspect(client, run, summary="false"))["summary"]
    assert summary["status"] == "off" and summary["text"] is None
    assert spy.requests == []


def test_the_project_setting_turns_the_summary_off_by_default_for_that_project(
    client: TestClient, run: tuple[str, str], spy_model: Callable[[Any], Spy]
) -> None:
    spy = spy_model("Parcel text.")
    pid = run[0]
    response = client.patch(
        f"/api/projects/{pid}/settings", json={"summary_enabled": False}
    )
    assert response.status_code == 200, response.text
    summary = ok(inspect(client, run))["summary"]
    assert summary["status"] == "off" and summary["text"] is None
    assert spy.requests == []


def test_without_a_model_the_summary_says_not_available_no_model_configured(
    client: TestClient, run: tuple[str, str], tmp_path: Path
) -> None:
    empty = tmp_path / "no-recordings"
    empty.mkdir()
    change_settings(client, summary_recordings_dir=empty)
    summary = ok(inspect(client, run))["summary"]
    assert summary == {
        "text": None,
        "model_written": True,
        "status": "not_available",
        "reason": NO_MODEL,
        "written_by": None,  # V28b: set only by a chosen provider
    }


def allowed_numbers(body: dict[str, Any]) -> set[str]:
    fields = {k: body[k] for k in ("parcel_id", "co_no", "county_fips", "scenario")}
    fields |= {"results": body["results"], "not_computed": body["not_computed"]}
    return parcels.numbers_in(json.dumps(fields))


def test_a_summary_with_a_number_not_in_the_payload_is_dropped_with_a_reason(
    client: TestClient,
    run: tuple[str, str],
    spy_model: Callable[[Any], Spy],
    settings: Settings,
) -> None:
    body = ok(inspect(client, run, summary="false"))
    planted = "Section 163.9901 of the bill allows 600 square feet"
    assert not {"163.9901", "600"} & allowed_numbers(body)
    folder = store.project_dir(settings, run[0]) / "summaries"
    for text in (
        f"Parcel {CLEAN} in county 11 could add 37 homes.",
        f"Parcel {CLEAN}: {planted}.",
        f"Parcel {CLEAN} in county １２.",
        f"Parcel {CLEAN} could add twelve homes.",
    ):
        shutil.rmtree(folder, ignore_errors=True)  # no cached answer is reused
        spy_model(text)
        summary = ok(inspect(client, run))["summary"]
        assert summary == {
            "text": None,
            "model_written": True,
            "status": "dropped",
            "reason": DROPPED,
            "written_by": None,  # V28b: set only by a chosen provider
        }, text


def test_a_summary_with_a_fraction_multiplier_or_compound_number_word_is_dropped(
    client: TestClient,
    run: tuple[str, str],
    spy_model: Callable[[Any], Spy],
    settings: Settings,
) -> None:
    body = ok(inspect(client, run, summary="false"))
    assert not {"75", "37", "-2"} & allowed_numbers(body)
    folder = store.project_dir(settings, run[0]) / "summaries"
    for text in (
        "About a third of draws are profitable.",
        "Rent must double to break even.",
        "Costs are twice the rent.",
        "This is the twentieth parcel.",
        "Seventy-five percent of draws are profitable.",
        "It could add thirty-seven homes.",
        "The margin is -2 in this scenario.",
    ):
        shutil.rmtree(folder, ignore_errors=True)  # no cached answer is reused
        spy_model(text)
        summary = ok(inspect(client, run))["summary"]
        assert (summary["status"], summary["text"]) == ("dropped", None), text


def test_numbers_in_joins_number_word_compounds_and_keeps_the_sign() -> None:
    assert parcels.numbers_in("seventy-five homes") == {"75"}
    assert parcels.numbers_in("thirty seven homes") == {"37"}
    assert parcels.numbers_in("one hundred and five lots") == {"105"}
    assert parcels.numbers_in("two thousand three hundred") == {"2300"}
    assert parcels.numbers_in("one, two and three") == {"1", "2", "3"}
    assert parcels.numbers_in("-0.25 and \u22120.5") == {"-0.25", "-0.5"}
    assert parcels.numbers_in("parcel SYN-11010, 2-3 lots") == {"11010", "2", "3"}


def test_numbers_in_reads_fractions_ordinals_and_multipliers_as_numbers() -> None:
    payload = parcels.numbers_in(json.dumps({"p_profit": 0.3125, "count": 2}))
    for text in (
        "a third",
        "two thirds",
        "rent must double",
        "twice",
        "triple",
        "the twentieth",
        "the first option",
        "seventy-five percent",
        "75%",
        "1,5",
    ):
        found = parcels.numbers_in(text)
        assert found, text
        assert found - payload, text
    assert parcels.numbers_in("half the draws") == {"0.5"}
    assert parcels.numbers_in("three quarters") == {"0.75"}


def test_a_summary_number_that_appears_only_in_the_svg_is_dropped(
    client: TestClient, run: tuple[str, str], spy_model: Callable[[Any], Spy]
) -> None:
    body = ok(inspect(client, run, summary="false"))
    in_svg = parcels.numbers_in(body["svg"]) - allowed_numbers(body)
    assert in_svg, "the SVG holds numbers the engine payload does not"
    number = sorted(in_svg)[0]
    spy_model(f"Parcel {CLEAN} measures {number} metres.")
    summary = ok(inspect(client, run))["summary"]
    assert (summary["status"], summary["text"], summary["reason"]) == (
        "dropped",
        None,
        DROPPED,
    )


def test_the_summary_prompt_holds_no_svg_label_or_address(
    client: TestClient,
    run: tuple[str, str],
    spy_model: Callable[[Any], Spy],
    settings: Settings,
) -> None:
    spy = spy_model("A parcel.")
    body = ok(inspect(client, run))
    (request,) = spy.requests
    sent = json.loads(request.user)
    assert set(sent) == {
        "parcel_id",
        "co_no",
        "county_fips",
        "scenario",
        "results",
        "not_computed",
    }
    whole = request.system + request.user
    assert body["address"] and body["address"] not in whole
    for absent in ("<svg", "<path", settings.label, "SYNTHETIC ST", "viewBox"):
        assert absent not in whole
    assert request.clause_id == "summary"
    assert re.fullmatch(r"[0-9a-f]{64}", request.key)
    assert request.clause_sha256 == request.key


class Loopback(urllib.request.HTTPSHandler):
    """Send the NaviGator https call to a plain http stub on 127.0.0.1 (tests only)."""

    def __init__(self, port: int) -> None:
        super().__init__()
        self.port = port

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        def connect(host: str, **options: Any) -> http.client.HTTPConnection:
            return http.client.HTTPConnection(
                "127.0.0.1", self.port, timeout=options.get("timeout")
            )

        return self.do_open(connect, req)  # type: ignore[arg-type]


@pytest.fixture
def slow_stub() -> Iterator[int]:
    """A chat stub that waits 2 s before it answers."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(2)
            content = json.dumps({"summary": "late"})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload.encode())
            except OSError:
                pass

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def test_a_slow_model_gives_not_available_and_the_inspector_still_answers(
    client: TestClient,
    run: tuple[str, str],
    slow_stub: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ok(inspect(client, run, summary="false"))  # warm the sketch and draw caches
    monkeypatch.setenv("B2P_LLM_BASE_URL", NAVIGATOR_URL)
    monkeypatch.setenv("B2P_LLM_API_KEY", "sk-test-slow-0000")
    monkeypatch.setenv("B2P_LLM_MODEL", "stub-model")
    monkeypatch.setattr(parcels, "SUMMARY_HANDLERS", (Loopback(slow_stub),))
    change_settings(client, summary_timeout_s=0.2)
    start = time.monotonic()
    summary = ok(inspect(client, run))["summary"]
    assert time.monotonic() - start < 1.0
    assert summary["status"] == "not_available"
    assert summary["text"] is None
    assert summary["reason"].startswith("summary not available: ")
    assert "timed out" in summary["reason"]


def recording_name(co_no: int, parcel_id: str, scenario: str) -> str:
    key = f"{co_no}/{parcel_id}/{scenario}".encode()
    return hashlib.sha256(key).hexdigest() + ".json"


def test_summary_recordings_are_replayed_by_parcel_and_scenario_without_the_engine_fake_provider(  # noqa: E501
    client: TestClient, run: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import b2p.compiler.provider as provider

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the engine fake provider was used")

    monkeypatch.setattr(provider, "fake_provider", refuse)
    change_settings(client, summary_recordings_dir=SUMMARY_RECORDINGS)
    recorded = json.loads(
        (SUMMARY_RECORDINGS / recording_name(11, CLEAN, SCENARIO)).read_text()
    )
    assert recorded["produced_by"] == "hand-written fixture"
    clean = ok(inspect(client, run))["summary"]
    assert (clean["status"], clean["text"]) == ("ok", recorded["answer"]["summary"])
    dirty = ok(inspect(client, run, DIRTY))["summary"]
    assert (dirty["status"], dirty["reason"]) == ("dropped", DROPPED)
    other = ok(inspect(client, run, CLEAN, scenario="fees-benchmark"))["summary"]
    assert (other["status"], other["reason"]) == ("not_available", NO_MODEL)


def test_a_summary_recording_that_is_a_symlink_is_refused_and_gives_not_available(
    client: TestClient, run: tuple[str, str], tmp_path: Path
) -> None:
    folder = tmp_path / "linked"
    folder.mkdir()
    name = recording_name(11, CLEAN, SCENARIO)
    shutil.copyfile(SUMMARY_RECORDINGS / name, tmp_path / "real.json")
    (folder / name).symlink_to(tmp_path / "real.json")
    change_settings(client, summary_recordings_dir=folder)
    summary = ok(inspect(client, run))["summary"]
    assert summary["status"] == "not_available"
    assert summary["reason"].startswith("summary not available: ")
    # V28b (lead low 2026-11-22): a fixed sentence and the type name only; the
    # detail ("symlink") stays in the server log.
    assert summary["reason"] == parcels.NOT_AVAILABLE + parcels.CALL_FAILED.format(
        "ProviderError"
    )


def files_under(folder: Path) -> set[Path]:
    return {p for p in folder.rglob("*") if p.is_file()}


def test_summary_cache_files_are_named_by_a_sha256_only(
    client: TestClient,
    run: tuple[str, str],
    spy_model: Callable[[Any], Spy],
    settings: Settings,
) -> None:
    spy_model(f"Parcel {CLEAN} lies in county 11.")
    pid, run_id = run
    summaries = store.project_dir(settings, pid) / "summaries"
    before = files_under(settings.workspace)
    assert ok(inspect(client, run))["summary"]["status"] == "ok"
    ok(inspect(client, run))  # the second read comes from the cache
    hostile = parcels.ParcelPayload(
        parcel_id="../../x/../y/<z>",
        co_no=11,
        county_fips="12001",
        address=None,
        scenario=SCENARIO,
        results=[],
        not_computed=[],
        svg="<svg/>",
        summary=None,
        label=settings.label,
    )
    spy = Spy("A parcel.")
    result = parcels.cached_summary(settings, pid, run_id, hostile, spy)
    assert result.status == "ok"
    new = files_under(settings.workspace) - before
    assert new and all(p.parent == summaries for p in new), new
    assert all(HEX_JSON.match(p.name) for p in summaries.iterdir())
    assert len(list(summaries.iterdir())) == 2
    assert not (settings.workspace / "y").exists()


# Not computed, scenarios and unknown parcels


def test_an_option_that_was_not_computed_is_listed_in_not_computed_with_its_reason(
    client: TestClient, run: tuple[str, str], settings: Settings
) -> None:
    rows = [
        r
        for r in options_rows(settings, *run, SCENARIO)
        if not r["computed"] and r["co_no"] == 11
    ]
    assert rows, "the sample has an option that is not computed"
    row = rows[0]
    body = ok(inspect(client, run, row["parcel_id"], summary="false"))
    assert row["option"] not in [r["option"] for r in body["results"]]
    reason = row["reason"] or "not computed"
    assert {"option": row["option"], "reason": reason} in body["not_computed"]


def test_a_computed_row_with_no_margin_is_listed_with_the_margin_reason() -> None:
    """V17 WP3 check: a computed row the inspector cannot read (NaN share, e.g. a
    duplex with acquisition 0: g = RLV / acquisition - 1 has no value, AMENDMENT-A1
    A1-5a row 2) gets its own reason, never "engine values out of range"."""
    row = {
        "parcel_id": "P1",
        "option": "duplex",
        "computed": True,
        "reason": "",
        "allowed_today": True,
        "allowed_under_bill": True,
        "feasible_today": False,
        "feasible_under_bill": True,
        "breakeven_cost_multiplier": 1.1,
        "breakeven_rent_multiplier": 1.2,
        "causing_rules": "r1",
    }
    results, missing = parcels.split_rows([row], [float("nan")])
    assert results == []
    assert [m.model_dump() for m in missing] == [
        {"option": "duplex", "reason": parcels.NO_ROW_MARGIN}
    ]


def test_a_computed_row_with_out_of_range_values_is_listed_as_engine_values_out_of_range() -> (  # noqa: E501
    None
):
    row = {
        "parcel_id": "P1",
        "option": "adu",
        "computed": True,
        "reason": "",
        "allowed_today": True,
        "allowed_under_bill": True,
        "feasible_today": False,
        "feasible_under_bill": True,
        "breakeven_cost_multiplier": -1.0,
        "breakeven_rent_multiplier": 1.2,
        "causing_rules": "r1",
    }
    results, missing = parcels.split_rows([row], [0.5])
    assert results == []
    assert [m.model_dump() for m in missing] == [
        {"option": "adu", "reason": "engine values out of range"}
    ]


def test_the_inspector_scenario_must_be_one_of_the_run_scenarios(
    client: TestClient, run: tuple[str, str]
) -> None:
    for scenario in ("no-such-scenario", "../adu-benchmark", ""):
        refused(inspect(client, run, scenario=scenario), 400, "no_scenario")


def test_an_unknown_parcel_gives_404_with_code_no_parcel(
    client: TestClient, run: tuple[str, str]
) -> None:
    refused(inspect(client, run, "NOPE-1"), 404, "no_parcel")
    refused(inspect(client, run, CLEAN, co_no=99), 404, "no_parcel")
    refused(inspect(client, run, "00042", co_no=12), 404, "no_parcel")
    refused(inspect(client, run, "../../" + CLEAN), 404, "no_parcel")
    refused(inspect(client, run, CLEAN, co_no="x"), 422, "bad_request")


def test_numbers_in_reads_fullwidth_digits_number_words_and_separators() -> None:
    assert parcels.numbers_in("１２ and ٣") == {"12", "3"}
    assert parcels.numbers_in("twelve homes, one lot") == {"12", "1"}
    assert parcels.numbers_in("1,200.50 and 0.50 and 1e-05") == {
        "1200.5",
        "0.5",
        "0.00001",
    }
    assert parcels.numbers_in("no digits here") == set()


# Refresh


NAL_FETCH = """\
# A fake nal-dor fetch for the API tests: county 11 attributes with changed addresses.
import datetime as dt

from b2p.download import snapshot_of
from synth_store import nal_columns, parcels, NO_NAL, write_part


def fetch(out_dir, counties=None):
    for county in counties or [11]:
        ids = [p for co, _, p in parcels() if co == county and (co, p) not in NO_NAL]
        cols = nal_columns(county, ids)
        cols["phy_addr1"] = [f"{i} CHANGED AVE" for i in range(len(ids))]
        write_part(out_dir.parent, out_dir.name, county, cols)
    return snapshot_of(out_dir, dt.date(2026, 10, 2))
"""


def test_search_results_change_after_a_refresh_in_the_same_process(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from synth_store import build_sample

    # A full copy of the repo layers (the store build reads the zoning rules in their
    # fetch.py files), with nal-dor's fetch replaced by a fake (ruling R17).
    layers = tmp_path / "own-layers"
    copy_layers(REPO / "layers", layers)
    (layers / "nal-dor" / "fetch.py").write_text(NAL_FETCH, encoding="utf-8")
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    data = tmp_path / "own-data"
    build_sample(data)
    own = dataclasses.replace(settings, data_dir=data, layers_dir=layers)
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    with TestClient(
        create_app(own), base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        run = make_run(client)
        before = ok(search(client, run, "7 SYNTHETIC ST"))
        assert before
        refresh = client.post("/api/layers/nal-dor/refresh", json={"counties": [11]})
        assert refresh.status_code == 202, refresh.text
        job = wait_job(client, refresh.json()["id"])
        assert job["state"] == "done", job
        assert ok(search(client, run, "7 SYNTHETIC ST")) == []
        after = ok(search(client, run, "7 CHANGED AVE"))
        assert after and all("CHANGED AVE" in h["address"] for h in after)


def test_ask_with_deadline_gives_up_after_the_total_timeout() -> None:
    release = threading.Event()

    def stuck(request: ChatRequest) -> dict[str, object]:
        release.wait(5)
        return {"summary": "late"}

    request = ChatRequest(
        key="0" * 64,
        prompt_version="t",
        system="s",
        user="{}",
        clause_id="summary",
        clause_sha256="0" * 64,
    )
    start = time.monotonic()
    with pytest.raises(parcels.ProviderError, match="summary timed out"):
        parcels.ask_with_deadline(stuck, request, 0.1)
    assert time.monotonic() - start < 0.5
    release.set()
    assert parcels.ask_with_deadline(lambda r: {"summary": "x"}, request, 1.0) == {
        "summary": "x"
    }


# Session V28b (WP3, lead decision Q2 2026-11-22): the parcel summary with the user's
# chosen provider. The base url and model ride in the query (both public); the key
# only in the X-B2P-LLM-Key header of that GET. The cache key names the host and
# model, never the key; no response, log record, cache file or file name holds it.


@pytest.fixture
def chat_stub() -> Iterator[tuple[int, list[dict[str, Any]]]]:
    """An OpenAI-compatible chat stub answering a fixed summary; it keeps headers."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(dict(self.headers))
            content = json.dumps({"summary": "A synthetic summary with no figures."})
            payload = json.dumps({"choices": [{"message": {"content": content}}]})
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, seen
    server.shutdown()
    server.server_close()


def test_a_chosen_provider_writes_the_summary_with_the_key_only_in_its_header(
    client: TestClient,
    run: tuple[str, str],
    settings: Settings,
    chat_stub: tuple[int, list[dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging
    import uuid

    canary = f"sk-v28b-canary-{uuid.uuid4().hex}"
    port, seen = chat_stub
    monkeypatch.setattr(parcels, "SUMMARY_HANDLERS", (Loopback(port),))
    caplog.set_level(logging.DEBUG)
    params = {"base_url": "https://api.openai.com/v1", "model": "m-one"}
    res = client.get(
        inspect(client, run, summary="false").url.path,
        params={"scenario": SCENARIO, **params},
        headers={"X-B2P-LLM-Key": canary},
    )
    body = ok(res)
    assert body["summary"]["status"] == "ok", body["summary"]
    assert body["summary"]["written_by"] == "api.openai.com · m-one"
    assert seen and seen[-1].get("Authorization") == f"Bearer {canary}"
    assert canary not in res.text
    assert canary not in caplog.text
    pid, _ = run
    for path in store.project_dir(settings, pid).rglob("*"):
        assert canary not in path.name
        if path.is_file():
            assert canary.encode() not in path.read_bytes(), path
    # another model is another cache entry, so the stub is asked again
    calls = len(seen)
    again = client.get(
        res.url.path,
        params={"scenario": SCENARIO, "base_url": params["base_url"], "model": "m-two"},
        headers={"X-B2P-LLM-Key": canary},
    )
    assert ok(again)["summary"]["written_by"] == "api.openai.com · m-two"
    assert len(seen) == calls + 1


def test_a_chosen_provider_is_refused_without_echoing_the_key(
    client: TestClient, run: tuple[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    import uuid

    path = inspect(client, run, summary="false").url.path
    base = {"scenario": SCENARIO, "model": "m-one"}
    no_key = client.get(path, params={**base, "base_url": "https://api.openai.com/v1"})
    refused(no_key, 409, "no_key")
    short = client.get(
        path,
        params={**base, "base_url": "https://api.openai.com/v1"},
        headers={"X-B2P-LLM-Key": "k3y-q9z"},
    )
    assert "k3y-q9z" not in refused(short, 400, "bad_key")["reason"]
    canary = f"sk-v28b-canary-{uuid.uuid4().hex}"
    elsewhere = client.get(
        path,
        params={**base, "base_url": "https://evil.example/v1"},
        headers={"X-B2P-LLM-Key": canary},
    )
    with caplog.at_level("WARNING", logger=parcels.log.name):
        elsewhere = client.get(
            path,
            params={**base, "base_url": "https://evil.example/v1"},
            headers={"X-B2P-LLM-Key": canary},
        )
    reason = refused(elsewhere, 409, "model_config")["reason"]
    assert canary not in reason
    assert reason == parcels.MODEL_CONFIG_REFUSED  # its own sentence (lead low)
    # A1-2: the refusal is logged by its type only; neither the key nor the upstream
    # text (which names the refused host) is in the server log.
    assert "ProviderError" in caplog.text
    assert canary not in caplog.text and "evil.example" not in caplog.text
    half = client.get(path, params={"scenario": SCENARIO, "model": "m-one"})
    refused(half, 400, "bad_request")


def test_a_failed_summary_call_says_a_fixed_sentence_never_the_upstream_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """V28b (lead low 2026-11-22): a ProviderError or AnswerError of the summary call
    gives a fixed sentence with the error type only; no upstream text, path, value
    or key reaches the client, and the detail goes to the server log."""
    from typing import cast

    leak = "upstream said sk-v28b-leak at /srv/b2p/x value 7.25"

    def raising(exc: BaseException) -> Any:
        def ask(_request: Any) -> Any:
            raise exc

        return ask

    cases = [
        (parcels.ProviderError(leak), parcels.CALL_FAILED.format("ProviderError")),
        (parcels.AnswerError(leak), parcels.ANSWER_UNREADABLE.format("AnswerError")),
    ]
    for exc, want in cases:
        with caplog.at_level("WARNING", logger=parcels.log.name):
            got = parcels._summarize(cast(Any, None), raising(exc), 5.0)
        assert (got.status, got.reason) == (
            "not_available",
            parcels.NOT_AVAILABLE + want,
        )
        assert "sk-v28b-leak" not in (got.reason or "") and "/srv" not in (
            got.reason or ""
        )
    # A1-2 (lead blocker 2026-11-22): the server log names the error type only, never
    # its text, so a key or a path in an upstream error reaches no log either.
    assert "ProviderError" in caplog.text and "AnswerError" in caplog.text
    assert "sk-v28b-leak" not in caplog.text and "/srv" not in caplog.text
    assert "upstream said" not in caplog.text

    def slow(_request: Any) -> Any:
        time.sleep(1.0)

    got = parcels._summarize(cast(Any, None), slow, 0.05)
    assert got.reason == parcels.NOT_AVAILABLE + parcels.TIMED_OUT
