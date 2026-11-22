# These tests check b2p.vintage_build, the backtest vintage builder (06-DESIGN D-1.38):
# the parcel set of origin t is the Map Data {t-1}F PIN file joined to current NAL by
# the PARCELNO rule, parcels built in t or later roll back to land only, current just
# values are rescaled to the Data Book level of t-1, and the protocol names every
# input with its as-of and the sample label. Session V15 made them; all data is
# synthetic.
import datetime as dt
import json
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import vintage_build as vb
from b2p.vintage import (
    CENSUS,
    DATABOOK,
    FIT,
    PARCELS,
    PRIOR_NAL,
    Catalogue,
    LaterVintage,
    MissingVintage,
    SheetAsOf,
    SkippedVintage,
    VintageInput,
    with_catalogue,
)

SHA = "c" * 64
REAL_JV = 1_000_000.0  # synthetic Data Book real property just value of year t-1
NAL_ROWS = [
    # parcel_id, act_yr_blt, jv, lnd_val, no_buldng, own_name (must be dropped)
    ("00001-000-000", 1990, 200_000, 50_000, 1, "SYN OWNER A"),
    ("00002-000-000", 2021, 300_000, 60_000, 1, "SYN OWNER B"),
    ("00003-000-000", 2022, 400_000, 70_000, 2, "SYN OWNER C"),
    ("00004-000-000", None, 40_000, 40_000, 0, "SYN OWNER D"),
    ("00005-000-000", 2023, 100_000, 30_000, 1, "SYN OWNER E"),  # not in the PIN
]
PIN_2020 = [
    "00001-000-000",
    "00001-000-000",  # a multipart parcel: two rows, one id
    "00002-000-000",
    "00003-000-000",
    "00004-000-000",
    "00009-000-000",  # gone from the current roll
    "0",  # no usable id
    None,
]


def _pin_input(year: int, asof: dt.date) -> VintageInput:
    return VintageInput(
        input_id=f"parcels-mapdata-dor-{year}f",
        layer=PARCELS,
        kind="mapdata-pin",
        vintage=f"{year}F",
        roll_year=year,
        file="pin",
        url=f"https://floridarevenue.com/syn/{year}F/alachua.zip",
        bytes=10,
        sha256=SHA,
        asof=asof,
        asof_evidence="synthetic",
        rows=len(PIN_2020),
        distinct_ids=6,
    )


def _book_input(year: int, file: str, sheets: dict[str, dt.date]) -> VintageInput:
    items = [
        SheetAsOf(
            sheet=n,
            asof=d,
            asof_source="data extract line",
            asof_evidence="syn",
            rows=2,
        )
        for n, d in sheets.items()
    ]
    return VintageInput(
        input_id=f"databook-dor-{year}-{file.replace('_', '-')}",
        layer=DATABOOK,
        kind="databook",
        vintage=str(year),
        roll_year=year,
        file=file,
        url=f"https://floridarevenue.com/syn/{year}/{file}.xls",
        bytes=10,
        sha256=SHA,
        asof=max(sheets.values()),
        asof_evidence="synthetic",
        rows=2 * len(items),
        distinct_ids=2 * len(items),
        sheets=items,
    )


def _db_rows(year: int, millage_asof: dt.date) -> list[dict[str, object]]:
    nov = dt.date(year, 11, 30)
    rows = [
        ("just_value", "Just Value All Property Types",
         f"{year} Real Property Just Value", REAL_JV, "C5", nov),
        ("just_value", "Just Value All Property Types",
         f"{year} Personal Property Just Value", 5.0, "D5", nov),
        ("millage_taxes_levied", "Millage Rates", "Total Millage Rate", 20.5, "O5",
         millage_asof),
        ("millage_taxes_levied", "Millage Rates", "Sub Total (County Wide Millage)",
         15.25, "H5", millage_asof),
        ("new_construction", "Just Value New Construction", str(year), 12_345.0, "X5",
         dt.date(year, 7, 31)),
        ("new_construction", "Just Value New Construction", str(year - 1), 1.0, "W5",
         dt.date(year, 7, 31)),
    ]  # fmt: skip
    return [
        {
            "co_no": 11, "data_year": year, "file": f, "measure": f"{f} | {s} | {h}",
            "sheet": s, "header": h, "sheet_note": str(year), "value": v,
            "value_text": None, "source_cell": c, "as_of": a,
            "as_of_source": "data extract line",
        }
        for f, s, h, v, c, a in rows
    ]  # fmt: skip


