# These tests check the Session V15 additions to b2p.vintage: the catalogue footer
# leaves out defaulted fields, the labelled path returns accepted inputs plus the
# sample label (team lead option b), and only the Data Book sheets an origin reads are
# checked (lead option i). Session V15 made them; every date and number is synthetic.
import datetime as dt
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import vintage
from b2p.vintage import (
    SHEETS_READ,
    Catalogue,
    LaterVintage,
    MissingVintage,
    SheetAsOf,
    VintageInput,
    inputs_for_origin,
    inputs_with_label,
    read_sheet_inputs,
)

SHA = "a" * 64
FILES = ("just_value", "millage_taxes_levied", "new_construction")
NOV = "Just Value All Property Types"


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


def sheet(name: str, asof: dt.date | str) -> SheetAsOf:
    source = "NOT FOUND" if asof == "NOT FOUND" else "data extract line"
    return SheetAsOf(
        sheet=name, asof=asof, asof_source=source, asof_evidence="synthetic", rows=1
    )


def book(year: int, file: str, dates: dict[str, dt.date | str]) -> VintageInput:
    sheets = [sheet(n, d) for n, d in dates.items()]
    known = [d for d in dates.values() if isinstance(d, dt.date)]
    asof: dt.date | str = max(known) if len(known) == len(sheets) else "NOT FOUND"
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
        rows=len(sheets),
        distinct_ids=len(sheets),
        sheets=sheets,
    )


def clean(year: int, file: str, when: dt.date) -> VintageInput:
    """A workbook whose read sheet and one unread sheet carry the same date."""
    return book(year, file, {SHEETS_READ[file][0]: when, "Other Sheet": when})


def cats(*items: VintageInput) -> dict[str, Catalogue]:
    pins = [i for i in items if i.kind == "mapdata-pin"]
    books = [i for i in items if i.kind == "databook"]
    return {
        "parcels-mapdata-dor": Catalogue(inputs=pins, skipped=[]),
        "databook-dor": Catalogue(inputs=books, skipped=[]),
    }


def origin_2024(millage_rates: dt.date | str) -> dict[str, Catalogue]:
    nov = dt.date(2023, 11, 30)
    return cats(
        pin(2023, dt.date(2023, 5, 1)),
        clean(2023, "just_value", nov),
        book(
            2023,
            "millage_taxes_levied",
            {"Millage Rates": millage_rates, "Tax Roll Reconciliation": nov},
        ),
        clean(2023, "new_construction", dt.date(2023, 7, 31)),
    )


# A1: the footer leaves out defaulted fields.


def test_a_catalogue_footer_leaves_out_defaulted_fields() -> None:
    cat = Catalogue(inputs=[pin(2019, dt.date(2019, 4, 4))], skipped=[])
    schema = vintage.with_catalogue(pa.schema([("x", pa.int8())]), cat)
    body = json.loads(schema.metadata[vintage.METADATA_KEY])
    entry = body["inputs"][0]
    for name in ("sheets", "details", "portal_modified", "http_last_modified"):
        assert name not in entry
    assert entry["input_id"] == "parcels-mapdata-dor-2019f"


def test_a_footer_with_and_without_defaulted_fields_reads_back_equal(
    tmp_path: Path,
) -> None:
    """Old footers (every field written) and new ones (defaults left out) both
    validate to the same catalogue, so a new defaulted field never changes old bytes."""
    cat = Catalogue(inputs=[pin(2019, dt.date(2019, 4, 4))], skipped=[])
    old = json.dumps(cat.model_dump(mode="json"), sort_keys=True)
    for i, body in enumerate((old, None)):
        schema = vintage.with_catalogue(pa.schema([("x", pa.int8())]), cat)
        if body is not None:
            schema = schema.with_metadata({vintage.METADATA_KEY: body})
        path = tmp_path / f"p{i}" / "part.parquet"
        path.parent.mkdir()
        pq.write_table(pa.table({"x": [1]}, schema=schema), path)
        assert vintage.read_catalogue_file(path) == cat


def test_the_footer_bytes_do_not_depend_on_a_default_valued_field() -> None:
    cat = Catalogue(inputs=[pin(2019, dt.date(2019, 4, 4))], skipped=[])
    body = vintage.catalogue_json(cat)
    lean = cat.model_dump(mode="json")
    for entry in lean["inputs"]:
        for name in ("sheets", "details", "portal_modified", "http_last_modified",
                     "support"):  # V20: support files, empty by default  # fmt: skip
            entry.pop(name)
    assert body == json.dumps(lean, sort_keys=True)


# B1: the labelled path.


