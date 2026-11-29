"""These tests check the Phase S spatial validation (Step 2 session D, team lead
2026-11-28; 06-DESIGN D-1.9; protocol validation_rule): leave-county-out and
leave-region-out folds over all 67 counties with parcel shares, the held-out alpha
shrinkage, the Kupiec coverage test, MASE in the rolling backtest, and the fold
scoring on synthetic backtests of 67 counties (a planted north-south miscalibration
is found by the queen family, calibrated noise is not). Every count is synthetic.
"""

import json
from pathlib import Path

import numpy as np
import pytest
from b2p import analyses, fit_pool, folds, hazard, moran, protocol, rolling, states

PACK = states.active()
FIPS = [c.fips for c in PACK.counties]
REGIONS = dict(PACK.county_region)
PARCELS = {f: 1000 + 37 * i for i, f in enumerate(FIPS)}  # synthetic counts
C = moran.read_counties()
QUEEN = moran.queen(C)
KNN = moran.knn(C)


def test_the_code_constants_are_the_registered_rule() -> None:
    r = protocol.validation_rule()
    assert (r.permutations, r.knn, r.seed) == (moran.PERMUTATIONS, moran.KNN_K,
                                               folds.MORAN_SEED)  # fmt: skip
    assert (r.alpha, r.nominal_coverage, r.min_counties) == (
        folds.ALPHA,
        folds.NOMINAL,
        moran.MIN_COUNTIES,
    )


def test_leave_county_out_holds_out_67_of_67_once_with_shares() -> None:
    fs = folds.plan(folds.COUNTY, FIPS, REGIONS, PARCELS)
    assert len(fs) == 67
    folds.check_cover(fs, FIPS)
    total = sum(PARCELS.values())
    one = next(f for f in fs if f.held_out == ("12001",))
    assert one.parcel_share == pytest.approx(PARCELS["12001"] / total)
    assert len(one.train) == 66 and "12001" not in one.train


def test_leave_region_out_has_the_ten_councils() -> None:
    fs = folds.plan(folds.REGION, FIPS, REGIONS, PARCELS)
    assert len(fs) == 10
    folds.check_cover(fs, FIPS)
    nc = next(f for f in fs if f.id == "north-central-florida")
    assert "12001" in nc.held_out and len(nc.held_out) == 13
    assert not set(nc.train) & set(nc.held_out)


def test_one_county_gives_no_fold_and_bad_inputs_are_refused() -> None:
    assert folds.plan(folds.COUNTY, ["12001"], REGIONS, PARCELS) == []
    with pytest.raises(ValueError, match="parcel count"):
        folds.plan(folds.COUNTY, ["12001", "12003"], REGIONS, {"12001": 5})
    with pytest.raises(ValueError, match="twice"):
        folds.plan(folds.COUNTY, ["12001", "12001"], REGIONS, PARCELS)
    fs = folds.plan(folds.COUNTY, FIPS, REGIONS, PARCELS)
    with pytest.raises(ValueError, match="exactly once"):
        folds.check_cover(fs[:-1], FIPS)


def _alpha(n: int, seed: int = 5) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    a = rng.normal(-6.0, 1.0, size=(n, 3, 2))
    v = rng.uniform(0.05, 0.5, size=(n, 2))
    return a, v


def test_the_shrink_mask_of_every_county_is_the_pooled_fit() -> None:
    rpc = [REGIONS[f] for f in FIPS]
    a, v = _alpha(67)
    base = fit_pool.shrink_cells(a, v, rpc)
    same = fit_pool.shrink_cells(a, v, rpc, fit=np.ones(67, bool))
    assert all(
        np.array_equal(x, y, equal_nan=True) for x, y in zip(base, same, strict=True)
    )


def test_a_held_out_county_never_moves_the_others() -> None:
    rpc = [REGIONS[f] for f in FIPS]
    a, v = _alpha(67)
    fold = next(f for f in folds.plan(folds.COUNTY, FIPS, REGIONS, PARCELS)
                if f.held_out == ("12001",))  # fmt: skip
    mask = folds.train_mask(fold, FIPS)
    i = FIPS.index("12001")
    one, _ = fit_pool.shrink_cells(a, v, rpc, fit=mask)
    b = a.copy()
    b[i] += 3.0  # the held-out county's own data
    two, _ = fit_pool.shrink_cells(b, v, rpc, fit=mask)
    others = np.arange(67) != i
    assert np.array_equal(one[others], two[others])
    assert not np.array_equal(one[i], two[i])  # its own value still counts


def test_a_held_out_region_takes_the_state_prior() -> None:
    rpc = [REGIONS[f] for f in FIPS]
    a, v = _alpha(67)
    v[:] = 1e6  # little own data: the estimate is nearly its prior
    fold = next(f for f in folds.plan(folds.REGION, FIPS, REGIONS, PARCELS)
                if f.id == "south-florida")  # fmt: skip
    mask = folds.train_mask(fold, FIPS)
    out, w = fit_pool.shrink_cells(a, v, rpc, fit=mask)
    state = a[mask].mean(axis=0)
    for f in fold.held_out:
        j = FIPS.index(f)
        assert np.allclose(out[j], state, atol=1e-3) and (w[j] > 0.999).all()


