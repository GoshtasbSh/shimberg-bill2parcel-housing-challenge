# These tests check b2p.vintage, the D-1.38 rule that a backtest origin reads only
# inputs that existed before it: later or undated inputs are refused (LaterVintage),
# a missing vintage is never substituted (MissingVintage), and the sample label names
# every later input. Session V11b made them; every date and number here is synthetic.
# The V11b review round added the per-sheet Data Book as-of tests: each sheet is checked
# on its own, so origin 2025 refuses a 2024 sheet dated by a 2025 portal date only.
import datetime as dt
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import vintage
from b2p.vintage import (
    Catalogue,
    LaterVintage,
    MissingVintage,
    SheetAsOf,
    SkippedVintage,
    VintageInput,
    inputs_for_origin,
    later_inputs,
    require_before,
    require_vintage,
    sample_label,
    sheet_inputs,
)

SHA = "a" * 64


def pin(year: int, asof: dt.date | str) -> VintageInput:
    return VintageInput(
        input_id=f"parcels-mapdata-dor-{year}f",
        layer="parcels-mapdata-dor",
        kind="mapdata-pin",
        vintage=f"{year}F",
        roll_year=year,
        file="pin",
        url=f"https://floridarevenue.com/syn/{year}F/alachua_{year}pin.zip",
        bytes=10,
        sha256=SHA,
        asof=asof,
        asof_evidence="synthetic",
        rows=3,
        distinct_ids=3,
    )


def sheet(name: str, asof: dt.date | str, source: str = "data extract line"):
    return SheetAsOf(
        sheet=name, asof=asof, asof_source=source, asof_evidence="synthetic", rows=2
    )


def book(
    year: int, file: str, asof: dt.date | str, sheets: list[SheetAsOf] | None = None
) -> VintageInput:
    sheets = sheets or [sheet("Sheet A", asof), sheet("Sheet B", asof)]
    return VintageInput(
        input_id=f"databook-dor-{year}-{file.replace('_', '-')}",
        layer="databook-dor",
        kind="databook",
        vintage=str(year),
        roll_year=year,
        file=file,
        url=f"https://floridarevenue.com/syn/{year}DataBookFiles/{file}.xls",
        bytes=10,
        sha256=SHA,
        asof=asof,
        asof_evidence="synthetic",
        rows=2 * len(sheets),
        distinct_ids=2 * len(sheets),
        sheets=sheets,
    )


def test_origin_2020_accepts_2019f_and_refuses_2020f_and_2021f() -> None:
    require_vintage(pin(2019, dt.date(2019, 4, 4)), 2020)
    for year in (2020, 2021):
        with pytest.raises(LaterVintage, match=f"parcels-mapdata-dor-{year}f"):
            require_vintage(pin(year, dt.date(year, 4, 4)), 2020)


def test_the_roll_year_rule_holds_even_with_an_early_as_of_date() -> None:
    with pytest.raises(LaterVintage, match="roll year 2020"):
        require_vintage(pin(2020, dt.date(2019, 12, 31)), 2020)


def test_databook_year_2020_is_refused_for_origin_2020() -> None:
    with pytest.raises(LaterVintage):
        require_vintage(book(2020, "just_value", dt.date(2020, 11, 30)), 2020)
    require_vintage(book(2020, "just_value", dt.date(2020, 11, 30)), 2021)


def test_an_as_of_date_on_the_first_of_january_is_already_later() -> None:
    with pytest.raises(LaterVintage):
        require_before("x", dt.date(2020, 1, 1), 2020)
    require_before("x", dt.date(2019, 12, 31), 2020)


@pytest.mark.parametrize("asof", [None, "NOT FOUND"])
def test_an_unknown_as_of_date_is_refused(asof: None | str) -> None:
    with pytest.raises(LaterVintage, match="NOT FOUND"):
        require_before("x", asof, 2030)
    if asof is not None:
        with pytest.raises(LaterVintage, match="NOT FOUND"):
            require_vintage(pin(2010, asof), 2030)


def test_the_label_names_every_later_or_undated_input() -> None:
    used = [
        ("parcels-mapdata-dor-2019f", dt.date(2019, 4, 4)),
        ("zoning-rules", dt.date(2026, 10, 1)),
        ("rents-acs", "NOT FOUND"),
    ]
    assert later_inputs(2020, used) == ["zoning-rules", "rents-acs"]
    assert sample_label(2020, used) == (
        "pseudo-out-of-sample (later inputs: zoning-rules, rents-acs)"
    )
    assert sample_label(2020, used[:1]) == "out-of-sample"


def catalogue(*entries: VintageInput, skipped: list[SkippedVintage] | None = None):
    return Catalogue(inputs=list(entries), skipped=skipped or [])


FILES = ("just_value", "millage_taxes_levied", "new_construction")


def test_inputs_for_origin_picks_the_d138_vintages() -> None:
    pins = catalogue(*(pin(y, dt.date(y, 4, 1)) for y in (2018, 2019, 2020)))
    books = catalogue(
        *(book(y, f, dt.date(y, 11, 30)) for y in (2018, 2019, 2020) for f in FILES)
    )
    got = inputs_for_origin(2020, {"parcels-mapdata-dor": pins, "databook-dor": books})
    assert [v.input_id for v in got] == [
        "parcels-mapdata-dor-2019f",
        "databook-dor-2019-just-value",
        "databook-dor-2019-millage-taxes-levied",
        "databook-dor-2019-new-construction",
    ]