def _write(path: Path, table: pa.Table) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def make_data(
    root: Path, year: int = 2020, pin_asof: dt.date | None = None,
    millage_asof: dt.date | None = None, census: bool = False,
    pins: list[str | None] | None = None, prior: dt.date | None = None,
) -> Path:  # fmt: skip
    """Write legacy layer folders (no data/current) for origin year + 1."""
    data = root / "data"
    nal = pa.table(
        {
            "co_no": pa.array([11] * len(NAL_ROWS), pa.int16()),
            "parcel_id": [r[0] for r in NAL_ROWS],
            "asmnt_yr": [2026] * len(NAL_ROWS),
            "roll": ["preliminary"] * len(NAL_ROWS),
            "dor_uc": ["001", "001", "003", "000", "001"],
            "jv": [r[2] for r in NAL_ROWS],
            "lnd_val": [r[3] for r in NAL_ROWS],
            "lnd_sqfoot": [10_000] * len(NAL_ROWS),
            "tot_lvg_area": [1500, 1800, 3000, None, 1200],
            "act_yr_blt": pa.array([r[1] for r in NAL_ROWS], pa.int64()),
            "eff_yr_blt": pa.array([r[1] for r in NAL_ROWS], pa.int64()),
            "no_res_unts": [1, 1, 4, 0, 1],
            "no_buldng": [r[4] for r in NAL_ROWS],
            "homestead": [True, False, False, False, True],
            "tax_auth_cd": ["0100"] * len(NAL_ROWS),
            "own_name": [r[5] for r in NAL_ROWS],
        }
    )
    _write(data / "nal-dor" / "co_no=11" / "part.parquet", nal)
    pin_asof = pin_asof or dt.date(year, 5, 1)
    ids = PIN_2020 if pins is None else pins
    pin_tab = pa.table(
        {
            "co_no": pa.array([11] * len(ids), pa.int16()),
            "vintage": [f"{year}F"] * len(ids),
            "fid": list(range(len(ids))),
            "parcel_id": ids,
            "geometry": pa.array([b""] * len(ids), pa.binary()),
        }
    )
    cat = Catalogue(inputs=[_pin_input(year, pin_asof)], skipped=[])
    _write(
        data / PARCELS / "co_no=11" / "part.parquet",
        pin_tab.cast(with_catalogue(pin_tab.schema, cat)),
    )
    millage_asof = millage_asof or dt.date(year, 11, 30)
    rows = _db_rows(year, millage_asof)
    nov, jul = dt.date(year, 11, 30), dt.date(year, 7, 31)
    books = [
        _book_input(year, "just_value", {"Just Value All Property Types": nov}),
        _book_input(year, "millage_taxes_levied", {"Millage Rates": millage_asof}),
        _book_input(year, "new_construction", {"Just Value New Construction": jul}),
    ]
    table = pa.Table.from_pylist(rows)
    cat = Catalogue(inputs=books, skipped=[])
    _write(
        data / DATABOOK / "co_no=11" / "part.parquet",
        table.cast(with_catalogue(table.schema, cat)),
    )
    if census:
        _census(data, year)
    if prior is not None:
        _prior(data, year, prior)
    return data


PRIOR_ROWS = [
    # parcel_id, act_yr_blt, jv, lnd_val, no_buldng: the synthetic {t-1}F roll
    ("00001-000-000", 1990, 180_000, 45_000, 1),  # building in both
    ("00002-000-000", None, 55_000, 55_000, None),  # vacant in both (built 2021)
    ("00003-000-000", 1975, 150_000, 65_000, 1),  # teardown: rollback says vacant
    ("00004-000-000", None, 40_000, 40_000, None),  # vacant in both
    ("00009-000-000", 1960, 90_000, 20_000, 1),  # gone from the current roll
]