def test_origin_2024_reads_the_march_2024_millage_workbook_labelled() -> None:
    got = inputs_with_label(2024, origin_2024(dt.date(2024, 3, 31)))
    assert [v.input_id for v in got.inputs] == [
        "parcels-mapdata-dor-2023f",
        "databook-dor-2023-just-value",
        "databook-dor-2023-millage-taxes-levied",
        "databook-dor-2023-new-construction",
    ]
    sid = "databook-dor-2023-millage-taxes-levied#Millage Rates"
    assert got.later == [sid]
    assert got.label == f"pseudo-out-of-sample (later inputs: {sid})"
    asof = dict(got.checked)
    assert asof[sid] == dt.date(2024, 3, 31)
    assert asof["parcels-mapdata-dor-2023f"] == dt.date(2023, 5, 1)


def test_the_strict_path_still_raises_for_the_same_origin() -> None:
    with pytest.raises(LaterVintage, match="Millage Rates"):
        inputs_for_origin(2024, origin_2024(dt.date(2024, 3, 31)), scope="read")


def test_a_clean_origin_is_out_of_sample_on_both_paths() -> None:
    catalogues = origin_2024(dt.date(2023, 11, 30))
    assert inputs_with_label(2024, catalogues).label == "out-of-sample"
    assert len(inputs_for_origin(2024, catalogues, scope="read")) == 4


def test_the_labelled_path_still_raises_on_a_missing_vintage() -> None:
    catalogues = origin_2024(dt.date(2023, 11, 30))
    catalogues["parcels-mapdata-dor"] = Catalogue(inputs=[], skipped=[])
    with pytest.raises(MissingVintage, match="2023F"):
        inputs_with_label(2024, catalogues)


def test_the_labelled_path_still_raises_on_a_later_roll_year() -> None:
    catalogues = origin_2024(dt.date(2023, 11, 30))
    late = pin(2024, dt.date(2023, 5, 1)).model_copy(update={"vintage": "2023F"})
    catalogues["parcels-mapdata-dor"] = Catalogue(inputs=[late], skipped=[])
    with pytest.raises(LaterVintage, match="roll year 2024"):
        inputs_with_label(2024, catalogues)


def test_extra_inputs_join_the_label() -> None:
    got = inputs_with_label(
        2024,
        origin_2024(dt.date(2023, 11, 30)),
        extra=[("acs-2018-2022", dt.date(2023, 12, 7)), ("bps-2023", "NOT FOUND")],
    )
    assert got.later == ["bps-2023"]
    assert got.label == "pseudo-out-of-sample (later inputs: bps-2023)"


# B2: only the sheets an origin reads.


def test_an_unread_later_sheet_does_not_label_the_origin() -> None:
    """The 2024 Taxes Levied case: a portal-dated sheet the builder does not read."""
    nov = dt.date(2024, 11, 30)
    item = book(
        2024,
        "millage_taxes_levied",
        {"Millage Rates": nov, "Taxes Levied": dt.date(2025, 9, 22)},
    )
    assert read_sheet_inputs(item) == [
        ("databook-dor-2024-millage-taxes-levied#Millage Rates", nov)
    ]
    catalogues = cats(
        pin(2024, dt.date(2024, 5, 3)),
        clean(2024, "just_value", nov),
        item,
        clean(2024, "new_construction", dt.date(2024, 7, 31)),
    )
    assert inputs_with_label(2025, catalogues).label == "out-of-sample"
    with pytest.raises(LaterVintage, match="Taxes Levied"):
        inputs_for_origin(2025, catalogues)  # the all-sheet default is unchanged


def test_a_blank_read_sheet_never_borrows_another_sheet_line() -> None:
    item = book(
        2022,
        "just_value",
        {NOV: "NOT FOUND", "Centrally Assessed": dt.date(2022, 11, 30)},
    )
    assert read_sheet_inputs(item) == [
        (f"databook-dor-2022-just-value#{NOV}", "NOT FOUND")
    ]
    catalogues = cats(
        pin(2022, dt.date(2022, 5, 1)),
        item,
        clean(2022, "millage_taxes_levied", dt.date(2022, 11, 30)),
        clean(2022, "new_construction", dt.date(2022, 7, 31)),
    )
    got = inputs_with_label(2023, catalogues)
    assert got.later == [f"databook-dor-2022-just-value#{NOV}"]


def test_a_read_sheet_absent_from_the_catalogue_is_not_found() -> None:
    item = book(2022, "new_construction", {"Some Other Sheet": dt.date(2022, 7, 31)})
    sid = "databook-dor-2022-new-construction#Just Value New Construction"
    assert read_sheet_inputs(item) == [(sid, "NOT FOUND")]


def test_the_read_sheets_are_the_documented_ones() -> None:
    assert SHEETS_READ == {
        "just_value": ("Just Value All Property Types",),
        "millage_taxes_levied": ("Millage Rates",),
        "new_construction": ("Just Value New Construction",),
    }