def test_a_missing_vintage_is_never_substituted() -> None:
    skipped = SkippedVintage(
        layer="parcels-mapdata-dor",
        vintage="2014F",
        file="pin",
        reason="over the 100,000,000 byte approval cap",
        url=None,
        bytes=678994212,
    )
    pins = catalogue(pin(2013, dt.date(2013, 4, 1)), skipped=[skipped])
    books = catalogue(*(book(2014, f, dt.date(2014, 12, 31)) for f in FILES))
    with pytest.raises(MissingVintage, match="2014F.*approval cap"):
        inputs_for_origin(2015, {"parcels-mapdata-dor": pins, "databook-dor": books})


def test_a_later_as_of_in_the_d138_vintage_is_refused() -> None:
    pins = catalogue(pin(2019, dt.date(2022, 9, 27)))  # re-exported after the origin
    books = catalogue(*(book(2019, f, dt.date(2019, 11, 30)) for f in FILES))
    with pytest.raises(LaterVintage, match="2022-09-27"):
        inputs_for_origin(2020, {"parcels-mapdata-dor": pins, "databook-dor": books})


def test_the_catalogue_round_trips_through_parquet_metadata(tmp_path: Path) -> None:
    cat = catalogue(
        pin(2019, dt.date(2019, 4, 4)),
        pin(2018, "NOT FOUND"),
        skipped=[
            SkippedVintage(
                layer="parcels-mapdata-dor",
                vintage="2014F",
                file="pin",
                reason="NOT FOUND on the portal",
                url=None,
                bytes=None,
            )
        ],
    )
    schema = vintage.with_catalogue(pa.schema([("x", pa.int8())]), cat)
    path = tmp_path / "co_no=11" / "part.parquet"
    path.parent.mkdir()
    pq.write_table(pa.table({"x": [1]}, schema=schema), path)
    assert vintage.read_catalogue_file(path) == cat
    assert vintage.read_catalogue_file(tmp_path / "missing.parquet") is None


def millage_2024() -> VintageInput:
    """The real 2024 millage case: Taxes Levied has no extract line, so its as-of is
    the portal modified date 2025-09-22; the other sheets say November 2024."""
    nov, portal = dt.date(2024, 11, 30), dt.date(2025, 9, 22)
    return book(
        2024,
        "millage_taxes_levied",
        portal,
        [
            sheet("Millage Rates", nov),
            sheet("Taxes Levied", portal, "portal modified date"),
            sheet("Tax Roll Reconciliation", nov),
        ],
    )


def test_origin_2025_refuses_only_the_2024_taxes_levied_sheet() -> None:
    item = millage_2024()
    sid = "databook-dor-2024-millage-taxes-levied"
    assert later_inputs(2025, sheet_inputs(item)) == [f"{sid}#Taxes Levied"]
    assert sample_label(2025, sheet_inputs(item)) == (
        f"pseudo-out-of-sample (later inputs: {sid}#Taxes Levied)"
    )
    with pytest.raises(LaterVintage, match="#Taxes Levied.*2025-09-22") as err:
        require_vintage(item, 2025)
    assert "#Millage Rates" not in str(err.value)
    assert "#Tax Roll Reconciliation" not in str(err.value)
    pins = catalogue(pin(2024, dt.date(2024, 5, 3)))
    books = catalogue(item, *(book(2024, f, dt.date(2024, 11, 30)) for f in FILES[::2]))
    with pytest.raises(LaterVintage, match="#Taxes Levied"):
        inputs_for_origin(2025, {"parcels-mapdata-dor": pins, "databook-dor": books})
    require_vintage(item, 2026)


def test_a_sheet_with_its_own_line_passes_while_a_portal_dated_one_is_refused() -> None:
    nov, portal = dt.date(2022, 11, 30), dt.date(2023, 8, 3)
    item = book(
        2022,
        "just_value",
        portal,
        [sheet("Just Value All Property Types", nov)]
        + [
            sheet(name, portal, "portal modified date")
            for name in ("All Property", "Real Property", "Personal Property")
        ],
    )
    sid = "databook-dor-2022-just-value"
    assert later_inputs(2023, sheet_inputs(item)) == [
        f"{sid}#All Property",
        f"{sid}#Real Property",
        f"{sid}#Personal Property",
    ]
    with pytest.raises(LaterVintage, match="#All Property") as err:
        require_vintage(item, 2023)
    assert "#Just Value All Property Types" not in str(err.value)
    require_vintage(item, 2024)


def test_a_not_found_sheet_is_refused_for_every_origin() -> None:
    item = book(
        2019,
        "new_construction",
        "NOT FOUND",
        [sheet("A", dt.date(2019, 7, 31)), sheet("B", "NOT FOUND", "NOT FOUND")],
    )
    with pytest.raises(LaterVintage, match="#B.*NOT FOUND"):
        require_vintage(item, 2030)


def test_a_databook_input_without_per_sheet_as_of_is_refused() -> None:
    old = book(2019, "just_value", dt.date(2019, 11, 30)).model_copy(
        update={"sheets": []}
    )
    with pytest.raises(LaterVintage, match="no per-sheet as-of"):
        require_vintage(old, 2020)


@pytest.mark.parametrize(
    ("asof", "match"),
    [(dt.date(2024, 11, 30), "max"), ("NOT FOUND", "max")],
)
def test_the_workbook_as_of_must_be_the_max_over_its_sheets(
    asof: dt.date | str, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        book(
            2024,
            "millage_taxes_levied",
            asof,
            [
                sheet("Millage Rates", dt.date(2024, 11, 30)),
                sheet("Taxes Levied", dt.date(2025, 9, 22), "portal modified date"),
            ],
        )
    with pytest.raises(ValueError, match="NOT FOUND"):
        book(
            2024,
            "millage_taxes_levied",
            dt.date(2024, 11, 30),
            [
                sheet("Millage Rates", dt.date(2024, 11, 30)),
                sheet("Taxes Levied", "NOT FOUND", "NOT FOUND"),
            ],
        )