def _prior(data: Path, year: int, asof: dt.date) -> None:
    n = len(PRIOR_ROWS)
    table = pa.table(
        {
            "co_no": pa.array([11] * n, pa.int16()),
            "vintage": [f"{year}F"] * n,
            "parcel_id": [r[0] for r in PRIOR_ROWS],
            "dor_uc": ["001", "000", "001", "000", "001"],
            "jv": pa.array([r[2] for r in PRIOR_ROWS], pa.int64()),
            "lnd_val": pa.array([r[3] for r in PRIOR_ROWS], pa.int64()),
            "lnd_sqfoot": pa.array([10_000] * n, pa.int64()),
            "tot_lvg_area": pa.array([1400, None, 900, None, 800], pa.int64()),
            "act_yr_blt": pa.array([r[1] for r in PRIOR_ROWS], pa.int64()),
            "eff_yr_blt": pa.array([r[1] for r in PRIOR_ROWS], pa.int64()),
            "no_res_unts": pa.array([1, 0, 1, 0, 1], pa.int64()),
            "no_buldng": pa.array([r[4] for r in PRIOR_ROWS], pa.int64()),
            "homestead": [True, False, False, False, True],
            "tax_auth_cd": ["0100"] * n,
        }
    )
    item = VintageInput(
        input_id=f"{PRIOR_NAL}-{year}f", layer=PRIOR_NAL, kind="nal-roll",
        vintage=f"{year}F", roll_year=year, file="nal",
        url=f"https://floridarevenue.com/syn/NAL/{year}F.zip", bytes=10, sha256=SHA,
        asof=asof, asof_evidence="synthetic member date", rows=n, distinct_ids=n,
    )  # fmt: skip
    cat = Catalogue(inputs=[item], skipped=[])
    _write(
        data / PRIOR_NAL / "co_no=11" / "part.parquet",
        table.cast(with_catalogue(table.schema, cat)),
    )


def bps_file(origin: int) -> str:
    """The BPS file of an origin: annual for 2020 to 2022 (round 3), else 11-month."""
    return "bps-annual" if origin <= 2022 else "bps-11month"


def _census(data: Path, year: int) -> None:
    acs = year - 1  # ACS 5-year ending t-2 for origin t = year + 1
    items = []
    rows = []
    for file, vint, asof in (
        ("acs5-b25031", acs, dt.date(acs + 1, 11, 22)),
        (bps_file(year + 1), year, dt.date(year + 1, 5, 1)),  # after the origin
    ):
        iid = f"{CENSUS}-{file}-{vint}"
        items.append(
            VintageInput(
                input_id=iid, layer=CENSUS,
                kind="acs-county-line" if file.startswith("acs") else file,
                vintage=str(vint), roll_year=vint, file=file,
                url=f"https://www2.census.gov/syn/{file}-{vint}", bytes=10, sha256=SHA,
                asof=asof, asof_evidence="synthetic Last-Modified", rows=1,
                distinct_ids=1,
            )
        )  # fmt: skip
        measure = "B25031_E003" if file.startswith("acs") else "1-unit value_per_unit"
        rows.append(
            {"co_no": 11, "input_id": iid, "file": file, "vintage": str(vint),
             "measure": measure, "value": 777.0, "value_text": None}
        )  # fmt: skip
    skipped = [
        SkippedVintage(
            layer=CENSUS, vintage=str(acs), file="acs5-b25111",
            reason="synthetic: not fetched", url=None, bytes=None,
        )
    ]  # fmt: skip
    table = pa.Table.from_pylist(rows)
    cat = Catalogue(inputs=items, skipped=skipped)
    _write(
        data / CENSUS / "co_no=11" / "part.parquet",
        table.cast(with_catalogue(table.schema, cat)),
    )


def test_parcel_id_rule() -> None:
    assert vb.parcel_id("10864 031 000") == "10864-031-000"  # 2015F spaces
    assert vb.parcel_id("10864-031-000") == "10864-031-000"
    for bad in ("0", "", "  ", "<Null>", None):
        assert vb.parcel_id(bad) is None
    assert vb.parcel_id("999999 999 99") == "999999 999 99"  # odd: kept as written


PLACEHOLDERS = ("Null", "NULL", " <null> ", "1", " 0 ", "<NULL>")


def test_parcel_id_placeholders_are_no_id() -> None:
    for bad in PLACEHOLDERS:
        assert vb.parcel_id(bad) is None, bad
    assert vb.parcel_id("11") == "11"  # other odd spellings stay as written


def test_id_sql_matches_python_rule() -> None:
    raw = [*PLACEHOLDERS, "", "<Null>", None, "10864 031 000", "11", "Nullx"]
    sql = f"SELECT {vb._ID_SQL} FROM unnest(?) AS t(parcel_id)"  # noqa: S608
    got = [r[0] for r in duckdb.connect().execute(sql, [raw]).fetchall()]
    assert got == [vb.parcel_id(x) for x in raw]


