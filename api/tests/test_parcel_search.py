"""Tests for the parcel lookup's address search on the property appraiser's addresses
(team lead 2026-11-25: a typed address found nothing). The county file pads some
addresses with two spaces ("2256  MUSEUM RD", 1,578 Alachua rows), people type words in
another order or with the city, and make small typos; each still finds the parcel. The
lead wrote them first on 2026-11-25.
"""

from typing import Any

import duckdb
import pytest
from b2p_api import parcels

ROWS = [
    ("06460-122-002", "2256  MUSEUM RD", "GAINESVILLE"),
    ("09504-003-000", "1005 NW 13TH ST", "GAINESVILLE"),
    ("05884-001-000", "10001 NW 13TH ST", "GAINESVILLE"),
    ("03000-000-001", "14 MAIN ST", "ALACHUA"),
]


@pytest.fixture
def con() -> Any:
    c = duckdb.connect()
    c.execute(
        "create table pa (co_no int, parcel_id varchar, phy_addr1 varchar, "
        "phy_city varchar, phy_zipcd varchar)"
    )
    c.execute("create table pp (co_no int, parcel_id varchar)")
    for pid, addr, city in ROWS:
        c.execute("insert into pa values (11, ?, ?, ?, '32601')", [pid, addr, city])
        c.execute("insert into pp values (11, ?)", [pid])
    c.execute("create view parcel_attributes as select * from pa")
    c.execute("create view parcel_polygons as select * from pp")
    return c


def ids(con: Any, q: str) -> list[str]:
    return [h.parcel_id for h in parcels.search_parcels(con, q, [11], 20)]


def test_an_address_the_county_pads_with_two_spaces_is_found(con: Any) -> None:
    assert ids(con, "2256 museum rd") == ["06460-122-002"]


def test_words_in_another_order_or_with_the_city_still_match(con: Any) -> None:
    assert ids(con, "museum 2256") == ["06460-122-002"]
    assert ids(con, "2256 Museum Rd, Gainesville") == ["06460-122-002"]


def test_a_city_name_lists_parcels_of_that_city(con: Any) -> None:
    assert ids(con, "alachua") == ["03000-000-001"]


def test_a_small_typo_still_finds_the_address(con: Any) -> None:
    assert ids(con, "2256 musem rd") == ["06460-122-002"]


def test_an_exact_street_start_comes_before_a_longer_number(con: Any) -> None:
    assert ids(con, "1005 nw 13th st")[0] == "09504-003-000"


def test_unrelated_text_finds_nothing(con: Any) -> None:
    for q in ("282 corry village", "' OR 1=1 --", "%%", "zzzz qqqq"):
        assert ids(con, q) == [], q
