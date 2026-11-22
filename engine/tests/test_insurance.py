# These tests check insurance as an annual operating cost (D-1.18): the rent value
# falls by the capitalised insurance, a for-sale value does not, break-evens stay exact,
# the NFIP aggregation and fetch, the OIR parser, PROXY flags, labels and the settle box
# with the wind axis. Session V14b (WP2) made them; every number is synthetic.
import datetime as dt
import json
import math
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pyarrow.parquet as pq
import pytest
from b2p import states
from b2p.datalock import read_lock
from b2p.draws import FinanceDraws, RentSplit, cap_factor
from b2p.histograms import FinanceTerms, Stratum, bin_edges, financed_g, from_points
from b2p.insurance import (
    MULTI_UNIT_CODES,
    NOT_MODELED,
    SINGLE_FAMILY_CODES,
    WIND_NOT_FOUND,
    GroupStat,
    InsuranceInputs,
    InsuranceTerms,
    group_of,
    insurance_source,
    nfip_stats,
    per_parcel,
)
from b2p.manifests import classify_licence, load_layer
from b2p.options import BUILD_OPTIONS
from b2p.pipeline import financing_report, sales_report
from b2p.proforma import ForSale, residual_at
from b2p.proforma import proforma as pro_forma
from b2p.registry import fetch_function, fetch_layer
from b2p.scenario import load_assumptions
from b2p.simulate import _fin_box, brute_force_financed, feasible_units
from synth import REAL_LAYERS, copy_real_layers
from test_proforma import DEFAULT_SET, default_params, design_fees, fields, table

HARD = 180_000.0  # synthetic BPS hard cost per unit


def _pf(option: str, units: float, ins: InsuranceTerms | None, p: Any = None,
        n: int = 1, **kw: Any) -> Any:  # fmt: skip
    params = default_params() if p is None else p
    hard = None if option == "adu" else np.full(n, HARD)
    return pro_forma(
        option, np.full(n, units), fields(n), table(n), params, "bill",
        hard_unit=hard, fee_ctx=design_fees(n), insurance=ins, **kw,
    )  # fmt: skip


def _terms(flood: float, wind: float, n: int = 1, proxy: bool = True) -> InsuranceTerms:
    return InsuranceTerms(np.full(n, flood), np.full(n, wind), np.full(n, proxy))


# --- the pro forma (D-1.18) ---


def test_insurance_lowers_rent_cap_value_by_insurance_over_denominator() -> None:
    p = default_params()
    base = _pf("duplex", 2, None)
    got = _pf("duplex", 2, _terms(800.0, 2_000.0))
    denom = p["cap_rate"] + 21.4 / 1000.0
    w = p["wind_insurance_multiplier"]
    cut = 2 * (800.0 + w * 2_000.0) / denom
    assert got.value[0] == pytest.approx(base.value[0] - cut, rel=1e-12)
    assert got.insurance[0] == pytest.approx(2 * (800.0 + w * 2_000.0), rel=1e-15)
    # Insurance is never a development cost.
    assert got.cost_total[0] == base.cost_total[0]
    assert got.residual[0] < base.residual[0]


def test_insurance_does_not_enter_a_for_sale_value_but_is_reported() -> None:
    sale = ForSale(np.array([200.0]), np.array([1_800.0]), np.array([1_800.0]))
    base = _pf("townhouse", 1, None, for_sale=sale)
    got = _pf("townhouse", 1, _terms(800.0, 2_000.0), for_sale=sale)
    assert base.valuation[0] == 1 == got.valuation[0]
    assert got.value[0] == base.value[0]
    assert got.residual[0] == base.residual[0]
    assert got.insurance[0] > 0
    assert got.insurance_value_flood[0] == 0.0 == got.insurance_value_wind[0]


