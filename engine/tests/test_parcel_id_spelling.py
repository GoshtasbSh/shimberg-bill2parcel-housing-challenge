"""This test checks the statewide parcel id spelling (2026-12-03, found by a Liberty
(49) test): a Map Data id with dashes and spaces takes the NAL id with the same
letters and digits when exactly one NAL id has them; an id the NAL already has, an
ambiguous key and an unknown id are kept. Every id is planted.
"""

import duckdb
from b2p import vintage_build as vb


def test_map_ids_take_the_nal_spelling_only_when_unique() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE nal AS SELECT * FROM (VALUES ('0011N6W00306000'), "
        "('01234-567-890'), ('AB-1'), ('AB 1'), ('X9')) t(parcel_id)"
    )
    con.execute(
        "CREATE TABLE p0 AS SELECT * FROM (VALUES (1, '001-1N-6W-00306 000'), "
        "(2, '01234-567-890'), (3, 'ab1'), (4, 'ZZ-7'), (5, NULL)) t(k, pid0)"
    )
    sql = (
        "WITH "  # noqa: S608 - planted ids only
        + vb.spelled_cte("p", "p0", "SELECT parcel_id FROM nal")
        + " SELECT k, pid FROM p ORDER BY k"
    )
    got = dict(con.execute(sql).fetchall())
    assert got == {
        1: "0011N6W00306000",  # Liberty: dashes and spaces dropped
        2: "01234-567-890",  # already a NAL id (Alachua spelling): kept
        3: "ab1",  # two NAL ids share the key AB1: not mapped
        4: "ZZ-7",  # no NAL id: kept
        5: None,
    }
