"""V20-hazperf (lead, 2026-11-22): the speed-ups of methods.smooth_max and of the
financed residual keep every byte. Each test compares the shipped function with a
plain reference written the pre-V20-hazperf way, on synthetic inputs with invalid
slots, -inf margins, several counties and non-contiguous alpha.
"""

from __future__ import annotations

import numpy as np
import pytest
from b2p import methods
from scipy.special import expit


def _inputs(seed: int, d: int = 7, m: int = 53, k: int = 6, c: int = 4, n_c: int = 3):
    rng = np.random.default_rng(seed)
    valid = rng.random((m, k)) < 0.7
    valid[0] = False  # a lot with no valid option
    g = rng.normal(0.0, 0.4, (d, m, k))
    g[:, ~valid] = -np.inf
    g[:, 1, 0] = -np.inf  # a valid slot with g -inf
    big = rng.normal(-3.0, 1.0, (d, n_c, c + 2))
    alpha = big[:, :, 1 : c + 1]  # non-contiguous view
    shock = rng.normal(0.0, 0.4, (d, n_c))
    beta = np.abs(rng.normal(0.08, 0.05, d))
    county = rng.integers(0, n_c, m)
    units = rng.choice([1.0, 2.0, 4.0, 48.0], (m, k)) * valid
    cls = np.where(valid, rng.integers(0, c, (m, k)), 0)
    return g, alpha, shock, beta, county, units, cls, valid


def _reference(g, alpha, shock, beta, county, units, cls, valid):  # type: ignore[no-untyped-def]
    d, m, k = g.shape
    with np.errstate(invalid="ignore"):
        v = g * beta[:, None, None]
    v += alpha[np.arange(d)[:, None, None], county[None, :, None], cls[None, :, :]]
    z, share = methods.lse_shares(v, valid)
    z += shock[:, county]
    p = expit(z, out=z)
    five, keep = methods.five_year(p)
    share *= units[None, :, :]
    share *= five[:, :, None]
    by_class = np.empty((d, m, alpha.shape[2]))
    for c in range(alpha.shape[2]):
        np.sum(np.where(cls == c, share, 0.0), axis=2, out=by_class[:, :, c])
    return by_class, keep


@pytest.mark.parametrize("seed", range(6))
def test_smooth_max_keeps_the_reference_bytes(seed: int) -> None:
    args = _inputs(seed)
    got, keep = methods.smooth_max(*args)
    want, want_keep = _reference(*args)
    assert got.dtype == want.dtype and got.shape == want.shape
    assert got.tobytes() == want.tobytes()
    assert np.array_equal(keep, want_keep)


def test_smooth_max_at_beta_zero_keeps_the_reference_bytes() -> None:
    g, alpha, shock, beta, county, units, cls, valid = _inputs(9)
    beta = np.zeros_like(beta)
    got, _ = methods.smooth_max(g, alpha, shock, beta, county, units, cls, valid)
    want, _ = _reference(g, alpha, shock, beta, county, units, cls, valid)
    assert got.tobytes() == want.tobytes()


@pytest.mark.parametrize("ncol", [4, 5, 6])
@pytest.mark.parametrize("with_other", [False, True])
def test_financed_cols_on_contiguous_columns_keeps_financed_g_bytes(
    ncol: int, with_other: bool
) -> None:
    from b2p import histograms

    rng = np.random.default_rng(ncol + 10 * with_other)
    d, m, k = 5, 37, 6
    fin = rng.uniform(1e3, 3e6, (1, m, k, ncol))
    carry = rng.uniform(0.5, 0.9, (1, m, k))
    cap = rng.choice([0.8, 0.85], (1, m, k))
    c = rng.uniform(0.8, 1.4, (d, m, k))
    r = rng.uniform(0.9, 1.1, (d, m, 1))
    kk = rng.uniform(1.05, 1.2, (d, 1, 1))
    rate = rng.uniform(0.05, 0.11, (d, 1, 1))
    ltc = rng.uniform(0.5, 0.8, (d, 1, 1))
    q = rng.uniform(0.9, 1.0, (d, m, 1))
    w = rng.uniform(0.5, 1.5, (d, 1, 1))
    other = rng.uniform(0, 2e5, (d, m, k)) if with_other else None
    tail = (carry, cap, 0.0055, c, r, kk, rate, ltc, q, w)
    want = histograms.financed_g(fin, *tail, other=other)
    cols = [np.ascontiguousarray(fin[..., j]) for j in range(ncol)]
    got = histograms.financed_cols(
        cols[0], cols[1], cols[2] if other is None else other, cols[3],
        cols[4] if ncol > 4 else None, cols[5] if ncol > 5 else None, *tail,
    )  # fmt: skip
    assert got.shape == want.shape and got.tobytes() == want.tobytes()


@pytest.mark.parametrize("k", [1, 2, 6, 7, 8, 11])
def test_smooth_max_keeps_the_bytes_at_every_slot_count(k: int) -> None:
    # slot-major below 8 slots, the (d, m, K) path from 8 on: both keep the bytes
    args = _inputs(20 + k, k=k)
    got, keep = methods.smooth_max(*args)
    want, want_keep = _reference(*args)
    assert got.tobytes() == want.tobytes() and np.array_equal(keep, want_keep)


def test_slot_major_lse_shares_keep_lse_shares_bytes() -> None:
    g, alpha, _, beta, county, _, cls, valid = _inputs(31)
    v = (
        g * beta[:, None, None]
        + alpha[np.arange(7)[:, None, None], county[None, :, None], cls[None]]
    )
    want_lse, want_share = methods.lse_shares(v, valid)
    lse, share = methods._lse_shares_slots(
        np.ascontiguousarray(np.moveaxis(v, 2, 0)), valid.T[:, None, :]
    )
    assert lse.tobytes() == want_lse.tobytes()
    got = np.ascontiguousarray(np.moveaxis(share, 0, 2))
    assert got.tobytes() == np.ascontiguousarray(want_share).tobytes()


def test_slot_major_lse_shares_refuse_a_nan_valid_option() -> None:
    v = np.zeros((3, 2, 4))
    v[1, 0, 2] = np.nan
    with pytest.raises(ValueError, match="NaN or \\+inf"):
        methods._lse_shares_slots(v, np.ones((3, 1, 4), bool))