# C6: a planted later input.


def test_a_planted_later_pin_makes_strict_raise_and_labelled_name_it() -> None:
    catalogues = origin_2024(dt.date(2023, 11, 30))
    planted = pin(2023, dt.date(2024, 2, 1))  # re-exported after the origin
    catalogues["parcels-mapdata-dor"] = Catalogue(inputs=[planted], skipped=[])
    with pytest.raises(LaterVintage, match="2024-02-01"):
        inputs_for_origin(2024, catalogues, scope="read")
    got = inputs_with_label(2024, catalogues)
    assert got.later == ["parcels-mapdata-dor-2023f"]
    assert "parcels-mapdata-dor-2023f" in got.label


# Round 2 (lead gate, D-1.8): a missing pre-registered input makes the origin
# pseudo-out-of-sample, named apart from the later-dated inputs.


def test_a_missing_input_alone_labels_the_origin_pseudo() -> None:
    got = inputs_with_label(
        2024, origin_2024(dt.date(2023, 11, 30)), missing=["h15-prime", "nfip-policies"]
    )
    assert got.later == []
    assert got.missing == ["h15-prime", "nfip-policies"]
    assert got.label == (
        "pseudo-out-of-sample (missing inputs: h15-prime, nfip-policies)"
    )


def test_later_and_missing_inputs_are_named_apart() -> None:
    sid = "databook-dor-2023-millage-taxes-levied#Millage Rates"
    got = inputs_with_label(
        2024, origin_2024(dt.date(2024, 3, 31)), missing=["h15-prime"]
    )
    assert got.label == (
        f"pseudo-out-of-sample (later inputs: {sid}; missing inputs: h15-prime)"
    )


def test_sample_label_without_missing_inputs_is_unchanged() -> None:
    assert vintage.sample_label(2024, [("a", dt.date(2023, 1, 1))]) == "out-of-sample"
    assert vintage.sample_label(2024, [], missing=["x"]) == (
        "pseudo-out-of-sample (missing inputs: x)"
    )


def test_a_duplicated_census_entry_raises() -> None:
    acs = VintageInput(
        input_id="census-vintages-acs5-b25031-2022", layer="census-vintages",
        kind="acs-county-line", vintage="2022", roll_year=2022, file="acs5-b25031",
        url="https://www2.census.gov/syn", bytes=1, sha256=SHA,
        asof=dt.date(2023, 12, 7), asof_evidence="synthetic", rows=1, distinct_ids=1,
    )  # fmt: skip
    twice = {"census-vintages": Catalogue(inputs=[acs, acs], skipped=[])}
    with pytest.raises(vintage.DuplicateVintage, match="acs5-b25031 2022"):
        vintage.census_for_origin(2024, twice)


def test_the_census_bps_input_is_the_11_month_file_of_t_minus_1() -> None:
    for origin in (2023, 2024, 2025):
        files = vintage.census_files(origin)
        assert ("bps-11month", 1) in files
        assert not [f for f, _ in files if f == "bps-annual"]


def test_origins_2020_to_2022_use_the_annual_bps_file_of_t_minus_1() -> None:
    # Round 3 (team lead 2026-11-09, STATUS "V15 BPS 2020-2022"): the 11-month files
    # of 2019 to 2021 have no Alachua line, so these origins read the annual file.
    assert sorted(vintage.ANNUAL_BPS_ORIGINS) == [2020, 2021, 2022]
    for origin in (2020, 2021, 2022):
        files = vintage.census_files(origin)
        assert ("bps-annual", 1) in files
        assert not [f for f, _ in files if f == "bps-11month"]
        assert ("acs5-b25031", 2) in files and ("acs5-b25111", 2) in files


def test_the_annual_bps_file_is_found_for_2021_and_labels_it_later() -> None:
    annual = VintageInput(
        input_id="census-vintages-bps-annual-2020", layer="census-vintages",
        kind="bps-annual", vintage="2020", roll_year=2020, file="bps-annual",
        url="https://www2.census.gov/syn", bytes=1, sha256=SHA,
        asof=dt.date(2021, 5, 4), asof_evidence="synthetic", rows=1, distinct_ids=1,
    )  # fmt: skip
    cats = {"census-vintages": Catalogue(inputs=[annual], skipped=[])}
    found, missing = vintage.census_for_origin(2021, cats)
    assert found == [annual]
    assert [m for m, _ in missing] == [
        "census-vintages acs5-b25031 2019",
        "census-vintages acs5-b25111 2019",
    ]
    found, missing = vintage.census_for_origin(2024, cats)
    assert found == [] and "census-vintages bps-11month 2023" in dict(missing)
