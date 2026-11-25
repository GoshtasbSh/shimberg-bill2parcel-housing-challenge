"""Tests for the parcel lookup's address type-ahead and point lookup (team lead
2026-11-25: the lookup takes any US address, suggests full matches while the user types
and finds the parcel at the chosen address). The lead wrote them first on 2026-11-25.
The geocoder is always a fake (a stub function or a urllib handler), so no test reaches
the network; every parcel, address and county shape here is synthetic.
"""

from __future__ import annotations

import dataclasses
import http.client
import io
import json
import logging
import time
import urllib.request
import urllib.response
from collections import OrderedDict
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pyarrow as pa
import pyarrow.parquet as pq
import pyproj
import pytest
import shapely
from b2p.states import metric_crs
from b2p.store import build_store
from b2p_api import geocode, lookup, store
from b2p_api.app import Refusal, Settings, create_app, load_settings
from b2p_api.parcels import ParcelHit
from fastapi.testclient import TestClient
from synth_store import nal_columns, write_part, write_polygon_part

# Synthetic parcels near a spot in Gainesville (illustrative, never real data): id,
# site address (the county pads some with two spaces), city, zip, the square's centre
# offset from the origin in metres and its side in metres.
ORIGIN = (-82.3549, 29.6436)  # lon, lat
PARCELS: list[tuple[str, str | None, str | None, str | None, tuple[int, int], int]] = [
    ("06460-122-002", "2256  MUSEUM RD", "GAINESVILLE", "32603", (0, 0), 40),
    ("09504-003-000", "1005 NW 13TH ST", "GAINESVILLE", "32601", (100, 0), 40),
    ("05884-001-000", "10001 NW 13TH ST", "GAINESVILLE", "32601", (200, 0), 40),
    ("03000-000-001", "14 MAIN ST", "ALACHUA", "32615", (300, 0), 40),
    ("07000-000-001", "100 SW 1ST AVE", "GAINESVILLE", "32601", (400, 0), 40),
    ("07000-000-002", "100 SW 1ST AVE", "GAINESVILLE", "32601", (400, 100), 40),
    ("08000-000-000", "500 BIG LOT RD", "GAINESVILLE", "32601", (1000, 0), 200),
    ("08000-000-001", "501 SMALL LOT RD", "GAINESVILLE", "32601", (1000, 0), 20),
    ("01000-000-000", None, None, None, (600, 0), 40),  # campus housing, no address
]
MUSEUM = "06460-122-002"
# County boxes in lon, lat degrees (synthetic shapes, real names and FIPS codes).
COUNTIES = [
    ("12001", "Alachua", (-82.66, 29.41, -82.05, 29.95)),
    ("12095", "Orange", (-81.66, 28.34, -80.86, 28.79)),
]
ORANGE_POINT = (28.54, -81.38)  # lat, lon
OUTSIDE_POINT = (33.75, -84.39)
R_TEMPLATE = "/api/projects/{project_id}/runs/{run_id}/parcels"
R = "/api/projects/p-000000/runs/r1/parcels"
REAL_CACHED_SEARCH = geocode.cached_search


def _forward() -> pyproj.Transformer:
    return pyproj.Transformer.from_crs("EPSG:4326", metric_crs(), always_xy=True)


def _back() -> pyproj.Transformer:
    return pyproj.Transformer.from_crs(metric_crs(), "EPSG:4326", always_xy=True)


def point(dx: float, dy: float) -> tuple[float, float]:
    """Return (lat, lon) of the spot dx, dy metres from the origin in the metric CRS."""
    x0, y0 = _forward().transform(*ORIGIN)
    lon, lat = _back().transform(x0 + dx, y0 + dy)
    return float(lat), float(lon)


