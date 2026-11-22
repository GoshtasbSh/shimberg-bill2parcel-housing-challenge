# These tests check the deterministic margin per option in the histogram build (V11e,
# lead decision "for-sale k0 in histograms", 2026-11-16): FinanceTerms reads
# run.json financing.for_sale_stack, so the feasibility agreement check and its
# nudge price for-sale rows at 1 + builder_margin_for_sale and rental rows at
# 1 + builder_margin, bit for bit as before. The draws keep the rental margin until
# V21 WP2. Session V11e made them; every number is synthetic.
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p.histograms import FinanceTerms, _agree_fin, financed_g
from b2p.pipeline import RUN_OPTIONS, financing_report
from test_proforma import default_params

SALE = ("single_family_detached", "townhouse")


def _block(stack: bool = True, sale_margin: float | None = None) -> dict[str, Any]:
    params = default_params()
    if sale_margin is not None:  # a synthetic for-sale margin (mechanism tests)
        params = params | {"builder_margin_for_sale": sale_margin}
    block = financing_report(params)
    if not stack:
        block.pop("for_sale_stack")
    return block


def test_terms_read_the_for_sale_margin_per_option() -> None:
    t = FinanceTerms.from_report(_block())
    p = default_params()
    for o in RUN_OPTIONS:
        want = 1.0 + (
            p["builder_margin_for_sale"] if o in SALE else p["builder_margin"]
        )
        assert t.k0_of(o) == want, o
    assert t.k0 == 1.0 + p["builder_margin"]  # the draws' deterministic margin
    old = FinanceTerms.from_report(_block(stack=False))  # a run before V11e WP2d
    assert all(old.k0_of(o) == old.k0 for o in RUN_OPTIONS)


def _rows(option: str, n: int = 6) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(3)
    v = rng.uniform(300_000, 900_000, n)
    h = rng.uniform(150_000, 500_000, n)
    o = rng.uniform(5_000, 40_000, n)
    f = rng.uniform(10_000, 120_000, n)
    zeros = np.zeros(n)
    fin = np.stack([v, h, o, f, zeros, zeros], axis=1)
    return fin, np.full(n, RUN_OPTIONS.index(option))


def _feasible_at(t: FinanceTerms, fin: np.ndarray, option: str, k: float) -> Any:
    return financed_g(fin, t.alpha[option], t.cap[option], t.tau, 1.0, 1.0, k,
                      t.rate0, t.ltc0, 1.0, t.w0) >= 0.0  # fmt: skip


def test_a_townhouse_feasible_at_k_one_agrees() -> None:
    # A synthetic for-sale margin of 0 (k = 1), far from the rent-path 1.15, so some
    # rows differ; the shipped value lives in the assumption set (V11e-fix 0.1569).
    t = FinanceTerms.from_report(_block(sale_margin=0.0))
    fin, option = _rows("townhouse")
    # Scale the floor so some rows are feasible at k = 1 but not at 1.15.
    at_one = _feasible_at(t, fin, "townhouse", t.k0_of("townhouse"))
    at_rent = _feasible_at(t, fin, "townhouse", t.k0)
    assert (at_one & ~at_rent).any()
    got = _agree_fin(Path("x"), "today", at_one, fin, t, RUN_OPTIONS, option)
    assert np.array_equal(got, fin)  # no row disagrees, nothing nudged
    old = FinanceTerms.from_report(_block(stack=False))
    with pytest.raises(ValueError, match="disagrees"):
        _agree_fin(Path("x"), "today", at_one, fin, old, RUN_OPTIONS, option)


def test_rental_rows_agree_bit_for_bit_with_and_without_the_stack() -> None:
    new, old = (FinanceTerms.from_report(_block(s)) for s in (True, False))
    fin, option = _rows("duplex", 40)
    # Put row 0 on its break-even floor, where rounding decides: the nudge runs.
    free = fin.copy()
    free[:, 3] = 0.0
    g0 = financed_g(free, old.alpha["duplex"], old.cap["duplex"], old.tau, 1.0, 1.0,
                    old.k0, old.rate0, old.ltc0, 1.0, old.w0)  # fmt: skip
    fin[0, 3] = g0[0]
    feasible = _feasible_at(old, fin, "duplex", old.k0)
    feasible[0] = ~feasible[0]
    a = _agree_fin(Path("x"), "today", feasible, fin, new, RUN_OPTIONS, option)
    b = _agree_fin(Path("x"), "today", feasible, fin, old, RUN_OPTIONS, option)
    assert a.tobytes() == b.tobytes()
    assert not np.array_equal(a, fin)  # the nudge ran on row 0
