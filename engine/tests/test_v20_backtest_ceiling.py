"""V20-backtest (lead, 2026-11-22): a backtest at origin t reads the D-1.14 demand
ceiling built from what existed before January 1 of t only (D-1.38): the floor from
complete BPS years <= t - 1, and the BEBR identity (with its ACS vacancy and group
quarters terms) only when its data.lock date is before January 1 of t.

The V20-check checker found that runs.read_ceilings(origin=...) was tested but no
backtest code called it; the forward read used the latest bulletin (dated
2026-02-03) and the 2021-2025 window for every year. Synthetic stores and locks.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import duckdb
import pytest
from b2p import ceiling, runs
from tests.test_v20_ceiling_floor import ANNUAL_BEBR, FIPS, _store

# BEBR identity 100 a year; permits 2015-2019 at 40, 2020-2025 at 300 a year.
EARLY = {y: 40 for y in range(2015, 2020)}
LATE = {y: 300 for y in range(2020, 2026)}
BULLETIN = dt.date(2026, 2, 3)  # Bulletin 203, 2026 edition (layer snapshot date)
OLD = dt.date(2019, 2, 1)
ASOF_LATE = {"bebr-projections": BULLETIN, "rents-acs": dt.date(2026, 1, 29)}
ASOF_OLD = {"bebr-projections": OLD, "rents-acs": OLD}


def _origin(con: duckdb.DuckDBPyConnection, origin: int, asof: dict) -> dict:
    try:
        return ceiling.origin_bases(con, [FIPS], origin, asof)
    finally:
        con.close()


def test_forward_and_origin_floors_differ_on_a_planted_store() -> None:
    forward = runs.ceiling_bases(None, [FIPS], con=_store({**EARLY, **LATE}))[FIPS]  # type: ignore[arg-type]
    assert forward.window == (2021, 2025)
    assert forward.annual == pytest.approx(300.0)
    got = _origin(_store({**EARLY, **LATE}), 2020, ASOF_OLD)[FIPS]
    assert got.origin == 2020
    assert got.window == (2015, 2019)
    assert got.observed_total == pytest.approx(200.0)
    assert got.annual == pytest.approx(ANNUAL_BEBR)  # max(100, 40): BEBR binds
    assert got.binding == "bebr"


def test_years_at_or_after_the_origin_never_move_its_ceiling() -> None:
    a = _origin(_store({**EARLY, **LATE}), 2020, ASOF_OLD)[FIPS]
    later = {y: 9_999 for y in range(2020, 2027)}
    b = _origin(_store({**EARLY, **later}), 2020, ASOF_OLD)[FIPS]
    assert a == b


def test_a_bulletin_dated_after_the_origin_is_not_read() -> None:
    got = _origin(_store({**EARLY, **LATE}), 2024, ASOF_LATE)[FIPS]
    assert got.window == (2019, 2023)
    assert got.observed_total == pytest.approx(40 + 4 * 300)
    assert got.annual == pytest.approx((40 + 4 * 300) / 5)
    assert got.binding == "observed"
    assert got.bebr_note is not None and "2026-02-03" in got.bebr_note
    assert "NOT FOUND" in got.bebr_note


def test_bulletin_later_than_origin_never_raises_the_ceiling() -> None:
    # floor 40 a year, BEBR 100 dated 2026: the origin ceiling is the floor alone
    got = _origin(_store(EARLY), 2020, ASOF_LATE)[FIPS]
    assert got.annual == pytest.approx(40.0)
    assert got.binding == "observed"


UNDATED = [{}, {"bebr-projections": None}, {"bebr-projections": "NOT FOUND"}]


@pytest.mark.parametrize("asof", UNDATED)
def test_an_undated_bulletin_is_refused_fail_closed(asof: dict) -> None:
    got = _origin(_store(EARLY), 2020, asof)[FIPS]
    assert got.annual == pytest.approx(40.0)
    assert got.bebr_note is not None and "NOT FOUND" in got.bebr_note


def test_a_bulletin_dated_on_january_1_of_the_origin_is_refused() -> None:
    got = _origin(_store(EARLY), 2020, {"bebr-projections": dt.date(2020, 1, 1)})[FIPS]
    assert got.annual == pytest.approx(40.0)


def test_no_floor_and_no_dated_bulletin_gives_no_ceiling() -> None:
    # window 2015-2019 incomplete and bulletin later: nothing as of t, county left out
    assert _origin(_store({2018: 5, 2019: 5}), 2020, ASOF_LATE) == {}


def test_acs_terms_dated_after_the_origin_are_not_applied() -> None:
    con = _store(EARLY)
    con.execute(
        "CREATE VIEW rents_acs AS SELECT '12001' AS county_fips, 1000 AS b25002_e002, "
        "100 AS b25004_e002, 0 AS b25004_e003, 0 AS b25004_e004, 0 AS b25004_e005, "
        "1100 AS b25002_e001, 100 AS b25002_e003, 0 AS b25004_e008, "
        "10 AS b26001_e001, 1000 AS b01003_e001"
    )
    asof = {"bebr-projections": OLD, "rents-acs": dt.date(2026, 1, 29)}
    got = _origin(con, 2020, asof)[FIPS]
    assert got.vacancy is None and got.gq_share is None
    assert got.bebr_annual == pytest.approx(ANNUAL_BEBR)
    assert got.terms_note is not None and "2026-01-29" in got.terms_note


def test_origin_bases_require_an_origin() -> None:
    con = _store(EARLY)
    with pytest.raises(ValueError, match="origin"):
        ceiling.origin_bases(con, [FIPS], None, ASOF_OLD)  # type: ignore[arg-type]
    con.close()


def _lock(tmp_path: Path, dates: dict[str, str]) -> Path:
    rows = [
        {
            "source": s, "county_fips": None, "url": "https://example.org/x",
            "last_edit_date": d, "rows": 1, "distinct_ids": 1, "sha256": "0" * 64,
            "licence_text": "synthetic", "licence_class": "public-record",
            "fetched_at": "2026-11-22T00:00:00Z",
        }
        for s, d in dates.items()
    ]  # fmt: skip
    path = tmp_path / "data.lock"
    path.write_text(json.dumps({"schema_version": 1, "entries": rows}))
    return path


def test_runs_origin_ceilings_read_the_dates_from_data_lock(tmp_path: Path) -> None:
    lock = _lock(tmp_path, {"bebr-projections": "2026-02-03"})
    got = runs.origin_ceiling_bases(
        None,
        [FIPS],
        2024,
        con=_store({**EARLY, **LATE}),
        lock=lock,  # type: ignore[arg-type]
    )[FIPS]
    assert got.annual == pytest.approx((40 + 4 * 300) / 5)
    old = _lock(tmp_path, {"bebr-projections": "2019-02-01"})
    got = runs.origin_ceiling_bases(
        None,
        [FIPS],
        2020,
        con=_store(EARLY),
        lock=old,  # type: ignore[arg-type]
    )[FIPS]
    assert got.annual == pytest.approx(ANNUAL_BEBR)


def test_runs_origin_ceilings_take_the_latest_date_of_a_source(tmp_path: Path) -> None:
    path = _lock(tmp_path, {"bebr-projections": "2019-02-01"})
    body = json.loads(path.read_text())
    later = dict(body["entries"][0], last_edit_date="2026-02-03")
    body["entries"].append(later)
    path.write_text(json.dumps(body))
    got = runs.origin_ceiling_bases(
        None,
        [FIPS],
        2020,
        con=_store(EARLY),
        lock=path,  # type: ignore[arg-type]
    )[FIPS]
    assert got.annual == pytest.approx(40.0)


def test_a_refused_bulletin_prints_not_found_not_its_value() -> None:
    # checker LOW (V20-backtest): run.log printed the raw identity beside NOT FOUND
    got = _origin(_store({**EARLY, **LATE}), 2024, ASOF_LATE)[FIPS]
    line = got.line()
    assert "BEBR identity NOT FOUND" in line
    assert f"{ANNUAL_BEBR:,.1f}" not in line
    kept = _origin(_store(EARLY), 2020, ASOF_OLD)[FIPS].line()
    assert f"BEBR identity {ANNUAL_BEBR:,.1f}" in kept


def test_a_refused_bulletin_records_no_bebr_value() -> None:
    # V20-overlap hunt: record() never carries a bulletin dated after the origin
    rec = _origin(_store({**EARLY, **LATE}), 2024, ASOF_LATE)[FIPS].record()
    assert rec["bebr_annual"] is None
    assert "NOT FOUND" in rec["bebr_note"]
    kept = _origin(_store(EARLY), 2020, ASOF_OLD)[FIPS].record()
    assert kept["bebr_annual"] == pytest.approx(ANNUAL_BEBR)


def test_refused_acs_terms_say_they_are_taken_as_1() -> None:
    got = _origin(_store(EARLY), 2020, {"bebr-projections": OLD})[FIPS]
    assert got.terms_note is not None and "taken as 1" in got.terms_note
