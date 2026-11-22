# These tests check the impact-fee resolver (b2p.fees, D-1.20, ARCH-9): one test per
# option and basis against a hand-computed fee, the stacking of county and city rows,
# the statuses, and that no option without its own housing type gets the sf fee.
# Session V13 made them; every fee row here is synthetic, never a real amount.
import numpy as np
import pyarrow as pa
import pytest
from b2p.fees import FeeContext, FeeRows, fee_context, resolve, sqft_cap, sqft_tiers
from b2p.options import BUILD_OPTIONS, spec

FIPS = "12001"
CITY = "1299991"
TIERS = "Less than 1,000 sf $500; 1,000 to 1,999 sf $800; 2,000 sf or greater $1,100"
# The unit sq ft each option is costed at in these tests (synthetic).
SQFT = {
    o: 600.0 if o == "adu" else 1200.0 + 100.0 * i for i, o in enumerate(BUILD_OPTIONS)
}


def rows(*items: tuple) -> FeeRows:
    """Rows of (applies_in, place, jurisdiction, category, type, status, amount,
    basis, tiers)."""
    names = ("applies_in", "place_geoid", "jurisdiction", "category", "housing_type",
             "status", "amount", "basis", "tiers")  # fmt: skip
    cols = {n: [r[i] for r in items] for i, n in enumerate(names)}
    cols["county_fips"] = [FIPS] * len(items)
    return FeeRows.from_columns(cols)


def ctx(fee_rows: FeeRows, places: list[str | None], **kw: object) -> FeeContext:
    table = pa.table({"county_fips": [FIPS] * len(places), "place_geoid": places})
    return fee_context(table, fee_rows, **kw)  # type: ignore[arg-type]


def by_basis(basis: str) -> FeeRows:
    amount = {"per_unit": 1000.0, "per_sqft": 2.0, "per_erc": 3000.0, "tiered": 0.0}
    tiers = {"per_sqft": "residential cap 4,500 ft2", "tiered": TIERS}.get(basis, "")
    return rows(("unincorporated", None, "Syn County", "parks", "syn", "found",
                 amount[basis], basis, tiers))  # fmt: skip


def hand(basis: str, option: str) -> float:
    """The fee per unit worked by hand from the rows above."""
    sq = SQFT[option]
    if basis == "per_unit":
        return 1000.0
    if basis == "per_sqft":
        return 2.0 * min(sq, 4500.0)
    if basis == "per_erc":
        return 3000.0 * 0.75
    return 500.0 if sq < 1000 else 800.0 if sq < 2000 else 1100.0


@pytest.mark.parametrize("basis", ["per_unit", "per_sqft", "per_erc", "tiered"])
@pytest.mark.parametrize("option", BUILD_OPTIONS)
def test_each_option_and_basis_matches_the_hand_computed_fee(
    option: str, basis: str
) -> None:
    c = ctx(by_basis(basis), ["", ""], erc_per_unit={(option, "parks"): 0.75},
            fee_types={option: "syn"})  # fmt: skip
    got = resolve(c, option, SQFT[option])
    units = np.array([1, 7])
    assert got.complete.all()
    np.testing.assert_array_equal(units * got.per_unit, units * hand(basis, option))
    assert got.missing_texts[got.missing[0]] == ""


def test_per_erc_without_an_ordinance_erc_is_a_missing_part() -> None:
    got = resolve(ctx(by_basis("per_erc"), [""], fee_types={"adu": "syn"}), "adu", 600)
    assert got.per_unit[0] == 0.0 and not got.complete[0]
    assert "ERC per unit NOT FOUND" in got.missing_texts[got.missing[0]]