@pytest.mark.parametrize("option", BUILD_OPTIONS)
def test_zero_insurance_reproduces_the_wp1_outputs_bit_for_bit(option: str) -> None:
    base = _pf(option, 3 if option != "adu" else 1, None)
    got = _pf(option, 3 if option != "adu" else 1, _terms(0.0, 0.0, proxy=False))
    for name in ("value", "residual", "cost_total", "threshold", "loan", "carry",
                 "loan_taxes", "breakeven_cost_multiplier",
                 "breakeven_rent_multiplier", "clip_flag_cost", "clip_flag_rent",
                 "feasible"):  # fmt: skip
        assert np.array_equal(getattr(got, name), getattr(base, name)), name


@pytest.mark.parametrize("regime", ["ltc", "cap"])
@pytest.mark.parametrize("rent", [2_000.0, 3_500.0, 9_000.0])
def test_break_evens_are_exact_with_insurance_in_both_loan_regimes(
    regime: str, rent: float
) -> None:
    p = default_params() | {"breakeven_multiplier_min": 1e-6,
                            "breakeven_multiplier_max": 1e6}  # fmt: skip
    if regime == "cap":  # a high LTC with a low cap puts the break-even on the cap line
        p |= {"loan_to_cost": 0.95, "loan_to_value_cap_1_to_4_units": 0.5}
    pf = pro_forma(
        "duplex", np.array([2.0]), fields(), table(1, rent_2br=[rent]), p, "bill",
        hard_unit=np.array([HARD]), fee_ctx=design_fees(),
        insurance=_terms(900.0, 2_400.0),
    )  # fmt: skip
    assert pf.computed[0] and pf.clip_flag_cost[0] == 0 == pf.clip_flag_rent[0]
    bc, br = pf.breakeven_cost_multiplier[0], pf.breakeven_rent_multiplier[0]
    scale = abs(pf.value[0]) + abs(pf.cost_total[0]) + abs(pf.threshold[0])
    assert residual_at(bc, 1.0, pf, 0) == pytest.approx(pf.threshold[0],
                                                        abs=1e-9 * scale)  # fmt: skip
    assert residual_at(1.0, br, pf, 0) == pytest.approx(pf.threshold[0],
                                                        abs=1e-9 * scale)  # fmt: skip
    assert residual_at(1.0, 1.0, pf, 0) == pytest.approx(pf.residual[0],
                                                         abs=1e-9 * scale)  # fmt: skip


def test_rent_multiplier_scales_gross_rent_not_insurance() -> None:
    pf = _pf("duplex", 2, _terms(900.0, 2_400.0))
    cut = pf.insurance_value_flood[0] + pf.wind_multiplier * pf.insurance_value_wind[0]
    gross = pf.value[0] + cut
    a = residual_at(1.0, 1.1, pf, 0)
    b = _pf("duplex", 2, None)
    assert cut > 0 and gross == pytest.approx(b.value[0], rel=1e-12)
    # residual at m equals the financed residual of value m x gross - cut
    from b2p.proforma import financed

    other = pf.cost_fees + pf.cost_parking + pf.cost_review
    k = 1.0 + pf.margin
    want = financed(np.array([1.1 * gross - cut]), pf.cost_hard_soft, other,
                    pf.threshold, k, pf.financing).residual[0]  # fmt: skip
    assert a == pytest.approx(want, rel=1e-12)


# --- NFIP aggregation (window rule, occupancy split, sum / sum) ---


def _rows(spec: list[tuple[str, int, int, int, str, str]]) -> dict[str, Any]:
    return {
        "census_geoid": np.array([r[0] for r in spec], dtype=object),
        "occupancy_type": np.array([r[1] for r in spec], dtype=np.float64),
        "policy_cost": np.array([r[2] for r in spec], dtype=np.float64),
        "policy_count": np.array([r[3] for r in spec], dtype=np.float64),
        "policy_effective_date": np.array([r[4] for r in spec], "datetime64[D]"),
        "policy_termination_date": np.array([r[5] for r in spec], "datetime64[D]"),
    }