def test_placeholder_pins_are_unusable_not_parcels(tmp_path: Path) -> None:
    pins = [*PIN_2020, "Null", "NULL", " <null> ", "1"]
    built = vb.build_origin(2021, data=make_data(tmp_path, pins=pins))
    p = built.protocol["parcels"]
    assert (p["pin_rows"], p["unusable_ids"], p["set_size"]) == (12, 6, 5)
    assert p["teardown"]["absent_from_current"] == 1
    ids = set(built.parcels.column("parcel_id").to_pylist())
    assert not ids & {"Null", "NULL", "<null>", "1"}


def test_origin_2021_parcel_set_match_rollback_and_teardowns(tmp_path: Path) -> None:
    built = vb.build_origin(2021, data=make_data(tmp_path))
    p = built.protocol["parcels"]
    assert p["pin_vintage"] == "2020F"
    assert (p["pin_rows"], p["unusable_ids"], p["set_size"]) == (8, 2, 5)
    assert (p["matched"], p["match_pct"]) == (4, 80.0)
    assert (p["rolled_back"], p["rolled_back_pct"]) == (2, 50.0)
    assert p["teardown"]["absent_from_current"] == 1
    assert p["teardown"]["rollback_multi_building"] == 1
    assert p["teardown"]["flagged"] == 2
    rows = {r["parcel_id"]: r for r in built.parcels.to_pylist()}
    assert sorted(rows) == [
        "00001-000-000", "00002-000-000", "00003-000-000", "00004-000-000",
        "00009-000-000",
    ]  # fmt: skip
    b = rows["00002-000-000"]
    assert b["rolled_back"] and b["jv_current"] == 60_000 and b["act_yr_blt"] is None
    # One rule with the fit years (lead 2026-11-16, V26 WP1): the vacant group code.
    assert b["no_buldng"] == 0 and b["tot_lvg_area"] == 0 and b["dor_uc"] == "000"
    assert b["dor_uc_current"] == "001" and b["value_label"] == "estimate"
    assert rows["00003-000-000"]["teardown_flag"] == "rollback_multi_building"
    gone = rows["00009-000-000"]
    assert gone["teardown_flag"] == "absent_from_current" and gone["jv_current"] is None
    a = rows["00001-000-000"]
    assert not a["rolled_back"] and a["jv_current"] == 200_000
    assert a["act_yr_blt"] == 1990 and a["teardown_flag"] is None
    assert "own_name" not in built.parcels.column_names


def test_the_data_book_rescale_uses_the_real_property_column_of_t_minus_1(
    tmp_path: Path,
) -> None:
    # Team lead 2026-11-09: the denominator is the rolled-back matched set.
    built = vb.build_origin(2021, data=make_data(tmp_path))
    d = built.protocol["databook"]
    matched = 200_000 + 60_000 + 70_000 + 40_000  # 00002, 00003 rolled back to land
    assert d["matched_jv"] == matched
    assert "nal_total_jv" not in d
    assert d["real_jv"]["value"] == REAL_JV and d["real_jv"]["cell"] == "C5"
    assert d["ratio"] == pytest.approx(REAL_JV / matched)
    assert d["millage_total"]["value"] == 20.5
    assert d["millage_county_wide"]["value"] == 15.25
    assert d["new_construction_jv"]["value"] == 12_345.0
    rows = {r["parcel_id"]: r for r in built.parcels.to_pylist()}
    assert rows["00001-000-000"]["jv_t"] == round(200_000 * REAL_JV / matched)
    assert rows["00002-000-000"]["jv_t"] == round(60_000 * REAL_JV / matched)
    assert rows["00009-000-000"]["jv_t"] is None


def test_the_rescaled_set_hits_the_data_book_level(tmp_path: Path) -> None:
    built = vb.build_origin(2021, data=make_data(tmp_path))
    jv_t = [v for v in built.parcels.column("jv_t").to_pylist() if v is not None]
    assert abs(sum(jv_t) - REAL_JV) <= len(jv_t) / 2  # within rounding
    assert built.protocol["databook"]["sum_jv_t"] == sum(jv_t)
    assert built.protocol["databook"]["sum_jv_t_over_level"] == pytest.approx(
        sum(jv_t) / REAL_JV
    )


