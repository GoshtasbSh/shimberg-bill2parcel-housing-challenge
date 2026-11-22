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
from b2p.figure import uncapped_line
from b2p.manifests import Level
from pydantic import ValidationError

SHARE = np.ones((4, 1, 4))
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
    assert "1 (80% interval 0 to 2)" in uncapped_line(ok, ok, ok)