def test_nfip_aggregation_splits_groups_applies_the_window_and_sums() -> None:
    as_of = dt.date(2026, 9, 1)
    rows = _rows([
        ("120010001001", 11, 700, 1, "2026-01-10", "2027-01-10"),  # sf in
        ("120010001002", 1, 900, 1, "2025-09-02", "2026-09-02"),  # sf in (edge)
        ("120010001003", 11, 5_000, 1, "2025-09-01", "2026-09-01"),  # out: start edge
        ("120010001004", 11, 5_000, 1, "2026-09-02", "2027-09-02"),  # out: after as_of
        ("120010001005", 11, 5_000, 1, "2026-03-01", "2026-08-01"),  # out: cancelled
        ("120010002001", 15, 3_000, 10, "2026-02-01", "2027-02-01"),  # multi in
        ("120010002002", 16, 2_000, 1, "2026-02-01", "2027-02-01"),  # multi in
        ("120010002003", 18, 9_999, 1, "2026-02-01", "2027-02-01"),  # non-res: out
        ("120030001001", 11, 400, 1, "2026-02-01", "2027-02-01"),  # other county
    ])  # fmt: skip
    got = nfip_stats(rows, as_of)
    assert got["12001"]["single_family"] == GroupStat(2, 1_600.0, 2.0)
    assert got["12001"]["multi_unit"] == GroupStat(2, 5_000.0, 11.0)
    assert got["12001"]["multi_unit"].per_unit == pytest.approx(5_000.0 / 11.0)
    assert got["12003"]["single_family"].per_unit == 400.0
    assert 18 not in SINGLE_FAMILY_CODES + MULTI_UNIT_CODES


def test_whole_building_codes_never_move_the_multi_unit_per_unit_rate() -> None:
    # Gate round 1 (team lead 2026-11-09): codes 2, 3, 12, 13 insure a whole building
    # with policyCount 1 (data dictionary), so a per-unit rate reads only 15 and 16.
    as_of = dt.date(2026, 9, 1)
    unit = [
        ("120010002001", 15, 3_000, 10, "2026-02-01", "2027-02-01"),
        ("120010002002", 16, 600, 2, "2026-02-01", "2027-02-01"),
    ]
    planted = [
        ("120010002003", c, 50_000, 1, "2026-02-01", "2027-02-01")
        for c in (2, 3, 12, 13)
    ]
    base = nfip_stats(_rows(unit), as_of)["12001"]["multi_unit"]
    got = nfip_stats(_rows(unit + planted), as_of)["12001"]["multi_unit"]
    assert got == base == GroupStat(2, 3_600.0, 12.0)
    assert got.per_unit == pytest.approx(300.0)
    assert MULTI_UNIT_CODES == (15, 16)
    for c in (2, 3, 12, 13):
        assert c not in SINGLE_FAMILY_CODES + MULTI_UNIT_CODES
    # only building rows: no multi-unit stat, so the rate is NOT FOUND, never a guess
    assert "multi_unit" not in nfip_stats(_rows(planted), as_of).get("12001", {})


def test_option_groups_and_proxy_flags() -> None:
    nfip = {"12001": {"single_family": GroupStat(2, 1_600.0, 2.0),
                      "multi_unit": GroupStat(2, 5_000.0, 10.0)}}  # fmt: skip
    flood_only = per_parcel(InsuranceInputs(nfip, dt.date(2026, 9, 1), None),
                            ["12001"], BUILD_OPTIONS)  # fmt: skip
    assert flood_only is not None
    for o in BUILD_OPTIONS:
        multi = group_of(o) == "multi_unit"
        assert flood_only[o].flood[0] == (500.0 if multi else 800.0)
        assert bool(flood_only[o].proxy[0]) == multi  # NFIP for apartments: PROXY
        assert math.isnan(flood_only[o].wind[0])
    assert group_of("adu") == group_of("townhouse") == "single_family"
    with_wind = per_parcel(InsuranceInputs(nfip, dt.date(2026, 9, 1), {"12001": 1.0}),
                           ["12001"], BUILD_OPTIONS)  # fmt: skip
    assert with_wind is not None
    assert all(bool(t.proxy[0]) for t in with_wind.values())  # wind: PROXY everywhere
    assert per_parcel(InsuranceInputs(None, None, None), ["12001"], ["adu"]) is None
    assert per_parcel(None, ["12001"], ["adu"]) is None