def test_an_origin_missing_inputs_is_pseudo_and_names_them(tmp_path: Path) -> None:
    # D-1.8 (lead gate round 1): a missing pre-registered input is never out-of-sample.
    built = vb.build_origin(2021, data=make_data(tmp_path))
    proto = built.protocol
    ids = [i["id"] for i in proto["inputs"]]
    assert "parcels-mapdata-dor-2020f" in ids
    assert "databook-dor-2020-millage-taxes-levied#Millage Rates" in ids
    missing = proto["missing_inputs"]
    assert f"{FIT} h15-prime 2020" in missing  # V20: the fit-year layer, not fetched
    assert f"{FIT} nfip-flood 2020" in missing
    assert f"{CENSUS} acs5-b25031 2019" in missing
    assert f"{CENSUS} bps-annual 2020" in missing  # round 3: annual for 2020-2022
    assert proto["later_inputs"] == []
    assert proto["label"] == (
        f"pseudo-out-of-sample (missing inputs: {', '.join(missing)})"
    )
    not_done = {n["input"] for n in proto["not_done"]}
    assert set(missing) == not_done


def test_origin_2024_style_later_millage_is_labelled_not_raised(tmp_path: Path) -> None:
    data = make_data(tmp_path, year=2023, millage_asof=dt.date(2024, 3, 31))
    built = vb.build_origin(2024, data=data)
    sid = "databook-dor-2023-millage-taxes-levied#Millage Rates"
    assert built.protocol["later_inputs"] == [sid]
    missing = ", ".join(built.protocol["missing_inputs"])
    assert built.protocol["label"] == (
        f"pseudo-out-of-sample (later inputs: {sid}; missing inputs: {missing})"
    )
    assert built.protocol["databook"]["millage_total"]["value"] == 20.5


def test_a_planted_later_pin_is_named_and_the_strict_path_raises(
    tmp_path: Path,
) -> None:
    data = make_data(tmp_path, pin_asof=dt.date(2021, 2, 1))
    built = vb.build_origin(2021, data=data)
    assert built.protocol["later_inputs"] == ["parcels-mapdata-dor-2020f"]
    with pytest.raises(LaterVintage, match="2021-02-01"):
        vb.build_origin(2021, data=data, strict=True)


def test_a_missing_pin_vintage_raises(tmp_path: Path) -> None:
    with pytest.raises(MissingVintage, match="2021F"):
        vb.build_origin(2022, data=make_data(tmp_path))


def test_census_vintages_are_read_and_a_later_bps_labels_the_origin(
    tmp_path: Path,
) -> None:
    built = vb.build_origin(2021, data=make_data(tmp_path, census=True))
    proto = built.protocol
    acs = f"{CENSUS}-acs5-b25031-2019"
    bps = f"{CENSUS}-bps-annual-2020"  # round 3: the annual t-1 file, a later input
    assert proto["census"][acs]["B25031_E003"] == 777.0
    assert proto["census"][bps]["1-unit value_per_unit"] == 777.0
    assert proto["later_inputs"] == [bps]
    not_done = {n["input"]: n["reason"] for n in proto["not_done"]}
    assert not_done[f"{CENSUS} acs5-b25111 2019"] == "synthetic: not fetched"


def test_the_artifact_is_deterministic(tmp_path: Path) -> None:
    data = make_data(tmp_path)
    one, two = tmp_path / "one", tmp_path / "two"
    vb.write_origin(vb.build_origin(2021, data=data), one)
    vb.write_origin(vb.build_origin(2021, data=data), two)
    for name in ("protocol.json", "parcels.parquet"):
        assert (one / "origin=2021" / name).read_bytes() == (
            two / "origin=2021" / name
        ).read_bytes()
    proto = json.loads((one / "origin=2021" / "protocol.json").read_text())
    assert proto["parcels_sha256"] == vb.sha256_file(
        one / "origin=2021" / "parcels.parquet"
    )


def test_a_prior_roll_replaces_the_rollback_and_is_labelled(tmp_path: Path) -> None:
    data = make_data(tmp_path, prior=dt.date(2026, 10, 29))  # re-posted: later
    built = vb.build_origin(2021, data=data)
    proto = built.protocol
    iid = f"{PRIOR_NAL}-2020f"
    assert proto["prior_nal"]["used"] is True and proto["prior_nal"]["input"] == iid
    assert iid in proto["later_inputs"]
    assert proto["label"].startswith(f"pseudo-out-of-sample (later inputs: {iid}")
    p = proto["parcels"]
    assert (p["matched"], p["rolled_back"], p["set_size"]) == (5, 0, 5)
    assert p["attributes"].startswith(f"{PRIOR_NAL} 2020F")
    rows = {r["parcel_id"]: r for r in built.parcels.to_pylist()}
    assert rows["00003-000-000"]["act_yr_blt"] == 1975
    assert rows["00003-000-000"]["jv_current"] == 150_000
    assert rows["00009-000-000"]["teardown_flag"] is None
    assert not {r["rolled_back"] for r in rows.values()} - {False}
    jv_t = sum(r["jv_t"] for r in rows.values())
    assert abs(jv_t - REAL_JV) <= 5 / 2
    with pytest.raises(LaterVintage, match=iid):
        vb.build_origin(2021, data=data, strict=True)


