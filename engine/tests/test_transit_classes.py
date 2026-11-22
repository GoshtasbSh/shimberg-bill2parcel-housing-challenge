# These tests check the transit stop classes and thresholds of b2p.transit_classes
# (D-1.29 statutory hub, D-1.37 TOD major stop): mode parsing of NTAD stop_type_text
# with and without its literal quotes, the listed bus hubs, the rail-only and
# CARRYOVER labels, one graph pass per non-empty distinct class and the inclusive
# quarter and half mile limits through the walk network. Session V22 (WP2) made them;
# every stop, road and register is synthetic.
import logging

import numpy as np
import pytest
import shapely
from b2p import parcels, transit_classes, walknet
from b2p.gtfs_licences import parse_register
from b2p.transit_classes import (
    CARRYOVER,
    HALF_MILE_M,
    QUARTER_MILE_M,
    HubList,
    classify,
    load_hubs,
    modes,
)
from test_gtfs_licences import LABEL, agency, register

UNLICENSED = parse_register(register(agency()))
LICENSED = parse_register(
    register(
        agency(
            licence_quote="CC BY 4.0",
            licence_class="attribution",
            derived_use_allowed=True,
        )
    )
)
NO_HUBS = HubList(schema_version=1, statewide_list="NOT FOUND")


def hubs(*stops: tuple[str, str], fips: str = "12001") -> HubList:
    return HubList.model_validate(
        {
            "schema_version": 1,
            "statewide_list": "NOT FOUND",
            "hubs": [
                {
                    "county_fips": fips,
                    "name": "Synthetic Transfer Station",
                    "agency": "Synthetic Transit",
                    "stops": [
                        {"feed_id": f, "stop_id": s, "ntad_stop_name": "Syn"}
                        for f, s in stops
                    ],
                    "source_url": "https://example.org/hubs",
                    "access_date": "2026-11-08",
                    "quote": "synthetic",
                    "match_note": "synthetic",
                }
            ],
        }
    )


def test_thresholds_are_exact_international_feet() -> None:
    assert QUARTER_MILE_M == 1320 * 0.3048
    assert HALF_MILE_M == 2640 * 0.3048
    assert transit_classes.ONE_MILE_M == 5280 * 0.3048 == walknet.CUTOFF_M
    assert parcels.ONE_MILE_M == transit_classes.ONE_MILE_M


@pytest.mark.parametrize(
    ("text", "hub", "tod"),
    [
        ('"Rail"', True, True),
        ("Rail", True, True),
        ('"Tram, Streetcar, Light rail"', True, True),
        ("Tram, Streetcar, Light rail", True, True),
        ('"Subway, Metro"', True, True),
        ('"Tram, Streetcar, Light rail";"Bus"', True, True),
        ("Subway, Metro;Bus", True, True),
        ('"Monorail"', False, True),
        ('"Bus"', False, False),
        ("Bus", False, False),
        ('"Ferry"', False, False),
        ('"Bus";"Trolleybus"', False, False),
        ("", False, False),
        (None, False, False),
    ],
)
def test_stop_type_text_classifies_with_and_without_quotes(
    text: str | None, hub: bool, tod: bool
) -> None:
    got = classify(11, [text], ["f"], ["s"], NO_HUBS, UNLICENSED)
    assert (got.picks["hub"].size == 1) is hub
    assert (got.picks["hub_listed"].size == 1) is hub
    assert (got.picks["tod_major"].size == 1) is tod
    assert got.picks["any"].tolist() == [0]


def test_modes_split_on_semicolons_and_strip_quotes() -> None:
    assert modes('"Tram, Streetcar, Light rail";"Bus"') == {
        "tram, streetcar, light rail",
        "bus",
    }
    assert modes(' "Bus" ; ') == {"bus"}
    assert modes(3) == frozenset()


def test_a_listed_bus_hub_enters_hub_listed_only() -> None:
    texts = ['"Bus"', '"Bus"', '"Rail"']
    got = classify(
        11, texts, ["f", "f", "f"], ["1", "2", "3"], hubs(("f", "2")), UNLICENSED
    )
    assert got.picks["hub"].tolist() == [2]
    assert got.picks["hub_listed"].tolist() == [1, 2]
    assert got.picks["tod_major"].tolist() == [2]


def test_a_hub_of_another_county_or_feed_is_not_listed() -> None:
    texts = ['"Bus"', '"Bus"']
    other = hubs(("f", "1"), fips="12003")
    got = classify(11, texts, ["f", "g"], ["1", "2"], other, UNLICENSED)
    assert got.picks["hub_listed"].size == 0
    got = classify(11, texts, ["f", "g"], ["1", "2"], hubs(("g", "1")), UNLICENSED)
    assert got.picks["hub_listed"].size == 0


