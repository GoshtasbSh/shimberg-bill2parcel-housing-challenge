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
