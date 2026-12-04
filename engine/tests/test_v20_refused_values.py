"""V20-overlap (lead, 2026-11-22): no output stores or prints a value from an input the
code could not find. The fit's WP3 inputs (nb_k, rho_y by class) refuse a NaN share,
an NB dispersion with no cells, or an undefined lag-1 correlation instead of storing
0 unstamped; the documented Poisson 0 (k <= 0) stays. The uncapped supply line can
never receive a None or NaN median, because Level refuses one. Synthetic values.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from b2p import fit_write
from b2p.figure import metric_unit, uncapped_line
from b2p.manifests import Level
from pydantic import ValidationError

SHARE = np.ones((4, 1, 4))
SFD = "single_family_detached"
K = np.array([0.02, 0.7, 0.0, 0.36])  # class 3 Poisson (k <= 0 rule)
RHO = np.array([-0.2, 0.1, -0.4, 0.03])


def test_finite_wp3_values_pass_and_keep_the_poisson_zero() -> None:
    k, rho = fit_write.wp3_checked(SHARE, K, RHO)
    assert k == pytest.approx([0.02, 0.7, 0.0, 0.36])
    assert rho == pytest.approx(list(RHO))


def test_a_nan_share_in_a_used_fit_year_is_refused() -> None:
    share = SHARE.copy()
    share[1, 0, 2] = np.nan
    with pytest.raises(ValueError, match="share"):
        fit_write.wp3_checked(share, K, RHO)


def test_an_nb_dispersion_with_no_cells_is_refused_not_zero() -> None:
    k = K.copy()
    k[1] = np.nan
    with pytest.raises(ValueError, match="nb_k"):
        fit_write.wp3_checked(SHARE, k, RHO)


def test_an_undefined_lag1_correlation_is_refused_not_zero() -> None:
    rho = RHO.copy()
    rho[3] = np.nan
    with pytest.raises(ValueError, match="rho_y"):
        fit_write.wp3_checked(SHARE, K, rho)


def test_a_negative_dispersion_is_still_clamped_to_poisson() -> None:
    k, _ = fit_write.wp3_checked(SHARE, np.array([0.1, -0.3, 0.2, 0.4]), RHO)
    assert k[1] == 0.0


@pytest.mark.parametrize("median", [None, math.nan])
def test_level_refuses_a_missing_median_so_uncapped_line_cannot_get_one(
    median: object,
) -> None:
    with pytest.raises(ValidationError):
        Level(median=median, p10=0.0, p90=1.0)  # type: ignore[arg-type]
    ok = Level(median=1.0, p10=0.0, p90=2.0)
    # V28b: the 4th argument is the run's unit; a default run's metric and horizon
    unit = metric_unit("permits_authorized", 5)
    line = uncapped_line(ok, ok, ok, unit)
    assert "1 (80% interval 0 to 2) homes permitted in five years;" in line


# --- #4: at_most keeps NOT FOUND (lead, V20-overlap) -------------------------


def test_at_most_on_a_not_found_value_stays_not_found() -> None:
    from b2p.scenario import resolve
    from class_baseline import class_baseline
    from tests.test_livelocal_ops import parcels, rule, rules_file

    p = parcels(["single_family", "commercial"], ["", ""])
    rf = rules_file(
        rule(op="at_most", value=4),
        rule(id="t2", field="max_units_by_right", value=5, unit="units", op="at_most"),
    )
    r = resolve(rf, class_baseline(), p)
    # commercial height is NOT FOUND today: a cap on an unknown value is not a value
    assert r.today_not_found["height_max_stories"][1]
    assert np.isnan(r.bill["height_max_stories"][1])
    assert r.bill_not_found["height_max_stories"][1]
    assert r.bill["height_max_stories"][0] == 3.0
    # commercial max units has no limit today (found): the cap becomes the limit
    got = r.bill["max_units_by_right"]
    assert got[0] == 1.0 and got[1] == 5.0  # single family 1 stays below 5
    assert not r.bill_not_found["max_units_by_right"][1]


# --- #1: a missing insurance part is NOT FOUND, never $0 ---------------------


def _insurance(nfip: dict | None, wind: dict | None) -> object:
    from b2p.insurance import InsuranceInputs

    return InsuranceInputs(nfip=nfip, as_of=None, wind=wind)


def test_a_parcel_without_its_insurance_inputs_is_not_found() -> None:
    from b2p.insurance import GroupStat, per_parcel

    nfip = {"12001": {"single_family": GroupStat(2, 1600.0, 2.0)}}
    ins = _insurance(nfip, {"12001": 2000.0})
    terms = per_parcel(
        ins, ["12001", "12003", None], ["single_family_detached", "duplex"]
    )
    assert terms is not None
    sfd, duplex = terms[SFD], terms["duplex"]
    # 12001 single family found; 12003 and a parcel with no county have no rows
    assert sfd.found.tolist() == [True, False, False]
    # 12001 has no multi_unit NFIP group: the duplex flood part is NOT FOUND
    assert duplex.found.tolist() == [False, False, False]


def test_an_unwired_source_is_not_modeled_not_missing() -> None:
    from b2p.insurance import GroupStat, per_parcel

    nfip = {"12001": {"single_family": GroupStat(2, 1600.0, 2.0)}}
    terms = per_parcel(_insurance(nfip, None), ["12001"], [SFD])
    assert terms is not None and terms["single_family_detached"].found.tolist() == [
        True
    ]


def test_flood_found_but_oir_wind_missing_is_not_found() -> None:
    # checker mutant (lead 2026-11-22): wind_ok always True survived. 12003 has its
    # NFIP group but no OIR wind row, and 12005's wind is NaN: both are NOT FOUND.
    from b2p.insurance import GroupStat, per_parcel

    stat = GroupStat(2, 1600.0, 2.0)
    nfip = {f: {"single_family": stat} for f in ("12001", "12003", "12005")}
    ins = _insurance(nfip, {"12001": 2000.0, "12005": math.nan})
    terms = per_parcel(ins, ["12001", "12003", "12005"], [SFD])
    assert terms is not None
    sfd = terms[SFD]
    assert np.isfinite(sfd.flood).tolist() == [True, True, True]
    assert sfd.found.tolist() == [True, False, False]


def test_the_pro_forma_leaves_an_option_not_computed_when_insurance_is_not_found() -> (
    None
):
    # checker mutant (lead 2026-11-22): dropping `ok &= ins_found` survived. The
    # Session 04 Gainesville ADU fixture (feasible without financing) twice, $0
    # insurance on both, found only on the first.
    from b2p.insurance import InsuranceTerms
    from b2p.proforma import proforma
    from test_proforma import design_bill, design_fees, no_financing, table

    n = 2
    ins = InsuranceTerms(
        np.zeros(n), np.zeros(n), np.zeros(n, dtype=bool),
        found=np.array([True, False]),
    )  # fmt: skip
    bill = {k: np.repeat(v, n) for k, v in design_bill().items()}
    pf = proforma(
        "adu", np.ones(n), bill, table(n), no_financing(), "bill",
        fee_ctx=design_fees(n), insurance=ins,
    )  # fmt: skip
    assert pf.computed.tolist() == [True, False]
    assert pf.feasible.tolist() == [True, False]
    assert pf.insurance_found.tolist() == [True, False]


def test_the_options_file_insurance_is_null_where_insurance_is_not_found() -> None:
    # LOW (lead 2026-11-22): an unfound parcel's annual insurance is null in
    # options.parquet, not a partial dollar sum; found rows keep their value, and a
    # run without insurance (empty found array) keeps every value.
    from types import SimpleNamespace

    from b2p.pipeline import RUN_OPTIONS, _side_columns

    def side(found: list[bool] | None) -> object:
        f = np.zeros(0, dtype=bool) if found is None else np.array(found)
        pf = SimpleNamespace(insurance=np.array([800.0, 300.0]), insurance_found=f)
        options = dict.fromkeys(RUN_OPTIONS)
        return SimpleNamespace(pf=dict.fromkeys(RUN_OPTIONS, pf), elig=options)

    k = len(RUN_OPTIONS)
    got = _side_columns(side([True, False]), True, frozenset({"insurance"}))
    assert got["insurance"].to_pylist() == [800.0, None] * k
    plain = _side_columns(side(None), True, frozenset({"insurance"}))
    assert plain["insurance"].to_pylist() == [800.0, 300.0] * k


def test_wp3_values_pend_at_stage_1_and_take_the_pool_at_stage_2() -> None:
    # D3 (team lead 2026-12-03, pool_rule 1.1.0)
    import math
    from types import SimpleNamespace

    k = K.copy()
    k[1] = np.nan
    rho = RHO.copy()
    rho[1] = np.nan
    one, one_rho, labels = fit_write.wp3_values(SHARE, k, rho)
    assert math.isnan(one[1]) and math.isnan(one_rho[1])
    assert len(labels) == 2 and all("stage 1" in x for x in labels)
    pool = SimpleNamespace(nb_k_by_class={"2-units": 0.7}, rho_y_by_class={})
    two, two_rho, labels = fit_write.wp3_values(SHARE, k, rho, pool)
    assert two[1] == 0.7 and two_rho[1] == 0.0
    assert "the pool's value" in labels[0] and "every fit county" in labels[1]
    full, full_rho, none = fit_write.wp3_values(SHARE, K, RHO)
    assert (full, full_rho) == fit_write.wp3_checked(SHARE, K, RHO) and none == []
    with pytest.raises(ValueError, match="s_exist"):
        fit_write.wp3_values(np.full_like(SHARE, np.nan), K, RHO)