def test_per_sqft_cap_and_tier_parse() -> None:
    assert sqft_cap("residential cap 4,500 ft2") == 4500.0
    assert sqft_cap("Floor area per unit capped at 4,500 sq ft (Ord.)") == 4500.0
    assert sqft_tiers(TIERS) == [(0.0, 500.0), (1000.0, 800.0), (2000.0, 1100.0)]
    newberry_like = (
        "<1,500 sf $4,507; 1,500 to 2,499 sf $5,068; 2,500 sf and greater $5,722 "
        "(later: $5,008 / $5,631)"
    )
    assert sqft_tiers(newberry_like) == [
        (0.0, 4507.0),
        (1500.0, 5068.0),
        (2500.0, 5722.0),
    ]
    assert sqft_tiers("220 Multi-Family, 1-3 Stories $3,434 per du") is None
    assert (
        sqft_tiers("Less than 1,000 sf $1; 1,200 to 1,999 sf $2; 2,000 sf or more $3")
        is None
    )


def test_tier_by_stories_is_not_found_never_the_row_amount() -> None:
    r = rows(("unincorporated", None, "Syn", "transportation", "syn", "found", 3434.0,
              "tiered", "220 Multi-Family, 1-3 Stories $3,434 per du"))  # fmt: skip
    got = resolve(ctx(r, [""], fee_types={"duplex": "syn"}), "duplex", 1000.0)
    assert got.per_unit[0] == 0.0 and not got.complete[0]


def test_no_non_sf_option_receives_a_copied_sf_fee() -> None:
    r = rows(
        ("unincorporated", None, "Syn", "parks", "sf", "found", 9999.0, "per_unit", "")
    )
    c = ctx(r, ["", ""])
    for option in BUILD_OPTIONS:
        if option == "single_family_detached":  # V11e WP2b: the sf house itself
            continue
        assert spec(option).fee_housing_type != "sf"
        got = resolve(c, option, SQFT[option])
        assert (got.per_unit == 0.0).all(), option
        assert not got.complete.any(), option
        text = got.missing_texts[got.missing[0]]
        assert "Syn parks" in text, (option, text)


def test_none_levied_is_zero_and_complete() -> None:
    r = rows(
        ("city", CITY, "Syn City", "all", "syn", "none_levied", 0.0, "per_unit", "")
    )
    got = resolve(ctx(r, [CITY], fee_types={"duplex": "syn"}), "duplex", 1000.0)
    assert got.per_unit[0] == 0.0 and got.complete[0]


def test_not_found_is_listed_missing_and_found_parts_still_sum() -> None:
    r = rows(
        (
            "countywide",
            None,
            "Syn School",
            "school",
            "syn",
            "not_found",
            None,
            None,
            "",
        ),
        (
            "unincorporated",
            None,
            "Syn County",
            "parks",
            "syn",
            "found",
            400.0,
            "per_unit",
            "",
        ),
    )
    got = resolve(ctx(r, [""], fee_types={"duplex": "syn"}), "duplex", 1000.0)
    assert got.per_unit[0] == 400.0 and not got.complete[0]
    assert got.missing_texts[got.missing[0]] == "Syn School school: not_found"


def test_stacking_countywide_plus_unincorporated_versus_city() -> None:
    r = rows(
        (
            "countywide",
            None,
            "Syn School",
            "school",
            "syn",
            "found",
            1000.0,
            "per_unit",
            "",
        ),
        (
            "unincorporated",
            None,
            "Syn County",
            "parks",
            "syn",
            "found",
            500.0,
            "per_unit",
            "",
        ),
        ("city", CITY, "Syn City", "parks", "syn", "found", 200.0, "per_unit", ""),
        (
            "city",
            "1299992",
            "Other City",
            "parks",
            "syn",
            "found",
            70.0,
            "per_unit",
            "",
        ),
    )
    c = ctx(r, ["", CITY, "1299993", None], fee_types={"duplex": "syn"})
    got = resolve(c, "duplex", 1000.0)
    np.testing.assert_array_equal(got.per_unit, [1500.0, 1200.0, 1000.0, 0.0])
    np.testing.assert_array_equal(got.complete, [True, True, False, False])
    assert got.missing_texts[got.missing[2]] == "city impact fees not researched"
    assert "no place code" in got.missing_texts[got.missing[3]]