def test_kupiec_lr_is_zero_at_the_nominal_rate_and_grows_away() -> None:
    at = analyses.binomial_coverage(80, 100, 0.8)
    assert at["kupiec_lr"] == pytest.approx(0.0, abs=1e-9) and at["kupiec_p"] == 1.0
    low = analyses.binomial_coverage(60, 100, 0.8)
    # -2 ln(0.8^60 0.2^40) + 2 ln(0.6^60 0.4^40), Kupiec 1995 eq. (6)
    want = -2 * (60 * np.log(0.8) + 40 * np.log(0.2)) + 2 * (
        60 * np.log(0.6) + 40 * np.log(0.4)
    )
    assert low["kupiec_lr"] == pytest.approx(want)
    assert low["kupiec_p"] < 1e-5 and low["exact_p"] < 1e-4
    full = analyses.binomial_coverage(10, 10, 0.8)  # 0 ln 0 = 0
    assert np.isfinite(full["kupiec_lr"]) and full["coverage"] == 1.0
    with pytest.raises(ValueError):
        analyses.binomial_coverage(11, 10, 0.8)


def test_the_rolling_cell_carries_its_median_and_scaled_error() -> None:
    rng = np.random.default_rng(1)
    s = rolling.score_cell(np.full(64, 50.0), nb_k=0.0, upb=1.0, y=60,
                           members=[40, 44, 48, 52, 56], rng=rng)  # fmt: skip
    assert abs(s.median - 50) <= 1
    assert s.scaled_error == pytest.approx(abs(60 - s.median) / 4.0)
    flat = rolling.score_cell(np.full(64, 5.0), nb_k=0.0, upb=1.0, y=5,
                              members=[3, 3, 3, 3, 3], rng=rng)  # fmt: skip
    assert flat.scaled_error is None


def _run(pits: dict[tuple[int, str], float]) -> dict:
    rows = []
    for t in (2020, 2021, 2022, 2023, 2024, 2025):
        cells = [{"class": c, "scored": True, "pit": pits[(t, c)],
                  "covered": 0.1 <= pits[(t, c)] <= 0.9, "scaled_error": 0.8}
                 for c in hazard.CLASSES]  # fmt: skip
        rows.append({"origin": t, "run": True, "cells": cells})
    return {"origins": rows}


def _runs(planted: bool, seed: int) -> dict[str, dict]:
    rng = np.random.default_rng(seed)
    north = {f: float(C.centroids[i, 1]) for i, f in enumerate(C.fips)}
    lo, hi = min(north.values()), max(north.values())
    out = {}
    for f in FIPS:
        tilt = (north[f] - lo) / (hi - lo)  # 0 south to 1 north
        pits = {}
        for t in (2020, 2021, 2022, 2023, 2024, 2025):
            for c in hazard.CLASSES:
                u = rng.random()
                pits[(t, c)] = (0.5 * u + 0.5 * tilt) if planted else u
        out[f] = _run(pits)
    return out


def test_the_fold_score_finds_a_planted_pattern_only() -> None:
    fs = folds.plan(folds.COUNTY, FIPS, REGIONS, PARCELS)
    clean = folds.score(fs, _runs(False, 3), queen=QUEEN, knn=KNN, permutations=999)
    planted = folds.score(fs, _runs(True, 3), queen=QUEEN, knn=KNN, permutations=999)
    assert clean["coverage"]["cells"] == 67 * 6 * 4
    assert not any(v["clustered"] for v in clean["moran"]["queen"].values())
    assert all(v["clustered"] for v in planted["moran"]["queen"].values())
    assert all(v["clustered"] for v in planted["moran"]["knn_check"].values())
    assert len(planted["moran"]["queen"]) == 8  # 4 classes x 2 blocks
    assert clean["mase"]["pooled"]["mase"] == pytest.approx(0.8)
    assert clean["moran"]["analysis"] == "residual_moran@1.0.0"


def test_the_parcel_weighted_coverage_uses_the_fold_shares() -> None:
    fs = folds.plan(folds.REGION, FIPS, REGIONS, PARCELS)
    got = folds.score(fs, _runs(False, 4), queen=QUEEN, knn=KNN, permutations=99)
    want = sum(p["parcel_share"] * p["coverage"] for p in got["folds"])
    assert got["coverage_parcel_weighted"] == pytest.approx(want)
    assert sum(p["parcel_share"] for p in got["folds"]) == pytest.approx(1.0)


def test_run_folds_refits_each_fold_and_refuses_a_wrong_return() -> None:
    fs = folds.plan(folds.REGION, FIPS, REGIONS, PARCELS)
    runs = _runs(False, 5)
    seen = []

    def refit(f: folds.Fold) -> dict:
        seen.append(f.id)
        return {c: runs[c] for c in f.held_out}

    got = folds.run_folds(fs, refit, queen=QUEEN, knn=KNN, permutations=99)
    assert sorted(seen) == sorted(f.id for f in fs) and got["kind"] == folds.REGION
    with pytest.raises(ValueError, match="held-out"):
        folds.run_folds(fs, lambda f: {}, queen=QUEEN, knn=KNN, permutations=99)


def test_the_cli_writes_the_plan_on_the_server_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from b2p import cli

    src = tmp_path / "parcels.json"
    src.write_text(json.dumps({"12001": 10, "12003": 30}))
    out = tmp_path / "plan.json"
    argv = [
        "fit",
        "folds",
        "--kind",
        "county",
        "--parcels",
        str(src),
        "--out",
        str(out),
    ]
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with pytest.raises(ValueError, match="A3"):
        cli.main(argv)
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    assert cli.main(argv) == 0
    got = json.loads(out.read_text())
    assert [f["held_out"] for f in got["folds"]] == [["12001"], ["12003"]]
    assert got["folds"][0]["parcel_share"] == pytest.approx(0.25)
    src.write_text(json.dumps({"12001": 10}))
    monkeypatch.delenv("B2P_STATEWIDE")
    assert cli.main(argv) == 2  # Alachua alone: no fold