def test_per_parcel_county_lookup_matches_str_keys() -> None:
    """Perf round 3: per_parcel keys parcels by str(fips) in code-point order; mixed
    str, int and unknown counties read each county's own rates, never a neighbour's."""
    nfip = {"12001": {"single_family": GroupStat(1, 800.0, 1.0)},
            "12003": {"single_family": GroupStat(1, 300.0, 1.0)}}  # fmt: skip
    fips = np.asarray(["12003", 12001, "12001", "99999", "12003"], dtype=object)
    ins = InsuranceInputs(nfip, dt.date(2026, 9, 1), {"12001": 2.0, "12003": 5.0})
    got = per_parcel(ins, fips, ["adu"])
    assert got is not None
    t = got["adu"]
    assert t.flood[:3].tolist() == [300.0, 800.0, 800.0] and t.flood[4] == 300.0
    assert (
        math.isnan(t.flood[3])
        and t.flood_finite is not None
        and t.flood_finite[3] == 0.0
    )
    assert t.wind[[0, 1, 2, 4]].tolist() == [5.0, 2.0, 2.0, 5.0]
    assert (
        math.isnan(t.wind[3]) and t.wind_finite is not None and t.wind_finite[3] == 0.0
    )


def test_proxy_flag_reaches_the_pro_forma_and_run_json() -> None:
    pf = _pf("duplex", 2, _terms(800.0, 2_000.0, proxy=True))
    assert pf.insurance_proxy[0]
    flood = _pf("duplex", 2, _terms(800.0, np.nan, proxy=False))
    assert not flood.insurance_proxy[0]
    report = InsuranceInputs(None, None, {"12001": 1.0}).report(1.0)
    assert "PROXY" in report["wind_label"] and "PROXY" in report["flood_label"]


def test_source_texts_say_what_is_used() -> None:
    assert insurance_source(None) == NOT_MODELED == "insurance: not modeled"
    nfip = {"12001": {"single_family": GroupStat(1, 1.0, 1.0)}}
    text = insurance_source(InsuranceInputs(nfip, dt.date(2026, 9, 1), None))
    assert "nfip" in text and "2026-09-01" in text and WIND_NOT_FOUND in text
    block = InsuranceInputs(nfip, dt.date(2026, 9, 1), None).report(1.0)
    assert block["wind"] == WIND_NOT_FOUND == "wind insurance: NOT FOUND"
    assert "not endorsed by FEMA" in block["flood_notice"]
    json.dumps(block, allow_nan=False)


# --- the NFIP fetch (paging, filter, failure, licence) ---


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv("B2P_DATA_DIR", str(folder))
    monkeypatch.setenv("B2P_DATA_LOCK", str(tmp_path / "data.lock"))
    return folder


class _Api(BaseHTTPRequestHandler):
    """A synthetic OpenFEMA NfipPolicies endpoint: pages a row list by $top/$skip."""

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.server.seen.append(q)  # type: ignore[attr-defined]
        rows = self.server.rows  # type: ignore[attr-defined]
        if url.path != "/api/open/v3/NfipPolicies" or rows is None:
            self.send_error(500, "synthetic failure")
            return
        top, skip = int(q["$top"]), int(q["$skip"])
        body = json.dumps({"NfipPolicies": rows[skip : skip + top]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


def _api_rows(n: int) -> list[dict[str, Any]]:
    return [
        {"censusGeoid": f"12001000{i:04d}", "occupancyType": 11 if i % 2 else 13,
         "policyCost": 500 + i, "policyCount": 1,
         "policyEffectiveDate": "2026-02-01T00:00:00.000Z",
         "policyTerminationDate": "2027-02-01T00:00:00.000Z"}
        for i in range(n)
    ]  # fmt: skip


def _serve(rows: list[dict[str, Any]] | None) -> Any:
    import threading
    from http.server import ThreadingHTTPServer

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Api)
    httpd.rows = rows  # type: ignore[attr-defined]
    httpd.seen = []  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True).start()
    return httpd


