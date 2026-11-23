"""V20-check (lead model check, 2026-11-22): the demand ceiling is never below
observed permits (D-1.14, 06-DESIGN row D-1.14: "Demand ceiling on the total,
`estimate`, never below observed permits").

Found on run 7b5b4f43 (Alachua, main e63a0f8): read_ceilings returned the BEBR
identity 1,389.2 units per year (layers/bebr-projections fetch.py), so the
five-year ceiling was 6,946.1, below every observed five-year BPS total of the
county in the store (8,266 for 2015-2019 up to 11,648 for 2021-2025). The oracle
(oracle/model.py demand) applies the floor as max(5 x annual, observed five-year
total of years before the origin).

Lead decision 2026-11-22 (the D-1.14 spec): five-year ceiling = max(L x annual,
observed BPS permits over the L full years before the run origin), L the BEBR
projection step read from the file (est_YYYY to the first medium_YYYY), never
hard-coded; a backtest at origin t reads years <= t - 1 only. Synthetic stores.
"""

from __future__ import annotations

import duckdb
import pytest
from b2p import runs

FIPS = "12001"
ANNUAL_BEBR = 100.0


def _store(
    per_year: dict[int, int],
    *,
    est: int | None = 2025,
    medium: int | None = 2030,
    partial: dict[int, int] | None = None,
    unknown: dict[int, int] | None = None,
    period: bool = True,
) -> duckdb.DuckDBPyConnection:
    """A synthetic store: per_year rows from annual files (period 'annual'), partial
    rows from a year-to-date file (period 'year_to_date'); period False leaves the
    column out (a store whose completeness is unknown)."""
    con = duckdb.connect(":memory:")
    cols = ["county_fips VARCHAR"]
    vals: list[object] = [FIPS]
    if est is not None:
        cols.append(f"est_{est} BIGINT")
        vals.append(1)
    if medium is not None:
        cols += [f"medium_{medium} BIGINT", f"medium_{medium + 5} BIGINT"]
        vals += [1, 1]
    cols.append("ceiling_units_per_year DOUBLE")
    vals.append(ANNUAL_BEBR)
    con.execute(f"CREATE TABLE b ({', '.join(cols)})")  # test schema, no input
    marks = ", ".join("?" * len(vals))
    con.execute(f"INSERT INTO b VALUES ({marks})", vals)  # noqa: S608
    con.execute("CREATE VIEW bebr_projections AS SELECT * FROM b")
    con.execute(
        "CREATE TABLE p (year SMALLINT, county_fips VARCHAR, county_name VARCHAR, "
        "structure VARCHAR, bldgs BIGINT, units BIGINT, bldgs_reported BIGINT, "
        "units_reported BIGINT, period VARCHAR)"
    )
    rows = [[y, FIPS, n, n, n, n, "annual"] for y, n in per_year.items()]
    rows += [[y, FIPS, n, n, n, n, "year_to_date"] for y, n in (partial or {}).items()]
    rows += [[y, FIPS, n, n, n, n, None] for y, n in (unknown or {}).items()]
    if rows:  # executemany refuses an empty list (checker LOW, V20-check)
        con.executemany(
            "INSERT INTO p VALUES (?, ?, 'Alachua County', '1-unit', ?, ?, ?, ?, ?)",
            rows,
        )
    view = "SELECT * FROM p" if period else "SELECT * EXCLUDE (period) FROM p"
    con.execute(f"CREATE VIEW permits AS {view}")  # noqa: S608
    return con


def _bases(con: duckdb.DuckDBPyConnection, **kw: object) -> runs.CeilingBasis:
    try:
        return runs.ceiling_bases(None, [FIPS], con=con, **kw)[FIPS]  # type: ignore[arg-type]
    finally:
        con.close()


def test_five_year_ceiling_is_never_below_observed_five_year_permits() -> None:
    con = _store({y: 200 for y in range(2019, 2026)})
    try:
        annual = runs.read_ceilings(None, [FIPS], con=con)  # type: ignore[arg-type]
    finally:
        con.close()
    five_year = 5 * annual[FIPS]
    observed = 5 * 200
    assert five_year >= observed, (
        f"five-year demand ceiling {five_year} is below the observed five-year "
        f"permits {observed} (D-1.14: never below observed permits)"
    )


