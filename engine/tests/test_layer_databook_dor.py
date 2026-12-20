# These tests check the databook-dor layer (06-DESIGN D-1.38): the Alachua row of every
# County sheet of the three Data Book workbooks per year, as tidy rows keyed by (year,
# co_no, measure) with the source cell, one data.lock row per workbook dated by its
# own "Data Extract" line, and NOT FOUND for a missing workbook or extract line.
# Session V11b made them; a fake DOR portal on 127.0.0.1 serves synthetic xls and xlsx.
# The V11b review round made the as-of per sheet: a sheet with no line (or one whose
# month does not parse) takes the portal listing's modified date, else NOT FOUND, and
# the workbook's data.lock date is the max over its sheets.
import datetime as dt
import hashlib
import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import yaml
from b2p.datalock import layer_dir, lock_path, read_lock, verify_lock
from b2p.manifests import classify_licence
from b2p.registry import fetch_layer
from b2p.vintage import LaterVintage, read_catalogue_file, require_vintage
from synth import REAL_LAYERS, local_server
from synth_nal import Portal
from synth_vintage import DATABOOK, SYN_XLS, databook_xlsx, portal

ID = "databook-dor"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data, layers = tmp_path / "data", tmp_path / "layers"
    data.mkdir()
    shutil.copytree(REAL_LAYERS / ID, layers / ID)
    entry = {"id": ID, "name": "x", "consumer_steps": []}
    (layers / "index.yaml").write_text(yaml.safe_dump({"layers": [entry]}), "utf-8")
    monkeypatch.setenv("B2P_DATA_DIR", str(data))
    monkeypatch.setenv("B2P_LAYERS_DIR", str(layers))
    monkeypatch.setenv("B2P_DATABOOK_YEARS", "2019,2020")
    return data


FILES = {
    "2019DataBookFiles/just_value.xls": SYN_XLS,
    "2019DataBookFiles/Just_Assessed_Taxable_Databook_2019F.pdf": b"%PDF not read",
    "2019DataBookFiles/millage_taxes_levied.xlsx": databook_xlsx(
        2019, "millage_taxes_levied"
    ),
    "2019DataBookFiles/10 new_construction_1997_2019.xlsx": databook_xlsx(
        2019, "new_construction", extract="no date here"
    ),
    "2020DataBookFiles/just_value.xlsx": databook_xlsx(2020, "just_value"),
    "2020DataBookFiles/millage_taxes_levied.xlsx": databook_xlsx(
        2020, "millage_taxes_levied"
    ),
}


def test_the_licence_is_the_reviewed_nal_dor_text() -> None:
    def licence(layer: str) -> str:
        text = (REAL_LAYERS / layer / "manifest.yaml").read_text("utf-8")
        return str(yaml.safe_load(text)["license"])

    assert licence(ID) == licence("nal-dor")
    assert classify_licence(licence(ID)) == "public-record"