def test_nfip_fetch_pages_filters_and_writes_rows(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetch = fetch_function("nfip-policies", REAL_LAYERS)
    monkeypatch.setitem(fetch.__globals__, "PAGE", 3)
    httpd = _serve(_api_rows(7))
    try:
        monkeypatch.setenv(
            "B2P_NFIP_BASE_URL", f"http://127.0.0.1:{httpd.server_address[1]}"
        )
        out = tmp_path / "out"
        out.mkdir()
        snap = fetch(out, [11])
    finally:
        httpd.shutdown()
        httpd.server_close()
    t = pq.read_table(out / "co_no=11" / "part.parquet")
    assert snap.rows == 7 == t.num_rows and snap.date == dt.date(2026, 9, 1)
    assert [q["$skip"] for q in httpd.seen] == ["0", "3", "6"]  # pages until short
    f = httpd.seen[0]["$filter"]
    assert "censusGeoid ge '12001' and censusGeoid lt '12002'" in f
    assert "policyEffectiveDate gt '2025-09-01'" in f
    assert "policyEffectiveDate le '2026-09-01'" in f
    assert httpd.seen[0]["$select"].split(",") == [
        "censusGeoid", "occupancyType", "policyCost", "policyCount",
        "policyEffectiveDate", "policyTerminationDate",
    ]  # fmt: skip
    assert t.column("policy_cost").to_pylist()[:2] == [500, 501]
    assert not list((data / "tmp").glob("*.json"))


def test_nfip_fetch_failure_writes_no_lock_row(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layers = copy_real_layers(tmp_path / "layers")
    httpd = _serve(None)  # every request answers 500
    try:
        monkeypatch.setenv(
            "B2P_NFIP_BASE_URL", f"http://127.0.0.1:{httpd.server_address[1]}"
        )
        with pytest.raises(Exception):  # noqa: B017 - any fetch failure
            fetch_layer("nfip-policies", [11], layers)
    finally:
        httpd.shutdown()
        httpd.server_close()
    lock = tmp_path / "data.lock"
    assert not lock.exists() or not any(
        r.source == "nfip-policies" for r in read_lock(lock).entries
    )


def test_insurance_licences_are_reviewed_and_fail_closed() -> None:
    nfip = load_layer(REAL_LAYERS / "nfip-policies" / "manifest.yaml").license
    oir = load_layer(REAL_LAYERS / "oir-premiums" / "manifest.yaml").license
    assert classify_licence(nfip) == "permissive"
    assert "not endorsed by FEMA" in nfip
    assert classify_licence(oir) == "fetch-only"
    # One changed word drops either text out of its reviewed class (fail closed).
    assert classify_licence(nfip.replace("Government", "Agency")) in (
        "refused", "unclassified",
    )  # fmt: skip
    assert classify_licence(oir + " Shared.") in ("refused", "unclassified")


# --- the OIR parser (fetch-only) ---


def _oir_pages() -> list[str]:
    names = [c.name for c in states.active().counties]
    rows = [f"{n} $2,{i:03d} $1,{i:03d} N/A N/A" for i, n in enumerate(names)]
    head = (
        "19\nPremiums\nThe following information represents data reported in MIR as "
        "of March 31, 2026.\nAverage Premiums Charged for Homeowners and Condominium "
        "Unit Owners\nCounty\nAvg Incl Wind Avg Ex Wind Avg Incl Wind Avg Ex Wind\n"
    )
    return [head + "\n".join(rows[:30]), "20\n" + "\n".join(rows[30:]), "21\nNext"]


def test_oir_parser_reads_every_county_with_its_printed_page() -> None:
    fetch = fetch_function("oir-premiums", REAL_LAYERS)
    mod = SimpleNamespace(**fetch.__globals__)
    rows, as_of = mod.parse_pages(_oir_pages())
    assert as_of == dt.date(2026, 3, 31) and len(rows) == 67
    table = mod.by_county(rows)
    assert table[11].values[0] == 2_000.0 and table[11].page == 19
    assert table[11].values[2] is None  # N/A
    assert mod.name_key("DeSoto") == mod.name_key("Desoto")
    assert mod.name_key("Saint Johns") == mod.name_key("St. Johns")


def test_oir_parser_refuses_a_table_with_a_county_missing() -> None:
    fetch = fetch_function("oir-premiums", REAL_LAYERS)
    mod = SimpleNamespace(**fetch.__globals__)
    pages = _oir_pages()
    pages[1] = "\n".join(pages[1].splitlines()[:-1])
    rows, _ = mod.parse_pages(pages)
    with pytest.raises(ValueError, match="lacks counties"):
        mod.by_county(rows)


# --- labels (TL9, nominal prices, NaN loan tax) ---


def test_operating_expense_share_is_labelled_excluding_insurance() -> None:
    s = load_assumptions(DEFAULT_SET)
    item = next(a for a in s.assumptions if a.key == "operating_expense_share")
    assert "excluding insurance" in (item.note or "")
    assert "excluding insurance" in item.unit
    assert "NOT FOUND (N7)" in (item.note or "")
    wind = next(a for a in s.assumptions if a.key == "wind_insurance_multiplier")
    assert wind.distribution.kind == "uniform"
    assert (wind.distribution.low, wind.distribution.high) == (0.5, 1.5)  # type: ignore[union-attr]
    assert wind.source.kind == "estimate"
    block = InsuranceInputs(None, None, None).report(1.0)
    assert "excluding insurance" in block["operating_expense_share"]


def test_sale_prices_are_labelled_nominal() -> None:
    assert sales_report(None)["price_basis"].startswith("nominal USD, not deflated")


def test_missing_loan_taxes_write_null_not_nan(monkeypatch: pytest.MonkeyPatch) -> None:
    pack = states.active().model_copy(update={"loan_taxes": None})
    monkeypatch.setattr(states, "active", lambda: pack)
    block = financing_report(default_params())
    assert block["loan_tax_rate"] is None
    assert "NOT FOUND" in block["loan_tax_status"]
    json.dumps(block, allow_nan=False)  # valid JSON
    assert math.isnan(FinanceTerms.from_report(block).tau)


# --- the draws: the settle box with the wind and cap-factor axes (D-1.2) ---

OPTS = ("adu", "duplex", "small_apartments")
TERMS = FinanceTerms(
    k0=1.15, rate0=0.08, ltc0=0.7, tau=0.0055,
    alpha={"adu": 0.5 * 8.6 / 12, "duplex": 0.5 * 9.8 / 12,
           "small_apartments": 0.5 * 16.7 / 12},
    cap={"adu": 0.85, "duplex": 0.85, "small_apartments": 0.80}, w0=1.0,
)  # fmt: skip


def _ins_atoms(seed: int, n: int = 400) -> tuple[Any, Any, Any, Any]:
    rng = np.random.default_rng(seed)
    strata = [Stratum("12001", "s", "bill", o, "vacant") for o in OPTS]
    st = np.sort(rng.integers(0, len(OPTS), n))
    h_ = rng.uniform(1e5, 6e5, n)
    o_ = rng.uniform(0.0, 1e5, n)
    f_ = rng.uniform(0.0, 3e5, n)
    i_f = rng.uniform(0.0, 4e4, n)
    i_w = rng.uniform(0.0, 9e4, n)
    v_ = (1.2 * (h_ + o_) + f_ + i_f + i_w) * rng.uniform(0.8, 1.25, n)
    fin = np.stack([v_, h_, o_, f_, i_f, i_w], axis=1)
    mills = rng.choice([0.0, 14.0, 21.4], n)
    units = rng.integers(1, 5, n).astype(float)
    h = from_points(strata, st, np.ones(n), np.ones(n), units,
                    bin_edges(0.25, 4.0, 8), millage=mills, fin=fin,
                    finance=TERMS)  # fmt: skip
    return h, st, fin, (units, mills)


def _ins_draws(seed: int, n: int = 257) -> tuple[Any, RentSplit, FinanceDraws]:
    rng = np.random.default_rng(seed)
    c = rng.uniform(0.85, 1.2, (n, 3))
    split = RentSplit(rng.uniform(0.85, 1.15, n), rng.uniform(0.05, 0.07, n), 0.06)
    f = FinanceDraws(1.0 + rng.uniform(0.10, 0.20, n),
                     np.maximum(0.08 + 0.01 * rng.standard_normal(n), 1e-9),
                     rng.uniform(0.6, 0.8, n), rng.uniform(0.5, 1.5, n))  # fmt: skip
    return c, split, f


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_insured_atoms_match_brute_force_per_draw(seed: int) -> None:
    h, st, fin, (units, mills) = _ins_atoms(seed)
    c, split, f = _ins_draws(seed + 10)
    got, _ = feasible_units(h, c, split, finance=f)
    group = {"adu": 0, "duplex": 1, "small_apartments": 2}
    want = np.zeros((len(OPTS), f.k.size))
    for d in range(f.k.size):
        for i in range(st.size):
            o = OPTS[st[i]]
            q = cap_factor(split.cap0, split.cap[d], mills[i])
            r = split.premium[d] * q
            ok = brute_force_financed(
                fin[i], TERMS.alpha[o], TERMS.cap[o], TERMS.tau, c[d, group[o]],
                r, f.k[d], f.rate[d], f.ltc[d], q, f.wind[d],
            )  # fmt: skip
            want[st[i], d] += units[i] * ok
    assert np.array_equal(got, want)
    assert 0 < want.sum() < units.sum() * f.k.size


def test_settle_box_bounds_every_draw_on_the_wind_and_cap_axes() -> None:
    h, st, fin, (units, mills) = _ins_atoms(5)
    c, split, f = _ins_draws(6)
    on = mills == 21.4
    fin, st = fin[on], st[on]
    alpha = np.array([TERMS.alpha[OPTS[s]] for s in st])
    cap = np.array([TERMS.cap[OPTS[s]] for s in st])
    q = cap_factor(split.cap0, split.cap, 21.4)
    r = split.premium * q
    low, high, bound = _fin_box(fin, alpha, cap, TERMS.tau, c[:, 1], (r, q), f)
    col = (c[:, 1, None], r[:, None], f.k[:, None], f.rate[:, None], f.ltc[:, None],
           q[:, None], f.wind[:, None])  # fmt: skip
    g = financed_g(fin[None], alpha[None], cap[None], TERMS.tau, *col)
    slack = 1e-12 * bound
    assert (g >= low - slack).all() and (g <= high + slack).all()


def test_more_wind_never_adds_feasible_units() -> None:
    h, *_ = _ins_atoms(7)
    c, split, f = _ins_draws(8)
    base, _ = feasible_units(h, c, split, finance=f)
    more, _ = feasible_units(h, c, split, finance=f._replace(wind=f.wind * 1.2))
    assert (more <= base).all() and more.sum() < base.sum()


def test_four_column_atoms_read_as_no_insurance() -> None:
    h, st, fin, (units, mills) = _ins_atoms(9)
    c, split, f = _ins_draws(10, 33)
    zero = fin.copy()
    zero[:, 4:] = 0.0
    strata = h.strata
    a = from_points(strata, st, np.ones(st.size), np.ones(st.size), units,
                    h.edges, millage=mills, fin=zero, finance=TERMS)  # fmt: skip
    b = from_points(strata, st, np.ones(st.size), np.ones(st.size), units,
                    h.edges, millage=mills, fin=zero[:, :4], finance=TERMS)  # fmt: skip
    assert np.array_equal(feasible_units(a, c, split, finance=f)[0],
                          feasible_units(b, c, split, finance=f)[0])  # fmt: skip


# --- the r_dev path re-prices insured options exactly (V14b WP2) ---


@pytest.mark.parametrize("spread", [0.15, 0.01])
def test_insured_r_dev_path_matches_brute_force_per_draw(spread: float) -> None:
    from dataclasses import replace

    from b2p.histograms import option_choice
    from b2p.pipeline import RUN_OPTIONS
    from b2p.rdev import RDev, price, sums
    from test_rdev import _synthetic_path

    k = len(RUN_OPTIONS)
    base = _synthetic_path(300, 21)
    rng = np.random.default_rng(5)
    i_f = rng.uniform(0.0, 3e4, base.value.shape)
    i_w = rng.uniform(0.0, 6e4, base.value.shape)
    p = replace(
        base, value=base.value - (i_f + 1.0 * i_w), ins_flood=i_f, ins_wind=i_w,
        millage=rng.choice([0.0, 14.0, 21.4], base.parcels),
        fin_alpha=np.full(k, 0.5 * 9.8 / 12), fin_cap=np.full(k, 0.85),
        fin_tau=0.0055, fin_rate0=0.08, fin_ltc0=0.7, fin_w0=1.0,
    )  # fmt: skip
    n = 48
    u = 0.5 + (rng.uniform(0.0, 1.0, n) - 0.5) * (1.0 if spread > 0.1 else 0.1)
    c = np.exp(rng.normal(0.0, spread, (n, 3)))
    split = RentSplit(np.exp(rng.normal(0.0, spread, n)),
                      0.06 * np.exp(rng.normal(0.0, spread, n)), 0.06)  # fmt: skip
    f = FinanceDraws(1.15 * np.exp(rng.normal(0.0, spread, n)),
                     0.08 * np.exp(rng.normal(0.0, spread, n)),
                     np.clip(0.7 * np.exp(rng.normal(0.0, spread, n)), 0, 1),
                     rng.uniform(0.5, 1.5, n))  # fmt: skip
    got_u, _ = sums(p, p.stratum, k, c, split, u, f)
    want = np.zeros((k, n))
    rows = np.arange(p.parcels)
    r = RDev(tuple(p.low), tuple(p.high), p.q0)
    for d in range(n):
        res, _, _ = price(p, rows, r.at(u[d : d + 1])[0])
        best = option_choice(p.allowed, p.units, p.computed, res - p.floor, True)
        rcls = r.at(u[d : d + 1])[0][p.cls]
        for i in range(p.parcels):
            o = int(best[i])
            if o < 0:
                continue
            spaces = p.units[o, i] * max(max(p.base[o, i], rcls[o]), 0.0)
            other = p.fees[o, i] + spaces * p.cps[o] + p.review[o, i]
            q = cap_factor(split.cap0, split.cap[d], p.millage[i])
            gross = p.value[o, i] + (i_f[o, i] + 1.0 * i_w[o, i])
            fin = np.array([gross, p.hard[o, i], max(p.hard[o, i] + other
                            - p.hard[o, i], 0.0), p.floor[o, i], i_f[o, i],
                            i_w[o, i]])  # fmt: skip
            ok = brute_force_financed(
                fin, p.fin_alpha[o], p.fin_cap[o], p.fin_tau, c[d, p.group[o]],
                split.premium[d] * q, f.k[d], f.rate[d], f.ltc[d], q, f.wind[d],
            )  # fmt: skip
            if ok:
                want[o, d] += p.units[o, i]
    assert np.array_equal(got_u, want)
    assert want.sum() > 0


def test_flood_only_atoms_take_the_five_column_path_with_the_same_counts() -> None:
    h, st, fin, (units, mills) = _ins_atoms(11)
    c, split, f = _ins_draws(12, 41)
    flood = fin.copy()
    flood[:, 5] = 0.0
    a = from_points(h.strata, st, np.ones(st.size), np.ones(st.size), units,
                    h.edges, millage=mills, fin=flood, finance=TERMS)  # fmt: skip
    got, _ = feasible_units(a, c, split, finance=f)
    group = {"adu": 0, "duplex": 1, "small_apartments": 2}
    want = np.zeros_like(got)
    for d in range(f.k.size):
        for i in range(st.size):
            o = OPTS[st[i]]
            q = cap_factor(split.cap0, split.cap[d], mills[i])
            ok = brute_force_financed(
                flood[i], TERMS.alpha[o], TERMS.cap[o], TERMS.tau, c[d, group[o]],
                split.premium[d] * q, f.k[d], f.rate[d], f.ltc[d], q, f.wind[d],
            )  # fmt: skip
            want[st[i], d] += units[i] * ok
    assert np.array_equal(got, want)