def test_forward_origin_is_the_year_after_the_latest_permit_year() -> None:
    b = _bases(_store({y: 10 * (y - 2000) for y in range(2015, 2026)}))
    assert b.origin == 2026 and b.step_years == 5 and b.window == (2021, 2025)
    assert b.observed_total == pytest.approx(10 * sum(range(21, 26)))
    assert b.annual == pytest.approx(max(ANNUAL_BEBR, b.observed_total / 5))
    assert b.binding == "observed" and b.bebr_annual == ANNUAL_BEBR


def test_backtest_origin_reads_years_before_it_only() -> None:
    # 2023 onward is huge: an origin-2023 floor must not see it (years <= t - 1)
    per_year = {y: (10_000 if y >= 2023 else 300) for y in range(2015, 2026)}
    b = _bases(_store(per_year), origin=2023)
    assert b.window == (2018, 2022)
    assert b.observed_total == pytest.approx(5 * 300)
    assert b.annual == pytest.approx(300.0) and b.binding == "observed"


def test_bebr_side_binds_when_observed_permits_are_lower() -> None:
    b = _bases(_store({y: 50 for y in range(2015, 2026)}))
    assert b.annual == ANNUAL_BEBR and b.binding == "bebr"
    assert b.observed_total == pytest.approx(250.0) and b.note is None


def test_step_length_is_read_from_the_projection_columns() -> None:
    b = _bases(_store({y: 400 for y in range(2010, 2026)}, est=2020, medium=2030))
    assert b.step_years == 10 and b.window == (2016, 2025)
    assert b.annual == pytest.approx(400.0)


def test_an_incomplete_window_applies_no_floor_and_says_why() -> None:
    per_year = {y: 900 for y in range(2015, 2026) if y != 2023}
    b = _bases(_store(per_year))
    assert b.annual == ANNUAL_BEBR and b.binding == "bebr"
    assert b.observed_total is None and b.note is not None and "2023" in b.note


def test_no_projection_years_applies_no_floor_and_says_why() -> None:
    b = _bases(_store({y: 900 for y in range(2015, 2026)}, est=None, medium=None))
    assert b.annual == ANNUAL_BEBR and b.step_years is None
    assert b.note is not None and "NOT FOUND" in b.note


def test_ceiling_input_hash_covers_the_floor() -> None:
    low = _bases(_store({y: 50 for y in range(2015, 2026)}))
    high = _bases(_store({y: 900 for y in range(2015, 2026)}))
    assert (
        runs.ceiling_input_of({FIPS: low}).sha256
        != runs.ceiling_input_of({FIPS: high}).sha256
    )


# V20-check fix 3 (lead item 2): D-1.14's x (1 - GQ share) / (1 - v) terms. v =
# sum B25004_002..005 / (B25002_002 + sum B25004_002..005) when the store has those
# ACS columns; GQ share from a cited source when present. Neither is in the Alachua
# store today, so the term is 1 with a NOT FOUND stamp (no download).


def test_missing_vacancy_and_gq_sources_keep_the_term_one_with_a_stamp() -> None:
    b = _bases(_store({y: 50 for y in range(2015, 2026)}))
    assert b.bebr_annual == ANNUAL_BEBR
    assert b.terms_note is not None and "NOT FOUND" in b.terms_note
    assert "B25004" in b.terms_note and "group quarters" in b.terms_note


def test_vacancy_columns_in_the_store_divide_by_one_minus_v() -> None:
    con = _store({y: 50 for y in range(2015, 2026)})
    con.execute(
        "CREATE TABLE r (county_fips VARCHAR, b25002_e002 DOUBLE, b25004_e002 DOUBLE, "
        "b25004_e003 DOUBLE, b25004_e004 DOUBLE, b25004_e005 DOUBLE)"
    )
    con.execute("INSERT INTO r VALUES (?, 900, 40, 30, 20, 10)", [FIPS])
    con.execute("CREATE VIEW rents AS SELECT * FROM r")
    b = _bases(con)
    v = 100 / (900 + 100)
    assert b.bebr_annual == pytest.approx(ANNUAL_BEBR / (1 - v))
    assert b.terms_note is not None and "group quarters" in b.terms_note
    assert "B25004" not in b.terms_note