def test_rail_only_label_when_no_feed_is_licensed() -> None:
    assert classify(11, ['"Bus"'], ["f"], ["s"], NO_HUBS, UNLICENSED).tod_basis == LABEL


def test_carryover_label_and_warning_when_a_feed_is_licensed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, "b2p.transit_classes"):
        got = classify(11, ['"Rail"'], ["f"], ["s"], NO_HUBS, LICENSED)
    assert got.tod_basis == CARRYOVER == "bus headway not built: CARRYOVER"
    assert got.picks["tod_major"].tolist() == [0]  # rail part (a) still runs
    assert "syn-feed" in caplog.text and CARRYOVER in caplog.text


def test_real_register_gives_alachua_the_rail_only_label() -> None:
    assert classify(11, [], [], []).tod_basis == LABEL


def test_real_hub_list_names_rts_transfer_stations_with_sources() -> None:
    found = load_hubs()
    assert found.statewide_list == "NOT FOUND"
    ids = {(s.feed_id, s.stop_id) for h in found.hubs for s in h.stops}
    assert ids == {("40030_1", "1"), ("40030_1", "1493")}
    assert all(h.source_url.startswith("https://go-rts.com/") for h in found.hubs)


def test_classes_with_no_stops_run_no_graph_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = walknet._node_distances

    def spy(*args: object, **kw: object) -> np.ndarray:
        calls.append(1)
        return real(*args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(walknet, "_node_distances", spy)
    lon = np.array([-82.30])
    lat = np.array([29.60])
    stops = _stops([(-82.301, 29.60, '"Bus"', "f", "1")])
    cols, summary = parcels._transit(lon, lat, stops, _road(), 11)
    # any runs; hub, hub_listed and tod_major have no stop: no pass, NULL distance.
    assert len(calls) == 1
    assert cols["hub_dist_m"].to_pylist() == [None]
    assert cols["tod_major_dist_m"].to_pylist() == [None]
    assert cols["hub_half_mi"].to_pylist() == [False]
    assert cols["tod_major_half_mi"].to_pylist() == [False]
    assert cols["transit_stop_quarter_mi"].to_pylist() == [True]
    assert {r["class"]: r["stop_count"] for r in summary} == {
        "any": 1,
        "hub": 0,
        "hub_listed": 0,
        "tod_major": 0,
    }


def test_equal_classes_share_one_graph_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = walknet._node_distances

    def spy(*args: object, **kw: object) -> np.ndarray:
        calls.append(1)
        return real(*args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(walknet, "_node_distances", spy)
    stops = _stops([(-82.301, 29.60, '"Rail"', "f", "1")])
    cols, _ = parcels._transit(
        np.array([-82.30]), np.array([29.60]), stops, _road(), 11
    )
    assert len(calls) == 1  # any = hub = hub_listed = tod_major
    found = {k: cols[k].to_pylist() for k in cols if k.endswith("_dist_m")}
    assert found["hub_dist_m"] == found["tod_major_dist_m"] == found["walk_dist_m"]
    assert found["hub_listed_dist_m"] == found["hub_dist_m"] != [None]


def _stops(rows: list[tuple[float, float, str, str, str]]) -> object:
    import pyarrow as pa

    names = ("lon", "lat", "stop_type_text", "feed_id", "stop_id")
    return pa.table({n: [r[i] for r in rows] for i, n in enumerate(names)})


def _road() -> object:
    import pyarrow as pa

    line = shapely.LineString([(-82.31, 29.60), (-82.301, 29.60), (-82.30, 29.60)])
    return pa.table({"geometry": [shapely.to_wkb(line)]})


@pytest.mark.parametrize(
    ("limit", "flag"),
    [(QUARTER_MILE_M, "transit_stop_quarter_mi"), (HALF_MILE_M, "hub_half_mi")],
)
def test_limits_are_inclusive_through_the_network(limit: float, flag: str) -> None:
    # A metric road from x = 0 to 2,000 m; the rail stop sits on node 0, parcels sit
    # on nodes at the limit and just past it, so their distances are exact.
    xs = [0.0, limit, limit + 0.001, 2000.0]
    g = walknet.graph_from_lines(np.array([shapely.LineString([(x, 0.0) for x in xs])]))
    found = walknet.distances(
        g,
        np.array([0.0]),
        np.array([0.0]),
        {"hub": np.array([0])},
        np.array(xs[1:3]),
        np.array([0.0, 0.0]),
    )["hub"]
    assert found[0] == limit
    has = np.array([True, True])
    assert transit_classes.within(found, has, limit).to_pylist() == [True, False]
    assert transit_classes.within(
        found, np.array([False, True]), limit
    ).to_pylist() == [
        None,
        False,
    ]
    assert flag  # both statute limits go through the same rule