def test_water_and_sewer_are_utility_charges_never_in_the_impact_fee_sum() -> None:
    r = rows(
        (
            "unincorporated",
            None,
            "Syn County",
            "parks",
            "syn",
            "found",
            500.0,
            "per_unit",
            "",
        ),
        (
            "unincorporated",
            None,
            "Syn Utility",
            "water",
            "syn",
            "found",
            1300.0,
            "per_erc",
            "",
        ),
    )
    c = ctx(
        r, [""], erc_per_unit={("duplex", "water"): 1.0}, fee_types={"duplex": "syn"}
    )
    got = resolve(c, "duplex", 1000.0)
    assert got.per_unit[0] == 500.0 and got.complete[0]
    assert got.utility_per_unit[0] == 1300.0 and got.utility_complete[0]
    parks = ("unincorporated", None, "Syn County", "parks", "syn", "found", 500.0,
             "per_unit", "")  # fmt: skip
    none = resolve(ctx(rows(parks), [""], fee_types={"duplex": "syn"}), "duplex", 1e3)
    assert none.complete[0] and not none.utility_complete[0]


def test_no_rows_or_no_data_is_missing_not_zero_complete() -> None:
    got = resolve(ctx(rows(), [""]), "adu", 600.0)
    assert not got.complete[0] and got.per_unit[0] == 0.0
    none = resolve(ctx(None, [""]), "adu", 600.0)  # type: ignore[arg-type]
    assert not none.complete[0]


def test_adu_size_per_parcel_picks_its_own_tier() -> None:
    c = ctx(by_basis("tiered"), ["", "", ""], fee_types={"adu": "syn"})
    got = resolve(c, "adu", np.array([600.0, 1500.0, 2400.0]))
    np.testing.assert_array_equal(got.per_unit, [500.0, 800.0, 1100.0])


def test_no_50000_fee_lives_outside_the_benchmark_5_rules_file() -> None:
    # D-1.20 NaN-fee test: the handbook $50,000 exists only in benchmark 5
    # (rules/fees-benchmark.yaml); engine, API, app, assumptions and rules hold no
    # other 50000 or 50_000 number.
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    pattern = re.compile(r"(?<![\d,._])50_?000(?:\.0+)?(?![\d,_])")
    allowed = root / "rules" / "fees-benchmark.yaml"
    hits = []
    for top in (
        "engine/b2p",
        "api/b2p_api",
        "app/src",
        "assumptions",
        "rules",
        "states",
    ):
        for path in sorted((root / top).rglob("*")):
            if path == allowed or not path.is_file() or "node_modules" in path.parts:
                continue
            if path.suffix not in {
                ".py",
                ".yaml",
                ".yml",
                ".sql",
                ".ts",
                ".tsx",
                ".json",
            }:
                continue
            for n, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                if pattern.search(line):
                    hits.append(f"{path.relative_to(root)}:{n}")
    assert hits == []
    assert pattern.search(allowed.read_text())


def test_a_parcel_with_no_unit_size_gets_a_missing_size_part_not_zero() -> None:
    c = ctx(by_basis("per_sqft"), ["", ""], fee_types={"adu": "syn"})
    got = resolve(c, "adu", np.array([600.0, np.nan]))
    assert got.per_unit[0] == 1200.0 and got.complete[0]
    assert not got.complete[1] and got.per_unit[1] == 0.0
    assert "unit sq ft NOT FOUND" in got.missing_texts[got.missing[1]]


def test_the_detached_house_takes_the_sf_fee() -> None:
    # V11e WP2b: single_family_detached is the layer's sf housing type.
    r = rows(
        ("unincorporated", None, "Syn", "parks", "sf", "found", 9999.0, "per_unit", "")
    )
    got = resolve(ctx(r, ["", ""]), "single_family_detached", 1969.0)
    assert (got.per_unit == 9999.0).all() and got.complete.all()