def build_tiny(data: Path) -> Path:
    """Write the synthetic county 11 parcels, their site addresses and two county
    shapes, then build the store."""
    x0, y0 = _forward().transform(*ORIGIN)
    write_polygon_part(data, 11, [(p[0], *ORIGIN) for p in PARCELS])
    part = data / "parcels-fgio" / "co_no=11" / "part.parquet"
    shapes = []
    for _, _, _, _, (dx, dy), side in PARCELS:
        cx, cy, h = x0 + dx, y0 + dy, side / 2
        shapes.append(shapely.to_wkb(shapely.box(cx - h, cy - h, cx + h, cy + h)))
    table = pq.read_table(part)
    at = table.schema.get_field_index("geometry")
    table = table.set_column(at, "geometry", pa.array(shapes, pa.binary()))
    pq.write_table(table, part)
    named = [p for p in PARCELS if p[1] is not None]
    columns = nal_columns(11, [p[0] for p in named])
    columns["phy_addr1"] = pa.array([p[1] for p in named], pa.string())
    columns["phy_city"] = pa.array([p[2] for p in named], pa.string())
    columns["phy_zipcd"] = pa.array([p[3] for p in named], pa.string())
    write_part(data, "nal-dor", 11, columns)
    folder = data / "counties-census"
    folder.mkdir(parents=True)
    counties = pa.table(
        {
            "county_fips": [c[0] for c in COUNTIES],
            "name": [c[1] for c in COUNTIES],
            "geometry": pa.array(
                [shapely.to_wkb(shapely.box(*c[2])) for c in COUNTIES], pa.binary()
            ),
        }
    )
    pq.write_table(counties, folder / "counties-census.parquet")
    build_store(data)
    return data


