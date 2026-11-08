# These tests check the rent join of the parcels view after V12: every parcel takes the
# ACS B25031 bedroom medians and the B25111 new-build premium of its own county from
# rents-acs; a suppressed cell or a county without a row stays NULL with a reason.
# Session V12 made them; every layer is synthetic and written into tmp_path at run time.
from pathlib import Path
from typing import Any

import pytest
from b2p.store import LAYER_VIEWS, build_store, connect
from synth_parcels import (
    COUNTY_A_RENTS,
    COUNTY_B_REASON,
    COUNTY_B_RENTS,
    NO_POINT,
    PREMIUM_A,
    PREMIUM_B_REASON,
    write_new_layers,
)
from synth_store import (
    CITY_A,
    CITY_B,
    parcel_id,
    write_attributes,
    write_places,
    write_polygon_part,
    write_polygons,
)

RENTS = "rent_0br, rent_1br, rent_2br, rent_3br, rent_4br"


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.delenv("B2P_LAYERS_DIR", raising=False)
    write_polygons(data)
    write_polygon_part(data, NO_POINT[0], [(NO_POINT[1], None, None)])  # type: ignore[list-item]
    write_attributes(data)
    write_places(data, [CITY_A, CITY_B])
    write_new_layers(data)
    build_store(data)
    return data


def one(data: Path, co_no: int, pid: str, columns: str) -> tuple[Any, ...]:
    con = connect(data)
    try:
        sql = f"SELECT {columns} FROM parcels WHERE co_no = ? AND parcel_id = ?"  # noqa: S608
        found = con.execute(sql, [co_no, pid]).fetchall()
    finally:
        con.close()
    assert len(found) == 1
    return found[0]


def test_the_rents_view_reads_rents_acs_and_not_the_retired_hud_layer() -> None:
    assert LAYER_VIEWS["rents"] == "rents-acs"
    assert "rents-hud" not in LAYER_VIEWS.values()


def test_a_parcel_takes_its_county_b25031_rents_and_the_acs_source(
    sample: Path,
) -> None:
    got = one(sample, 11, parcel_id(11, 4), f"{RENTS}, rent_source, rent_reason")
    assert got == (*COUNTY_A_RENTS, "acs_b25031", None)


def test_each_county_gets_its_own_rents_with_no_leakage(sample: Path) -> None:
    a = one(sample, 11, parcel_id(11, 25), RENTS)
    b = one(sample, 12, parcel_id(12, 5), RENTS)
    assert list(a) == COUNTY_A_RENTS
    assert list(b) == COUNTY_B_RENTS


def test_a_suppressed_bedroom_cell_is_null_with_the_layer_reason(sample: Path) -> None:
    got = one(sample, 12, parcel_id(12, 5), "rent_3br, rent_source, rent_reason")
    assert got == (None, "acs_b25031", COUNTY_B_REASON)


def test_a_county_without_a_rents_row_has_null_rents_and_a_reason(sample: Path) -> None:
    got = one(sample, *NO_POINT, f"{RENTS}, rent_source, rent_reason")
    assert got == (None,) * 6 + ("no rents-acs row for this county",)


def test_the_new_build_premium_is_the_county_value(sample: Path) -> None:
    got = one(
        sample, 11, parcel_id(11, 4), "rent_premium_new_build, rent_premium_reason"
    )
    assert got == (pytest.approx(PREMIUM_A), None)


def test_a_suppressed_e002_premium_is_null_with_the_layer_reason(sample: Path) -> None:
    got = one(
        sample, 12, parcel_id(12, 5), "rent_premium_new_build, rent_premium_reason"
    )
    assert got == (None, PREMIUM_B_REASON)


def test_a_county_without_a_row_has_a_null_premium_with_a_reason(sample: Path) -> None:
    got = one(sample, *NO_POINT, "rent_premium_new_build, rent_premium_reason")
    assert got == (None, "no rents-acs row for this county")


def test_a_store_built_before_v12_refuses_with_the_rebuild_commands() -> None:
    """Lead gate 2026-11-07: a store whose rents view is still the HUD layer (fmr_*
    columns) made DuckDB fail with "window expression is not supported here"; the
    read now names the missing columns and the commands that rebuild the store."""
    import duckdb
    import pytest
    from b2p.parcels_view import check_rents_view

    con = duckdb.connect()
    con.execute(
        "CREATE VIEW rents AS SELECT 'county' AS kind, '12001' AS county_fips, "
        "1 AS fmr_0, 2 AS fmr_2"
    )
    with pytest.raises(ValueError) as err:
        check_rents_view(con)
    text = str(err.value)
    assert "rent_2br" in text and "rents-acs" in text
    assert "b2p data fetch rents-acs --counties 11" in text
    assert "b2p data build-store" in text and "b2p data build --" not in text
    con.execute(
        "CREATE OR REPLACE VIEW rents AS SELECT '12001' AS county_fips, "
        "1 AS rent_0br, 1 AS rent_1br, 1 AS rent_2br, 1 AS rent_3br, 1 AS rent_4br, "
        "0.1 AS premium_new_build"
    )
    check_rents_view(con)  # a V12 store passes
    con.execute("DROP VIEW rents")
    check_rents_view(con)  # no rents view: the typed empty stand-in is used


def test_the_refusal_names_commands_the_cli_accepts() -> None:
    """Lead gate 2026-11-07: the old text named `b2p data build`, which does not
    exist. Every rebuild command in the refusal must parse with the b2p CLI."""
    import shlex

    import pytest
    from b2p.cli import main
    from b2p.parcels_view import REBUILD, REBUILD_COMMANDS

    assert REBUILD_COMMANDS
    for command in REBUILD_COMMANDS:
        assert command in REBUILD
        words = shlex.split(command)
        assert words[:3] == ["uv", "run", "b2p"]
        with pytest.raises(SystemExit) as done:
            main([*words[3:], "--help"])  # argparse: 0 = parsed, 2 = refused
        assert done.value.code == 0, command
