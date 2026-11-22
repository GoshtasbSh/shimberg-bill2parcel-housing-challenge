"""V20-check (lead model check, 2026-11-22): the demand ceiling is never below
observed permits (D-1.14, 06-DESIGN row D-1.14: "Demand ceiling on the total,
`estimate`, never below observed permits").

Found on run 7b5b4f43 (Alachua, main e63a0f8): read_ceilings returns the BEBR
identity 1,389.2 units per year (layers/bebr-projections fetch.py), so the
five-year ceiling is 6,946.1, below every observed five-year BPS total of the
county in the store (8,266 for 2015-2019 up to 11,648 for 2021-2025). The
comments at hazard_run._limits and methods.bebr_identity say the floor is "in
annual", but no code applies it. The oracle (oracle/model.py demand) applies it
as max(5 x annual, observed five-year total of years before the origin).

Synthetic store: one county, ceiling 100 per year (500 over five years) and
observed permits of 200 per year (1,000 over any five years). The floor must lift
the five-year ceiling to at least 1,000. The exact floor rule (which five-year
window, the origin year) is the team lead's call; this test only pins the
design's "never below observed permits".
"""

from __future__ import annotations

import duckdb
from b2p import runs

FIPS = "12001"
ANNUAL_BEBR = 100.0
OBSERVED_PER_YEAR = 200
YEARS = range(2019, 2026)


def _store() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE b (county_fips VARCHAR, ceiling_units_per_year DOUBLE)")
    con.execute("INSERT INTO b VALUES (?, ?)", [FIPS, ANNUAL_BEBR])
    con.execute("CREATE VIEW bebr_projections AS SELECT * FROM b")
    con.execute(
        "CREATE TABLE p (year SMALLINT, county_fips VARCHAR, county_name VARCHAR, "
        "structure VARCHAR, bldgs BIGINT, units BIGINT, bldgs_reported BIGINT, "
        "units_reported BIGINT)"
    )
    n = OBSERVED_PER_YEAR
    con.executemany(
        "INSERT INTO p VALUES (?, ?, 'Alachua County', '1-unit', ?, ?, ?, ?)",
        [[y, FIPS, n, n, n, n] for y in YEARS],
    )
    con.execute("CREATE VIEW permits AS SELECT * FROM p")
    return con


def test_five_year_ceiling_is_never_below_observed_five_year_permits() -> None:
    con = _store()
    try:
        annual = runs.read_ceilings(None, [FIPS], con=con)  # type: ignore[arg-type]
    finally:
        con.close()
    five_year = 5 * annual[FIPS]
    observed = 5 * OBSERVED_PER_YEAR
    assert five_year >= observed, (
        f"five-year demand ceiling {five_year} is below the observed five-year "
        f"permits {observed} (D-1.14: never below observed permits)"
    )
