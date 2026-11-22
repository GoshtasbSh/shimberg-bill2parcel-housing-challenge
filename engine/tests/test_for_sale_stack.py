# These tests check the for-sale cost stack (V11e WP2d, lead decision "For-sale cost
# stack", 2026-11-16): an option valued for sale takes soft_cost_share_for_sale
# (selling costs only, 0.0514, derived from NAHB 2024 shares) and
# builder_margin_for_sale (V11e-fix, lead decision 2026-11-16: BPS valuation read
# as excluding builder profit, as in the 5+ class check; profit 11.0 / (construction
# 64.4 + overhead 5.7) = 0.1569); rent options keep soft_cost_share and
# builder_margin. Session V11e made them; parcels are synthetic.
from typing import Any

import numpy as np
import pytest
from b2p.assumptions import load_assumptions
from b2p.options import spec
from b2p.proforma import ForSale, proforma
from test_proforma import default_params, fields, table
from test_valuation_path import DEFAULT

NAHB = "https://eyeonhousing.org/2025/01/cost-of-constructing-a-home-in-2024/"
SALE_KEYS = ("soft_cost_share_for_sale", "builder_margin_for_sale")
RENT_KEYS = ("soft_cost_share", "builder_margin")


def _by_key() -> dict[str, Any]:
    return {a.key: a for a in load_assumptions(DEFAULT).assumptions}


def test_the_two_keys_are_derived_from_the_quoted_nahb_2024_shares() -> None:
    keys = _by_key()
    soft, margin = keys["soft_cost_share_for_sale"], keys["builder_margin_for_sale"]
    # (marketing 0.8 + commission 2.8) / (construction 64.4 + overhead 5.7)
    assert soft.value == round((0.8 + 2.8) / (64.4 + 5.7), 4) == 0.0514
    # profit 11.0 / (construction 64.4 + overhead 5.7), the quoted rows only.
    assert margin.value == round(11.0 / (64.4 + 5.7), 4) == 0.1569
    for a in (soft, margin):
        assert a.source.kind == "citation" and NAHB in str(a.source.ref)
        assert a.source.verified is False
        assert str(a.note).startswith("derived")
        assert a.distribution.kind == "fixed"
    # Sensitivities from quoted numbers only: profit over construction alone, and 0
    # (profit inside the BPS valuation, the WP2d reading); no 75.2 total.
    assert round(11.0 / 64.4, 4) == 0.1708
    assert "0.1708" in str(margin.note) and "75.2" not in str(margin.note)


def _run(option: str, params: dict[str, float]) -> Any:
    n = 3
    sale = ForSale(np.full(n, 200.0), np.full(n, 1_900.0), np.full(n, 1_900.0))
    return proforma(
        option, np.full(n, 2.0), fields(n), table(n), params, "bill",
        hard_unit=np.full(n, 280_000.0), for_sale=sale,
    )  # fmt: skip


def _set(p: dict[str, float], names: tuple[str, ...], values: list[float]) -> Any:
    return p | dict(zip(names, values, strict=True))


@pytest.mark.parametrize("option", ["townhouse", "single_family_detached"])
def test_a_for_sale_option_takes_the_for_sale_soft_share_and_margin(
    option: str,
) -> None:
    assert spec(option).valuation == "for_sale"
    p = default_params()
    got = _run(option, p)
    # The same run with the rent keys set to the for-sale values equals it.
    same = _run(option, _set(p, RENT_KEYS, [p[k] for k in SALE_KEYS]))
    assert np.array_equal(got.cost_hard_soft, same.cost_hard_soft)
    assert np.array_equal(got.residual, same.residual)
    assert got.margin == p["builder_margin_for_sale"] == 0.1569
    old = _run(option, _set(p, SALE_KEYS, [p[k] for k in RENT_KEYS]))
    assert (old.residual < got.residual).all()


def test_a_rent_option_keeps_the_rent_soft_share_and_margin() -> None:
    p = default_params()
    got = _run("duplex", p)
    moved = _run("duplex", _set(p, SALE_KEYS, [0.9, 0.9]))
    assert np.array_equal(got.residual, moved.residual)
    assert got.margin == p["builder_margin"]


def test_run_json_labels_the_for_sale_stack_and_the_simulation_gap() -> None:
    from b2p.pipeline import financing_report

    block = financing_report(default_params())["for_sale_stack"]
    assert sorted(block["options"]) == ["single_family_detached", "townhouse"]
    assert block["soft_cost_share_for_sale"] == 0.0514
    assert block["builder_margin_for_sale"] == 0.1569
    assert block["simulation"].startswith("for-sale stack not in draws yet (V21 WP2)")
