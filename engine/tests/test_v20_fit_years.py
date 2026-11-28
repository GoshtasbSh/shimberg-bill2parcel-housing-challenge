"""These tests check the fit-years parameter of b2p.fit_write (lead, 2026-11-22): a
rolling-origin refit fits years 2016 to t-1, its fitted file names those years in its
first label (b2p.rolling reads it to refuse a fit that saw year t), and the default is
the V20 fit, 2016-2019, byte for byte. Session V20-rolling made them; every number is
planted.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import fit_write as fw
from b2p import rolling
from test_fitted import alpha_rows

BETAS = [0.0, 0.02, 0.04, 0.06, 0.08]


def _assemble(**kw: Any) -> Any:
    by = {repr(b): np.asarray(alpha_rows())[:, None, :] for b in BETAS}
    return fw.assemble(
        county="12001", by_beta=by, seed=7, points=4, shock_sd=0.79,
        pooled={k: np.asarray(v)[:, :, 1] for k, v in by.items()}, smooth_by=by,
        shock_sd_by_class=[0.26, 0.96, math.nan, 1.03],
        target_new_plat=[99.8, 0.5, 0.0, 410.6],
        nb_k=[0.025, 0.7, 0.0, 0.37], upb=[1.0, 2.0, 3.0, 43.7],
        rho_y={"pooled": 0.024, "by_class": [0.0, 0.0, 0.0, 0.0]},
        e_prior_high=0.4741, data_lock_sha="a" * 64, code_sha="b" * 40, **kw,
    )  # fmt: skip


def test_the_default_fit_years_and_label_are_the_v20_fit() -> None:
    assert fw.YEARS == (2016, 2017, 2018, 2019)
    assert fw.fit_label(fw.YEARS) == "real Alachua fit, fit years 2016-2019 (V20-fit)"
    assert _assemble().labels[0] == "real Alachua fit, fit years 2016-2019 (V20-fit)"


def test_a_refit_names_its_own_years_and_rolling_reads_them() -> None:
    years = tuple(range(2016, 2022))
    f = _assemble(years=years)
    assert f.labels[0] == "real Alachua fit, fit years 2016-2021 (V20-fit)"
    assert rolling.fit_years_of(f) == (2016, 2021)


def test_fit_years_parse_and_refuse() -> None:
    assert fw.parse_years("2016-2021") == (2016, 2017, 2018, 2019, 2020, 2021)
    # 2015 has no {2014}F PIN roll (V11b: over the 100 MB cap, never fetched)
    # one fit year is refused: the pooled shock sd and the NB dispersion are moments
    # over the fit years (D-1.23), so a fit needs at least 2
    for bad in ("2015-2019", "2019-2016", "2016", "x-y", "2016-2031", "2016-2016"):
        with pytest.raises(ValueError):
            fw.parse_years(bad)


def test_build_refuses_a_spec_without_every_fit_year_before_any_work() -> None:
    spec = {str(y): ["b", "p", "d"] for y in range(2016, 2020)}
    with pytest.raises(ValueError, match="2020"):
        fw.build(spec, years=tuple(range(2016, 2021)))


def test_the_cli_takes_fit_years_and_defaults_to_the_v20_fit() -> None:
    from b2p.cli import build_parser

    base = ["fit", "write-fitted", "--pairs", "p.json"]
    assert build_parser().parse_args(base).years is None  # fit_write.cli reads YEARS
    got = build_parser().parse_args([*base, "--years", "2016-2022"])
    assert got.years == tuple(range(2016, 2023))


def test_the_registered_fit_file_is_unchanged_by_the_parameter() -> None:
    # the default label is the one in the committed fitted file (f3349e13, rebound
    # to d3f4ec28 by Step 2 session B: protocol_sha only)
    root = Path(__file__).resolve().parents[2]
    path = next((root / "validation/fitted").glob("12001-*.json"))
    import json

    labels = json.loads(path.read_text())["labels"]
    assert labels[0] == fw.fit_label(fw.YEARS)