# V20-vac (team lead approval 2026-11-22): the store now has B25002/B25004 and the
# group quarters cells (B26001 GQ population over B01003 total population).


def _rents(con: duckdb.DuckDBPyConnection, *, gq: bool = True, v008: int = 0) -> None:
    con.execute(
        "CREATE TABLE r (county_fips VARCHAR, b25002_e001 DOUBLE, b25002_e002 DOUBLE, "
        "b25002_e003 DOUBLE, b25004_e002 DOUBLE, b25004_e003 DOUBLE, "
        "b25004_e004 DOUBLE, b25004_e005 DOUBLE, b25004_e008 DOUBLE, "
        "b26001_e001 DOUBLE, b01003_e001 DOUBLE)"
    )
    con.execute(
        "INSERT INTO r VALUES (?, 1000, 900, 100, 40, 10, 20, 5, ?, ?, ?)",
        [FIPS, v008, 300 if gq else None, 3000 if gq else None],
    )
    con.execute("CREATE VIEW rents AS SELECT * FROM r")


def test_both_terms_from_the_store_and_no_not_found_stamp() -> None:
    con = _store({y: 50 for y in range(2015, 2026)})
    _rents(con)
    b = _bases(con)
    v = (40 + 10 + 20 + 5) / (900 + 75)
    assert b.bebr_annual == pytest.approx(ANNUAL_BEBR * (1 - 0.1) / (1 - v))
    assert b.terms_note is None
    assert b.vacancy == pytest.approx(v) and b.gq_share == pytest.approx(0.1)


def test_the_d114_vacancy_sensitivities() -> None:
    con = _store({y: 50 for y in range(2015, 2026)})
    _rents(con, v008=30)
    b = _bases(con)
    assert b.vacancy_variants == pytest.approx(
        {
            "base_002_005": 75 / 975,
            "without_003_005": 60 / 960,
            "with_008": 105 / 1005,
            "all_vacant_b25002": 100 / 1000,
        }
    )


def test_a_null_gq_cell_keeps_the_gq_stamp_only() -> None:
    con = _store({y: 50 for y in range(2015, 2026)})
    _rents(con, gq=False)
    b = _bases(con)
    assert b.gq_share is None and b.terms_note is not None
    assert "group quarters" in b.terms_note and "B25004" not in b.terms_note


# V20-vac (checker of V20-check, 2026-11-22): only complete permit years enter the
# origin and the window. permits-bps rows carry period 'annual' (they come from the
# Census BPS annual county files co{YYYY}a.txt); a year with any other row is not
# complete. A store without the column cannot say, so no floor (NOT FOUND).


def test_a_partial_latest_year_never_enters_the_window() -> None:
    # the checker's case: 3 units of 2026 so far must not shift the window
    b = _bases(_store({y: 200 for y in range(2015, 2026)}, partial={2026: 3}))
    assert b.origin == 2026 and b.window == (2021, 2025)
    assert b.observed_total == pytest.approx(1000.0)
    assert 5 * b.annual == pytest.approx(1000.0)


def test_a_store_without_the_period_column_applies_no_floor() -> None:
    b = _bases(_store({y: 200 for y in range(2015, 2026)}, period=False))
    assert b.annual == ANNUAL_BEBR and b.window is None
    assert b.note is not None and "NOT FOUND" in b.note and "complete" in b.note


def test_an_empty_permits_table_applies_no_floor() -> None:
    b = _bases(_store({}))
    assert b.annual == ANNUAL_BEBR and b.note is not None and "NOT FOUND" in b.note


def test_a_null_period_row_makes_its_year_incomplete() -> None:
    # V20-vac checker LOW: bool_and skips NULL, so 2025 annual 500 plus a NULL-period
    # row of 100 must not count as a complete year
    b = _bases(_store({y: 500 for y in range(2015, 2026)}, unknown={2025: 100}))
    assert b.origin == 2025 and b.window == (2020, 2024)
    assert b.observed_total == pytest.approx(2500.0)