def test_the_prior_roll_can_be_left_out_and_the_rollback_kept(tmp_path: Path) -> None:
    data = make_data(tmp_path, prior=dt.date(2026, 10, 29))
    built = vb.build_origin(2021, data=data, prior_nal=False)
    assert built.protocol["prior_nal"]["used"] is False
    assert f"{PRIOR_NAL}-2020f" not in built.protocol["later_inputs"]
    assert built.protocol["parcels"]["rolled_back"] == 2


def test_rollback_agreement_with_the_prior_roll(tmp_path: Path) -> None:
    built = vb.build_origin(2021, data=make_data(tmp_path, prior=dt.date(2026, 10, 29)))
    a = built.protocol["prior_nal"]["agreement"]
    assert a["compared"] == 4  # in the rollback set, matched, and in the prior roll
    assert a["building_agree"] == 3 and a["building_agree_pct"] == 75.0
    assert a["rollback_absent_real_present"] == 1  # 00003, a teardown
    assert a["rollback_present_real_absent"] == 0
    assert a["only_in_prior"] == 1  # 00009
    assert a["act_yr_blt_equal"] == 1  # 00001 only has a building in both
    # current (rolled back) jv / real prior jv: 200/180, 60/55, 70/150, 40/40
    assert a["median_ratio_unscaled"] == pytest.approx((1.0 + 60 / 55) / 2)


def test_origin_2024_reads_the_11_month_bps_file(tmp_path: Path) -> None:
    built = vb.build_origin(2024, data=make_data(tmp_path, year=2023, census=True))
    bps = f"{CENSUS}-bps-11month-2023"
    assert built.protocol["census"][bps]["1-unit value_per_unit"] == 777.0
    assert bps in built.protocol["later_inputs"]


def test_the_rollback_cutoff_is_t_minus_1(tmp_path: Path) -> None:
    # Round 3 (lead, STATUS "V15 rollback cutoff"): ACT_YR_BLT >= t-1 rolls back, to
    # match the {t-1}F PIN set; 00002 (built 2021) is rolled back at origin 2022.
    built = vb.build_origin(2022, data=make_data(tmp_path, year=2021))
    p = built.protocol["parcels"]
    assert (p["rolled_back"], p["rolled_back_pct"]) == (2, 50.0)
    assert p["rollback_cutoff"] == "act_yr_blt >= 2021"
    rows = {r["parcel_id"]: r for r in built.parcels.to_pylist()}
    assert rows["00002-000-000"]["rolled_back"]
    assert rows["00002-000-000"]["jv_current"] == 60_000
    assert not rows["00001-000-000"]["rolled_back"]


def test_agreement_reports_the_old_cutoff_t_as_the_alternative(tmp_path: Path) -> None:
    data = make_data(tmp_path, year=2021, prior=dt.date(2026, 10, 29))
    built = vb.build_origin(2022, data=data)
    a = built.protocol["prior_nal"]["agreement"]
    assert "building_agree_if_cutoff_t_minus_1" not in a
    # cutoff t (2022): 00002 (built 2021) keeps its building, the prior roll has none
    assert a["building_agree_if_cutoff_t"] == a["building_agree"] - 1
    assert "act_yr_blt >= origin - 1" in a["rule"]


CODES = ["001", "000", "009", "011", "039", "041", "055", "071", "086", "095", "1",
         "abc", None]  # fmt: skip


def test_the_vacant_code_sql_matches_the_python_rule() -> None:
    sql = f"SELECT {vb._VACANT_SQL.format(col='c')} FROM unnest(?) AS t(c)"  # noqa: S608
    got = [r[0] for r in duckdb.connect().execute(sql, [CODES]).fetchall()]
    assert got == [vb.vacant_code(c) for c in CODES]
    assert got[:10] == ["000", "000", "000", "010", "010", "040", None, "070",
                        "080", None]  # fmt: skip


def test_fit_years_and_origins_use_one_rolled_back_dor_uc_rule() -> None:
    from b2p import fit_year as fy

    assert fy.vacant_code is vb.vacant_code and fy.VACANT_NOTE == vb.VACANT_NOTE