def test_alachua_rows_only_with_cells_and_one_lock_row_per_workbook(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with local_server(portal(DATABOOK, FILES), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
    rows = {r.source: r for r in read_lock(lock_path()).entries}
    assert sorted(rows) == [
        ID,
        f"{ID}-2019-just-value",
        f"{ID}-2019-millage-taxes-levied",
        f"{ID}-2019-new-construction",
        f"{ID}-2020-just-value",
        f"{ID}-2020-millage-taxes-levied",
    ]
    jv = rows[f"{ID}-2019-just-value"]
    # "Novmeber 2019" (month end) on one sheet; Taxes Levied has no line, so it takes
    # the listed portal date 2022-09-27 and the workbook date is the later of the two
    assert jv.last_edit_date == dt.date(2022, 9, 27)
    assert jv.sha256 == hashlib.sha256(SYN_XLS).hexdigest()
    assert str(jv.url).endswith("/2019DataBookFiles/just_value.xls")
    nc = rows[f"{ID}-2019-new-construction"]  # "no date here" is no extract line
    assert nc.last_edit_date == dt.date(2022, 9, 27)
    assert rows[f"{ID}-2020-just-value"].last_edit_date == dt.date(2020, 11, 30)
    part = layer_dir(ID, env) / "co_no=11" / "part.parquet"
    table = pq.read_table(part).to_pylist()
    xls = {r["measure"]: r for r in table if r["data_year"] == 2019}
    total = xls["just_value | Just Value All Property Types | 2019 Total Just Value"]
    assert (total["value"], total["source_cell"], total["co_no"]) == (1500.0, "D5", 11)
    assert (total["as_of"], total["as_of_source"]) == (
        dt.date(2019, 11, 30),
        "data extract line",
    )
    status = xls["just_value | Just Value All Property Types | Status"]
    assert (status["value"], status["value_text"]) == (None, "R-NVAB")
    mstu = xls["just_value | Taxes Levied | MSTU"]
    assert (mstu["value"], mstu["value_text"]) == (None, None)  # blank kept as null
    assert (mstu["as_of"], mstu["as_of_source"]) == (
        dt.date(2022, 9, 27),
        "portal modified date",
    )
    assert all(r["value"] not in (10.0, 20.0, 1010.0, 7.0, 6.0) for r in table)
    groups = {r["measure"] for r in table if r["file"] == "millage_taxes_levied"}
    assert "millage_taxes_levied | Millage Rates | MSTU" in groups  # not repeated
    assert "millage_taxes_levied | Millage Rates | County-Wide Levies / Operating" in (
        groups
    )
    assert (
        "millage_taxes_levied | Millage Rates | Less Than County-Wide Levies / "
        "Operating"
    ) in groups
    keys = [(r["data_year"], r["co_no"], r["measure"]) for r in table]
    assert len(keys) == len(set(keys))
    cat = read_catalogue_file(part)
    assert cat is not None
    assert {(s.vintage, s.file) for s in cat.skipped} == {("2020", "new_construction")}
    assert all("NOT FOUND" in s.reason for s in cat.skipped)
    assert verify_lock(lock_path(), env) == []
    assert not list((env / "tmp").rglob("*.xls*"))


def test_two_workbooks_for_one_file_stop_the_fetch(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    twice = FILES | {"2019DataBookFiles/just_value 2019 copy.xlsx": b"x"}
    with local_server(portal(DATABOOK, twice), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        with pytest.raises(ValueError, match="2 workbooks"):
            fetch_layer(ID, [11])
    assert not lock_path().exists()


NOV22, NOV24 = "Data Extract: November 2022", "Data Extract: November 2024"
REAL_CASES = {
    "2022DataBookFiles/just_value.xlsx": databook_xlsx(
        2022,
        "just_value",
        sheets={
            "Just Value All Property Types": NOV22,
            "All Property Just Value": None,
            "Real Property Just Value": None,
            "Personal Property Just Value": None,
        },
    ),
    "2022DataBookFiles/millage_taxes_levied.xlsx": databook_xlsx(
        2022,
        "millage_taxes_levied",
        sheets={"Millage Rates": "Data Extract: Smarch 2022"},
    ),
    "2022DataBookFiles/new_construction.xlsx": databook_xlsx(
        2022, "new_construction", sheets={"Just Value New Construction": None}
    ),
    "2024DataBookFiles/millage_taxes_levied.xlsx": databook_xlsx(
        2024,
        "millage_taxes_levied",
        sheets={"Millage Rates": NOV24, "Taxes Levied": None},
    ),
}
MODIFIED = {
    "2022DataBookFiles/just_value.xlsx": "2023-08-03T18:48:16Z",
    "2022DataBookFiles/millage_taxes_levied.xlsx": "2023-08-03T18:48:16Z",
    "2022DataBookFiles/new_construction.xlsx": "",  # no portal date listed
    "2024DataBookFiles/millage_taxes_levied.xlsx": "2025-09-22T16:15:13Z",
}


def test_each_sheet_has_its_own_as_of_and_origin_checks_are_per_sheet(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATABOOK_YEARS", "2022,2024")
    with local_server(portal(DATABOOK, REAL_CASES, modified=MODIFIED), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11])
    part = layer_dir(ID, env) / "co_no=11" / "part.parquet"
    table = pq.read_table(part).to_pylist()
    got = {(r["data_year"], r["file"], r["sheet"]): (r["as_of"], r["as_of_source"])
           for r in table}  # fmt: skip
    portal22, portal24 = dt.date(2023, 8, 3), dt.date(2025, 9, 22)
    assert got == {
        (2022, "just_value", "Just Value All Property Types"): (
            dt.date(2022, 11, 30), "data extract line"
        ),
        (2022, "just_value", "All Property Just Value"): (
            portal22, "portal modified date"
        ),
        (2022, "just_value", "Real Property Just Value"): (
            portal22, "portal modified date"
        ),
        (2022, "just_value", "Personal Property Just Value"): (
            portal22, "portal modified date"
        ),
        (2022, "millage_taxes_levied", "Millage Rates"): (
            portal22, "portal modified date"
        ),  # "Smarch" does not parse: no line
        (2022, "new_construction", "Just Value New Construction"): (
            None, "NOT FOUND"
        ),  # no line and no portal date: kept, marked NOT FOUND
        (2024, "millage_taxes_levied", "Millage Rates"): (
            dt.date(2024, 11, 30), "data extract line"
        ),
        (2024, "millage_taxes_levied", "Taxes Levied"): (
            portal24, "portal modified date"
        ),
    }  # fmt: skip
    cat = read_catalogue_file(part)
    assert cat is not None
    items = {v.input_id: v for v in cat.inputs}
    smarch = items[f"{ID}-2022-millage-taxes-levied"].sheets[0]
    assert "'Data Extract: Smarch 2022'" in smarch.asof_evidence
    assert "_api/web/GetFolderByServerRelativeUrl" in smarch.asof_evidence
    assert smarch.asof_evidence.startswith("https://floridarevenue.com/")
    assert "TimeLastModified 2023-08-03T18:48:16Z" in smarch.asof_evidence
    mill = items[f"{ID}-2024-millage-taxes-levied"]
    with pytest.raises(LaterVintage, match="#Taxes Levied") as err:
        require_vintage(mill, 2025)
    assert "#Millage Rates" not in str(err.value)
    with pytest.raises(LaterVintage, match="#All Property Just Value"):
        require_vintage(items[f"{ID}-2022-just-value"], 2023)
    with pytest.raises(LaterVintage, match="NOT FOUND"):
        require_vintage(items[f"{ID}-2022-new-construction"], 2030)
    rows = {r.source: r for r in read_lock(lock_path()).entries}
    assert rows[f"{ID}-2024-millage-taxes-levied"].last_edit_date == portal24
    assert rows[f"{ID}-2022-just-value"].last_edit_date == portal22
    assert rows[f"{ID}-2022-new-construction"].last_edit_date == "NOT FOUND"
    assert verify_lock(lock_path(), env) == []


# --- Step 2 session A (team lead 2026-11-28): any county on the statewide server ---


def test_county_names_match_across_spellings() -> None:
    from b2p.registry import fetch_function

    g = fetch_function(ID, REAL_LAYERS).__globals__
    key = g["name_key"]
    assert key("St. Johns") == key("Saint Johns") == key("ST JOHNS") == "stjohns"
    assert key("De Soto") == key("DeSoto") == "desoto"
    assert key("Miami-Dade") == "miamidade"
    assert g["_ALIASES"]["miamidade"] == ("miamidade", "dade")


def test_each_county_row_goes_to_its_own_partition(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("B2P_DATABOOK_YEARS", "2020")
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    with local_server(portal(DATABOOK, FILES), Portal) as base:
        monkeypatch.setenv("B2P_DOR_PORTAL_URL", base)
        fetch_layer(ID, [11, 12])
    folder = layer_dir(ID, env)
    a = pq.read_table(folder / "co_no=11" / "part.parquet").to_pylist()
    b = pq.read_table(folder / "co_no=12" / "part.parquet").to_pylist()
    assert {r["co_no"] for r in a} == {11} and {r["co_no"] for r in b} == {12}
    jv = "just_value | Just Value All Property Types | 2020 Total Just Value"
    assert next(r["value"] for r in a if r["measure"] == jv) == 2120.0
    baker = next(r for r in b if r["measure"] == jv)
    assert (baker["value"], baker["source_cell"]) == (7.0, "C6")
    rows = read_lock(lock_path()).entries
    assert {r.county_fips for r in rows if r.source == f"{ID}-2020-just-value"} == {
        "12001",
        "12003",
    }
    assert verify_lock(lock_path(), env) == []


def test_footnote_marks_after_county_names_match_without_false_rows() -> None:
    # Statewide fix 2026-12-20: every real millage sheet of 2014 to 2024 writes
    # "Orange1" and "Osceola1" (Tax Roll Reconciliation "Orange2", "Osceola2") with a
    # footnote on Reedy Creek, so the statewide fetch found 0 Orange rows and stopped.
    from b2p.registry import fetch_function

    tidy = fetch_function(ID, REAL_LAYERS).__globals__["_tidy"]
    rows: list[list[object]] = [
        ["Millage Rates"],
        ["2014 Report"],
        ["", "County-Wide Levies"],
        ["County", "School"],
        ["Alachua", 7.5],
        ["Orange1", 7.25],
        ["Osceola2", 7.0],
        ["*St. Johns ", 6.5],
        ["Statewide", 7.1],
        ["Total", 7.2],
        ["1Data does not include Reedy Creek Improvement District.", None],
        ["Orange Park", 1.0],  # a city line never matches the county
        ["Data Extract: December 2014", None],
    ]
    got = tidy({"Millage Rates": rows}, 2014, "millage_taxes_levied", [11, 58, 59, 65])
    cells = {co: [(r["value"], r["source_cell"]) for r in got[co]] for co in got}
    assert cells == {
        11: [(7.5, "B5")],
        58: [(7.25, "B6")],
        59: [(7.0, "B7")],
        65: [(6.5, "B8")],
    }
    twice = [*rows[:6], ["Orange", 7.25], *rows[6:]]  # two Orange rows: refused
    with pytest.raises(ValueError, match="2 Orange rows"):
        tidy({"Millage Rates": twice}, 2014, "millage_taxes_levied", [58])
    gone = [r for r in rows if r[0] != "Osceola2"]  # a county truly absent: refused
    with pytest.raises(ValueError, match="0 Osceola rows"):
        tidy({"Millage Rates": gone}, 2014, "millage_taxes_levied", [59])