class FakeGeocoder:
    """Stands in for geocode.cached_search: records each call and answers places."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[float, float] | None]] = []
        self.places: list[geocode.Place] = []
        self.error: Exception | None = None
        self.delay = 0.0

    def __call__(
        self, query: str, bias: tuple[float, float] | None
    ) -> list[geocode.Place]:
        self.calls.append((query, bias))
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return list(self.places)


@pytest.fixture(autouse=True)
def fake_geo(monkeypatch: pytest.MonkeyPatch) -> FakeGeocoder:
    """Every test of this module answers the geocoder from memory."""
    fake = FakeGeocoder()
    monkeypatch.setattr(geocode, "cached_search", fake)
    return fake


@pytest.fixture
def tiny(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """The conftest settings on the tiny synthetic store."""
    data = build_tiny(tmp_path / "tiny")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    return dataclasses.replace(settings, data_dir=data)


def suggest(s: Settings, q: str, limit: int = 8) -> list[lookup.AddressSuggestion]:
    cur = store.store_cursor(s)
    try:
        return lookup.suggest(s, cur, (11,), q, limit)
    finally:
        cur.close()


def ids(s: Settings, q: str, limit: int = 8) -> list[str | None]:
    return [h.parcel_id for h in suggest(s, q, limit)]


def at(s: Settings, lat: float, lon: float) -> ParcelHit:
    cur = store.store_cursor(s)
    try:
        return lookup.parcel_at(s, cur, (11,), lat, lon)
    finally:
        cur.close()


# The local part: the store's site addresses and parcel ids.


def test_a_typed_prefix_suggests_the_full_parcel_address(tiny: Settings) -> None:
    first = suggest(tiny, "2256 mus")[0]
    assert first.label == "2256 MUSEUM RD, GAINESVILLE 32603"
    assert (first.source, first.parcel_id, first.co_no, first.county_fips) == (
        "parcel",
        MUSEUM,
        11,
        "12001",
    )
    lat, lon = point(0, 0)
    assert first.lat == pytest.approx(lat, abs=1e-4)
    assert first.lon == pytest.approx(lon, abs=1e-4)


def test_words_in_another_order_the_city_a_typo_or_the_state_still_match(
    tiny: Settings,
) -> None:
    for q in (
        "museum 2256",
        "2256 Museum Rd, Gainesville",
        "2256 musem rd",
        "2256 MUSEUM RD, GAINESVILLE, FL 32603",
        "2256 museum rd gainesville 32611",  # one word (a wrong zip) left over
    ):
        assert ids(tiny, q)[0] == MUSEUM, q


def test_a_parcel_id_prefix_matches_with_or_without_dashes(tiny: Settings) -> None:
    assert ids(tiny, "06460-12")[0] == MUSEUM
    assert ids(tiny, "0646012")[0] == MUSEUM
    hit = suggest(tiny, "01000-000")[0]
    assert (hit.parcel_id, hit.label) == ("01000-000-000", "Parcel 01000-000-000")


def test_an_address_of_several_parcels_lists_each_with_its_id(tiny: Settings) -> None:
    hits = suggest(tiny, "100 sw 1st ave")
    assert [h.parcel_id for h in hits[:2]] == ["07000-000-001", "07000-000-002"]
    assert hits[0].label == "100 SW 1ST AVE, GAINESVILLE 32601 (parcel 07000-000-001)"


def test_distinct_addresses_come_before_more_parcels_of_one_address(
    tiny: Settings,
) -> None:
    labels = [h.label.split(" (parcel")[0] for h in suggest(tiny, "gainesville", 6)]
    assert len(labels) == 6
    assert len(set(labels)) == 6


def test_the_limit_caps_the_list(tiny: Settings) -> None:
    assert len(suggest(tiny, "gainesville", 2)) == 2


def test_unrelated_or_hostile_text_suggests_no_parcel(tiny: Settings) -> None:
    for q in ("zzzz qqqq", "' OR 1=1 --", "%%", "corry village"):
        assert suggest(tiny, q) == [], q


def test_the_address_index_is_built_once_per_store_generation(
    tiny: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    builds: list[int] = []
    real = lookup.build_index

    def counted(*args: Any) -> lookup.AddressIndex:
        builds.append(1)
        return real(*args)

    monkeypatch.setattr(lookup, "build_index", counted)
    suggest(tiny, "2256 mus")
    suggest(tiny, "1005 nw")
    assert len(builds) == 1
    store.reset_store(tiny)
    suggest(tiny, "2256 mus")
    assert len(builds) == 2


# The geocoder part, merged after the local part.


def test_geocoder_hits_follow_local_hits_and_one_in_a_local_parcel_is_dropped(
    tiny: Settings, fake_geo: FakeGeocoder
) -> None:
    fake_geo.places = [
        geocode.Place("2256 Museum Road, Gainesville, Florida 32603", *point(0, 0)),
        geocode.Place("Corry Village, Gainesville, Florida 32603", *point(600, 0)),
        geocode.Place("2256 Museum Road, Orlando, Florida 32801", *ORANGE_POINT),
    ]
    hits = suggest(tiny, "2256 museum")
    assert [(h.source, h.parcel_id) for h in hits] == [
        ("parcel", MUSEUM),
        ("geocoder", "01000-000-000"),
        ("geocoder", None),
    ]
    corry, orlando = hits[1], hits[2]
    assert corry.label == "Corry Village, Gainesville, Florida 32603"
    assert (corry.co_no, corry.county_fips) == (11, "12001")
    assert (corry.lat, corry.lon) == pytest.approx(point(600, 0))
    assert (orlando.co_no, orlando.county_fips) == (58, "12095")
    assert (orlando.lat, orlando.lon) == ORANGE_POINT


def test_geocoder_places_on_one_parcel_are_listed_once(
    tiny: Settings, fake_geo: FakeGeocoder
) -> None:
    fake_geo.places = [
        geocode.Place("Corry Village, 620 Corry Circle", *point(600, 0)),
        geocode.Place("Corry Village, 309 Village Drive", *point(610, 10)),
        geocode.Place("Corry Village Parking", *point(590, -10)),
    ]
    hits = suggest(tiny, "corry village")
    assert [(h.label, h.parcel_id) for h in hits] == [
        ("Corry Village, 620 Corry Circle", "01000-000-000")
    ]


def test_outside_hits_keep_a_few_slots_when_local_hits_fill_the_list(
    tiny: Settings, fake_geo: FakeGeocoder
) -> None:
    fake_geo.places = [geocode.Place("Somewhere in Orange County", *ORANGE_POINT)]
    hits = suggest(tiny, "gainesville", 3)
    assert [h.source for h in hits] == ["parcel", "parcel", "geocoder"]


def test_a_geocoder_failure_or_timeout_returns_the_local_part(
    tiny: Settings, fake_geo: FakeGeocoder, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_geo.error = RuntimeError("down")
    assert ids(tiny, "2256 museum") == [MUSEUM]
    fake_geo.error = None
    fake_geo.delay = 1.0
    fake_geo.places = [geocode.Place("Late", *ORANGE_POINT)]
    monkeypatch.setattr(lookup, "GEO_WAIT_S", 0.1)
    start = time.monotonic()
    hits = suggest(tiny, "2256 museum")
    assert time.monotonic() - start < 0.8
    assert [h.source for h in hits] == ["parcel"]


def test_the_geocoder_is_skipped_when_off_exposed_or_for_ids_and_short_text(
    tiny: Settings, fake_geo: FakeGeocoder
) -> None:
    suggest(dataclasses.replace(tiny, geocoder="off"), "2256 museum")
    suggest(dataclasses.replace(tiny, bind_host="0.0.0.0"), "2256 museum")  # noqa: S104
    suggest(tiny, "06460-122")
    suggest(tiny, "22")
    assert fake_geo.calls == []
    suggest(tiny, "2256 museum")
    assert [c[0] for c in fake_geo.calls] == ["2256 museum"]
    bias = fake_geo.calls[0][1]
    assert bias == pytest.approx((29.68, -82.355))


def test_the_typed_text_is_never_logged(
    tiny: Settings,
    fake_geo: FakeGeocoder,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    typed = "2256 secretive lane"
    fake_geo.error = RuntimeError(f"https://photon.komoot.io/api?q={typed}")
    suggest(tiny, typed)
    monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (FakePhoton(500, b"no"),))
    with pytest.raises(geocode.GeocodeError):
        geocode.search(typed, None)
    monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (FakePhoton(200, BODY),))
    geocode.search(typed, None)
    logged = "\n".join(
        r.getMessage() + str(r.exc_text or "") + str(r.exc_info or "")
        for r in caplog.records
    )
    assert "secretive" not in logged.lower()


def test_the_access_log_hides_the_lookup_text(settings: Settings) -> None:
    create_app(settings)
    access = logging.getLogger("uvicorn.access")
    shown = []
    for path in (
        R + "/suggest?q=2256+secretive+lane&limit=8",
        R + "/at?lat=29.6&lon=-82.3",
        R + "?q=2256+secretive+lane",
        "/api/health?x=1",
    ):
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            __file__,
            1,
            '%s - "%s %s HTTP/%s" %d',
            ("127.0.0.1:5000", "GET", path, "1.1", 200),
            None,
        )
        assert access.filter(record)
        shown.append(record.getMessage())
    assert all("secretive" not in m and "29.6" not in m for m in shown)
    assert '"GET ' + R + '/suggest?(query hidden) HTTP/1.1"' in shown[0]
    assert "/api/health?x=1" in shown[3]


# The point lookup.


def test_a_point_inside_a_parcel_returns_that_parcel(tiny: Settings) -> None:
    assert at(tiny, *point(5, 5)) == ParcelHit(
        parcel_id=MUSEUM,
        co_no=11,
        county_fips="12001",
        address="2256  MUSEUM RD",
        city="GAINESVILLE",
        zip="32603",
    )


def test_the_smallest_parcel_holding_the_point_wins(tiny: Settings) -> None:
    assert at(tiny, *point(1000, 0)).parcel_id == "08000-000-001"
    assert at(tiny, *point(1050, 50)).parcel_id == "08000-000-000"


def test_a_point_near_a_parcel_takes_the_nearest_within_30_m(tiny: Settings) -> None:
    assert at(tiny, *point(0, 30)).parcel_id == MUSEUM  # 10 m north of its edge
    with pytest.raises(Refusal) as err:
        at(tiny, *point(0, 65))  # 45 m north
    assert (err.value.status, err.value.error.code) == (404, "no_parcel")


def test_a_point_in_another_county_names_that_county(tiny: Settings) -> None:
    with pytest.raises(Refusal) as err:
        at(tiny, *ORANGE_POINT)
    assert (err.value.status, err.value.error.code) == (404, "outside_run")
    assert err.value.error.reason == (
        "This address is in Orange County; this run covers Alachua."
    )


def test_a_point_outside_every_loaded_county_says_so(tiny: Settings) -> None:
    with pytest.raises(Refusal) as err:
        at(tiny, *OUTSIDE_POINT)
    assert (err.value.status, err.value.error.code) == (404, "outside_run")
    assert err.value.error.reason == (
        "This address is outside the Florida counties loaded here; this run covers "
        "Alachua."
    )


# The routes.


@pytest.fixture
def tiny_client(
    tiny: Settings, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """A client on the tiny store whose every run covers county 11."""
    run = SimpleNamespace(counties=[11])
    monkeypatch.setattr(lookup, "project_run", lambda s, p, r: (None, None, run))
    app = create_app(tiny)
    with TestClient(
        app, base_url="http://127.0.0.1", headers={"X-B2P-Client": "app"}
    ) as client:
        yield client


def test_the_suggest_route_answers_the_suggestion_shape(
    tiny_client: TestClient,
) -> None:
    response = tiny_client.get(R + "/suggest", params={"q": "2256 mus"})
    assert response.status_code == 200, response.text
    first = response.json()[0]
    assert set(first) == {
        "label",
        "source",
        "parcel_id",
        "co_no",
        "county_fips",
        "lat",
        "lon",
    }
    assert (first["source"], first["parcel_id"], first["county_fips"]) == (
        "parcel",
        MUSEUM,
        "12001",
    )


def test_the_suggest_route_checks_the_text_and_the_limit(
    tiny_client: TestClient,
) -> None:
    for q in ("a", "  a  ", "x" * 201):
        response = tiny_client.get(R + "/suggest", params={"q": q})
        assert response.status_code == 400, q
        assert response.json()["code"] == "bad_request"
    for limit in (0, 21):
        response = tiny_client.get(R + "/suggest", params={"q": "ab", "limit": limit})
        assert response.status_code == 422, limit
        assert set(response.json()) == {"code", "reason", "items"}
    response = tiny_client.get(R + "/suggest", params={"q": "x" * 200, "limit": 20})
    assert response.status_code == 200


def test_the_at_route_answers_a_parcel_hit_or_an_api_error(
    tiny_client: TestClient,
) -> None:
    lat, lon = point(5, 5)
    response = tiny_client.get(R + "/at", params={"lat": lat, "lon": lon})
    assert response.status_code == 200, response.text
    assert response.json()["parcel_id"] == MUSEUM
    lat, lon = ORANGE_POINT
    response = tiny_client.get(R + "/at", params={"lat": lat, "lon": lon})
    assert response.status_code == 404
    assert response.json()["code"] == "outside_run"
    for params in (
        {"lat": 91, "lon": 0},
        {"lat": 0, "lon": -181},
        {"lat": "nan", "lon": 0},
        {"lat": 0, "lon": "inf"},
        {"lat": 0},
    ):
        response = tiny_client.get(R + "/at", params=params)
        assert response.status_code == 422, params
        assert set(response.json()) == {"code", "reason", "items"}


def test_a_missing_project_is_refused_with_no_project(client: TestClient) -> None:
    base = "/api/projects/nope-000000/runs/r1/parcels"
    response = client.get(base + "/suggest", params={"q": "2256 museum"})
    assert (response.status_code, response.json()["code"]) == (404, "no_project")
    response = client.get(base + "/at", params={"lat": 29.6, "lon": -82.3})
    assert (response.status_code, response.json()["code"]) == (404, "no_project")


def test_the_openapi_schema_lists_both_routes_with_api_error_refusals(
    settings: Settings,
) -> None:
    schema = create_app(settings).openapi()
    for path in (R_TEMPLATE + "/suggest", R_TEMPLATE + "/at"):
        responses = schema["paths"][path]["get"]["responses"]
        for status in ("400", "404", "409", "422"):
            content = responses[status]["content"]["application/json"]
            assert content["schema"]["$ref"] == "#/components/schemas/ApiError"
    props = schema["components"]["schemas"]["AddressSuggestion"]["properties"]
    assert set(props) == {
        "label",
        "source",
        "parcel_id",
        "co_no",
        "county_fips",
        "lat",
        "lon",
    }


# Settings: B2P_GEOCODER.


def test_b2p_geocoder_is_photon_by_default_off_when_set_and_refused_otherwise() -> None:
    base = {"B2P_API_ENV_FILE": "/nonexistent"}
    assert load_settings(base).geocoder == "photon"
    assert load_settings({**base, "B2P_GEOCODER": "off"}).geocoder == "off"
    assert load_settings({**base, "B2P_GEOCODER": " Off "}).geocoder == "off"
    with pytest.raises(ValueError, match="B2P_GEOCODER"):
        load_settings({**base, "B2P_GEOCODER": "nominatim"})


# The Photon call itself, answered by a urllib handler (never the network).


def feature(lon: float, lat: float, **props: str) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": props,
    }


BODY = json.dumps(
    {
        "type": "FeatureCollection",
        "features": [
            feature(
                -82.3549,
                29.6436,
                countrycode="US",
                type="house",
                housenumber="2256",
                street="Museum Road",
                city="Gainesville",
                state="Florida",
                postcode="32603",
            ),
            feature(
                -82.3611,
                29.6452,
                countrycode="US",
                type="other",
                name="Corry Village",
                city="Gainesville",
                state="Florida",
            ),
            feature(2.35, 48.85, countrycode="FR", type="house", street="Rue X"),
            feature(
                -82.32,
                29.65,
                countrycode="US",
                type="city",
                name="Gainesville",
                state="Florida",
            ),
        ],
    }
).encode()


class FakePhoton(urllib.request.HTTPSHandler):
    """Answers every https request from memory and records the requests."""

    def __init__(
        self, status: int = 200, body: bytes = b"{}", location: str | None = None
    ) -> None:
        super().__init__()
        self.status, self.body, self.location = status, body, location
        self.asked: list[urllib.request.Request] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:  # type: ignore[override]
        self.asked.append(req)
        headers = http.client.HTTPMessage()
        if self.location is not None:
            headers["Location"] = self.location
        resp = urllib.response.addinfourl(
            io.BytesIO(self.body), headers, req.full_url, self.status
        )
        resp.msg = "fake"  # type: ignore[attr-defined]
        return resp


def test_the_photon_call_asks_photon_alone_for_us_places_with_a_generic_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakePhoton(body=BODY)
    monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (fake,))
    places = geocode.search("2256 museum", (29.68, -82.355))
    assert places == [
        geocode.Place(
            "2256 Museum Road, Gainesville, Florida 32603", 29.6436, -82.3549
        ),
        geocode.Place("Corry Village, Gainesville, Florida", 29.6452, -82.3611),
    ]
    (req,) = fake.asked
    parts = urlsplit(req.full_url)
    assert (parts.scheme, parts.hostname, parts.port, parts.path) == (
        "https",
        "photon.komoot.io",
        None,
        "/api",
    )
    query = parse_qs(parts.query)
    assert query["q"] == ["2256 museum"]
    assert query["lang"] == ["en"]
    assert query["limit"] == [str(geocode.FETCH_LIMIT)]
    assert (query["lat"], query["lon"]) == (["29.68"], ["-82.355"])
    assert query["bbox"] == ["-180.0,17.5,-64.5,71.5"]
    assert req.get_header("User-agent") == geocode.USER_AGENT
    assert "@" not in geocode.USER_AGENT


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/api",
        "http://photon.komoot.io/api",
        "https://photon.komoot.io:8443/api",
        "https://user@photon.komoot.io/api",
        "https://photon.komoot.io.evil.example/api",
    ],
)
def test_the_host_policy_allows_photon_alone(url: str) -> None:
    with pytest.raises(geocode.GeocodeError):
        geocode.photon_policy(url)
    geocode.photon_policy("https://photon.komoot.io/api?q=a")


def test_a_redirect_is_refused_and_never_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakePhoton(302, b"", location="https://photon.komoot.io.evil.example/api")
    monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (fake,))
    with pytest.raises(geocode.GeocodeError):
        geocode.search("2256 museum", None)
    assert len(fake.asked) == 1


def test_an_error_status_a_bad_body_or_an_oversized_answer_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for fake in (FakePhoton(500, b"down"), FakePhoton(200, b"not json")):
        monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (fake,))
        with pytest.raises(geocode.GeocodeError):
            geocode.search("2256 museum", None)
    monkeypatch.setattr(geocode, "RESPONSE_MAX", 100)
    monkeypatch.setattr(geocode, "GEOCODER_HANDLERS", (FakePhoton(200, BODY),))
    with pytest.raises(geocode.GeocodeError):
        geocode.search("2256 museum", None)


def test_answers_are_cached_by_folded_text_and_failures_are_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    answers: list[Any] = [RuntimeError("down"), [geocode.Place("A", 29.0, -82.0)]]

    def search(query: str, bias: tuple[float, float] | None) -> list[geocode.Place]:
        calls.append(query)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return list(answer)

    monkeypatch.setattr(geocode, "search", search)
    monkeypatch.setattr(geocode, "_CACHE", OrderedDict())
    with pytest.raises(RuntimeError):
        REAL_CACHED_SEARCH("2256  Museum", None)
    first = REAL_CACHED_SEARCH("2256  Museum", None)
    assert REAL_CACHED_SEARCH("2256 museum", None) == first
    assert calls == ["2256  Museum", "2256  Museum"]


def test_far_away_places_are_dropped_when_the_text_already_matches_a_run_parcel(
    tiny: Settings, fake_geo: FakeGeocoder
) -> None:
    """Live check 2026-11-25: "2256 museu" listed museums in Virginia and Iowa under
    the matching Gainesville parcel. With a local match, a place outside every loaded
    county is noise; with no local match it is still listed (it names its place)."""
    fake_geo.places = [
        geocode.Place("Iowa Aviation Museum, 2251 Airport Road, Iowa", 42.0, -93.6),
        geocode.Place("2256 Museum Road, Orlando, Florida 32801", *ORANGE_POINT),
    ]
    hits = suggest(tiny, "2256 museum")
    assert [(h.source, h.county_fips) for h in hits] == [
        ("parcel", "12001"),
        ("geocoder", "12095"),
    ]
    far = suggest(tiny, "aviation museum iowa")
    assert [h.label for h in far] == [
        "Iowa Aviation Museum, 2251 Airport Road, Iowa",
        "2256 Museum Road, Orlando, Florida 32801",
    ]
