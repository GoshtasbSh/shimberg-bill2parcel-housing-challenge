"""Tests for the run's place map (team lead 2026-11-25: the workbench results showed a
grey Florida outline, so where a bill adds homes could not be seen): each city of the
run's county and its unincorporated land as Web Mercator outlines with the city's
median change and 8 in 10 range, placed on a lon/lat box for the basemap.

The lead wrote them first on 2026-11-25. Outlines are numbers only (path data); the
app colours them from the theme, so no markup or colour comes from the API.
"""

import re
from typing import Any

import duckdb
import pytest
import shapely
from b2p_api import placemap
from b2p_api.runs import PlacesUnit

COUNTY = shapely.box(-82.6, 29.4, -82.0, 29.9)
GAINESVILLE = shapely.box(-82.4, 29.6, -82.2, 29.75)
ALACHUA = shapely.box(-82.55, 29.75, -82.45, 29.85)


@pytest.fixture
def con() -> Any:
    c = duckdb.connect()
    c.execute(
        "create table counties (county_fips varchar, name varchar, geometry blob)"
    )
    c.execute("create table places (place_geoid varchar, name varchar, geometry blob)")
    c.execute("insert into counties values ('12001', 'Alachua', ?)", [COUNTY.wkb])
    c.execute(
        "insert into places values ('1225175', 'Gainesville', ?), "
        "('1200375', 'Alachua', ?), ('1299999', 'Elsewhere', ?)",
        [GAINESVILLE.wkb, ALACHUA.wkb, shapely.box(-80, 26, -79.9, 26.1).wkb],
    )
    return c


def _band(m: float) -> dict[str, float]:
    return {"median": m, "p10": m - 1, "p90": m + 1}


UNIT = PlacesUnit.model_validate(
    {
        "run_hash": "h" * 64,
        "unit": "places",
        "counties": [
            {
                "county_fips": "12001",
                "scenario": "bill",
                "places": [
                    {"place": "1225175", "name": "Gainesville", **_band(800)},
                    {"place": "1200375", "name": "Alachua", **_band(0)},
                ],
                "unincorporated": _band(120),
                "new_plat": _band(5),
                "county": _band(925),
                "matches_county": True,
            }
        ],
    }
)


def test_each_city_and_the_unincorporated_land_has_an_outline_and_its_numbers(
    con: Any,
) -> None:
    m = placemap.place_map(con, UNIT, "bill")
    by = {s.id: s for s in m.shapes}
    assert set(by) == {"county:12001", "place:1225175", "place:1200375", "rest:12001"}
    assert by["place:1225175"].name == "Gainesville"
    assert (by["place:1225175"].median, by["place:1225175"].p90) == (800, 801)
    assert by["rest:12001"].median == 120
    assert by["county:12001"].kind == "county"
    w, s, e, n = m.map_box
    assert -82.7 < w < -82.5 and -82.0 < e < -81.9 and 29.3 < s < 29.4 and n > 29.9


def test_outlines_are_path_numbers_only(con: Any) -> None:
    m = placemap.place_map(con, UNIT, "bill")
    for shape in m.shapes:
        assert shape.d and re.fullmatch(r"[MLZ0-9. \-]+", shape.d), shape.id


def test_unincorporated_land_is_the_county_less_its_cities(con: Any) -> None:
    m = placemap.place_map(con, UNIT, "bill")
    rest = next(s for s in m.shapes if s.kind == "rest")
    county = next(s for s in m.shapes if s.kind == "county")
    assert rest.area < county.area
    assert rest.area == pytest.approx(
        county.area - sum(s.area for s in m.shapes if s.kind == "place"), rel=1e-6
    )


def test_a_scenario_the_unit_does_not_hold_is_refused(con: Any) -> None:
    with pytest.raises(LookupError):
        placemap.place_map(con, UNIT, "other")


def test_the_route_answers_404_for_an_unknown_run(client: Any) -> None:
    pid = client.post("/api/projects", json={"title": "Map"}).json()["id"]
    r = client.get(
        f"/api/projects/{pid}/runs/{'0' * 64}/places/map", params={"scenario": "x"}
    )
    assert r.status_code == 404
    assert r.json()["code"] in ("no_run", "no_places")
