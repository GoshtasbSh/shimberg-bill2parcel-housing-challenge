"""These tests check b2p.fit_pool, the pooled fit step of Phase S (Step 2 session B,
team lead 2026-11-28, protocol pool_rule 1.0.0): the ANOVA shock shares, the shared
shock sd and beta cap, the county to RPC to state shrinkage of alpha, the pool and
shrink steps on planted county files, and that a one-county fit is left as it was.
Every number is planted; nothing reads real data.
"""

import argparse
import dataclasses
import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from b2p import cli, fitted, protocol
from b2p import fit_pool as fp
from b2p import fit_write as fw
from b2p.hazard import CLASSES
from b2p.sales import shrink_weight
from test_fitted import METHOD, POINTS, planted

N = 16 * POINTS
YEARS = [2016, 2017, 2018, 2019]
REGIONS = {"12001": "north-central", "12003": "northeast", "12007": "north-central"}


# --- ANOVA shares ---------------------------------------------------------------------


def _panel(n_rpc: int, per: int, t: int, var: tuple[float, float, float],
           seed: int = 7) -> tuple[dict[str, Any], dict[str, str]]:  # fmt: skip
    rng = np.random.default_rng(seed)
    s = rng.normal(0, math.sqrt(var[0]), t)
    logs, regions = {}, {}
    for r in range(n_rpc):
        rr = rng.normal(0, math.sqrt(var[1]), t)
        for j in range(per):
            c = f"{12000 + 2 * (r * per + j) + 1}"
            logs[c] = 5.0 + rng.normal() + s + rr + rng.normal(0, math.sqrt(var[2]), t)
            regions[c] = f"r{r}"
    return logs, regions


def test_the_shares_recover_planted_variance_components() -> None:
    got = np.zeros(3)
    reps = 20
    for k in range(reps):
        logs, regions = _panel(10, 6, 40, (0.04, 0.02, 0.04), seed=k)
        sh, info = fp.anova_shares(logs, regions)
        assert abs(sum(sh) - 1.0) < 1e-12 and min(sh) >= 0
        got += np.asarray(sh) / reps
    assert np.allclose(got, [0.4, 0.2, 0.4], atol=0.06)


def test_county_noise_alone_gives_almost_all_to_the_county() -> None:
    logs, regions = _panel(10, 6, 30, (0.0, 0.0, 0.05))
    sh, _ = fp.anova_shares(logs, regions)
    assert sh[2] > 0.85


def test_one_county_or_one_year_is_not_identified() -> None:
    logs, regions = _panel(1, 1, 5, (0.1, 0.1, 0.1))
    assert fp.anova_shares(logs, regions)[0] == [0.0, 0.0, 1.0]
    logs, regions = _panel(3, 3, 1, (0.1, 0.1, 0.1))
    assert fp.anova_shares(logs, regions)[0] == [0.0, 0.0, 1.0]


def test_a_county_with_a_zero_year_is_left_out() -> None:
    logs, regions = _panel(4, 3, 6, (0.02, 0.01, 0.03))
    bad = next(iter(logs))
    logs[bad] = logs[bad].copy()
    logs[bad][2] = np.nan
    sh, info = fp.anova_shares(logs, regions)
    assert info["left_out"] == [bad] and info["counties_used"] == 11
    rest = {c: v for c, v in logs.items() if c != bad}
    assert sh == fp.anova_shares(rest, regions)[0]


# --- shock sd, beta cap, sampling variance --------------------------------------------


def test_the_pooled_sd_is_the_root_of_the_weighted_mean_variance() -> None:
    assert fp.pooled_sd([0.787397159735705], [500.0]) == 0.787397159735705
    got = fp.pooled_sd([0.3, 0.6, math.nan], [1.0, 3.0, 9.0])
    assert got == pytest.approx(math.sqrt((0.09 + 3 * 0.36) / 4), rel=1e-15)
    with pytest.raises(ValueError):
        fp.pooled_sd([math.nan, math.nan], [1.0, 1.0])


def test_the_sampling_variance_is_the_nb_variance_of_the_log_mean() -> None:
    b = np.array([[10.0, 0.0, 4.0], [30.0, 0.0, 4.0]])
    v = fp.sampling_var(b, np.array([0.5, 0.2, np.nan]))
    assert v[0] == pytest.approx((1 / 20 + 0.5) / 2)
    assert math.isinf(v[1])  # no history
    assert v[2] == pytest.approx((1 / 4) / 2)  # NaN k: Poisson


# --- alpha shrinkage ------------------------------------------------------------------


def _cells(values: list[float], var: list[float]) -> tuple[Any, Any]:
    a = np.asarray(values, dtype=float)[:, None, None]
    v = np.asarray(var, dtype=float)[:, None]
    return a, v


def test_equal_counties_are_left_where_they_are() -> None:
    a, v = _cells([-3.0, -3.0, -3.0], [0.1, 0.2, 0.3])
    out, w = fp.shrink_cells(a, v, ["r1", "r1", "r2"])
    assert np.array_equal(out, a)


def test_a_noisy_county_moves_to_its_rpc_and_a_precise_one_stays() -> None:
    rpc = ["r1", "r1", "r1", "r2", "r2", "r2"]
    a, v = _cells(
        [-2.0, -3.0, -4.0, -5.0, -6.0, -7.0], [1e-6, 50.0, 0.1, 0.1, 0.1, 0.1]
    )
    out, w = fp.shrink_cells(a, v, rpc)
    assert out[0, 0, 0] == pytest.approx(-2.0, abs=1e-4)
    assert w[1, 0, 0] > 0.8 and w[0, 0, 0] < 1e-4
    assert ((w >= 0) & (w <= 1)).all()


def test_the_weight_is_the_sales_saipe_weight() -> None:
    a, v = _cells([-2.0, -3.0, -4.5, -6.0], [0.3, 0.3, 0.3, 0.3])
    out, w = fp.shrink_cells(a, v, ["r", "r", "r", "r"])
    d = a[:, 0, 0]
    tau = max(0.0, float(np.var(d, ddof=1)) - 0.3)
    assert np.allclose(w[:, 0, 0], shrink_weight(np.full(4, 0.3), tau))


def test_a_zero_history_cell_takes_the_rpc_value() -> None:
    a, v = _cells([-3.0, -3.4, -math.inf, -6.0], [0.1, 0.1, 0.1, 0.1])
    out, w = fp.shrink_cells(a, v, ["r1", "r1", "r1", "r2"])
    assert math.isfinite(out[2, 0, 0]) and w[2, 0, 0] == 1.0
    assert -3.4 <= out[2, 0, 0] <= -3.0
    a, v = _cells([-3.0, -3.4, -4.0], [0.1, math.inf, 0.1])
    out, _ = fp.shrink_cells(a, v, ["r1", "r1", "r1"])
    assert math.isfinite(out[1, 0, 0]) and out[1, 0, 0] != -3.4


def test_unfit_stays_unfit_and_no_history_anywhere_stays_minus_inf() -> None:
    a, v = _cells([-3.0, math.nan, -3.5], [0.1, 0.1, 0.1])
    out, w = fp.shrink_cells(a, v, ["r1", "r1", "r1"])
    assert math.isnan(out[1, 0, 0]) and w[1, 0, 0] == 0.0
    a, v = _cells([-math.inf, -math.inf], [math.inf, math.inf])
    out, _ = fp.shrink_cells(a, v, ["r1", "r2"])
    assert np.isneginf(out).all()


def test_each_draw_is_shrunk_on_its_own() -> None:
    rng = np.random.default_rng(3)
    a = rng.normal(-4, 1, size=(7, 32, 4))
    v = rng.uniform(0.01, 1.0, size=(7, 4))
    rpc = ["a", "a", "b", "b", "b", "c", "c"]
    full = fp.shrink_cells(a, v, rpc)[0]
    for lo, hi in ((0, 1), (5, 19), (19, 32)):
        assert np.array_equal(fp.shrink_cells(a[:, lo:hi], v, rpc)[0], full[:, lo:hi])


# --- pool and shrink on planted files -------------------------------------------------


def _protocol(tmp: Path) -> tuple[Path, Path]:
    text = (
        "version: 1\npool_rule:\n  version: 1.1.0\n  label: planted\n"
        "  shock_sd: planted\n  shock_shares: planted\n  beta_cap: planted\n"
        "  class_dispersion: planted\n  own_sd_not_found: planted\n"
        f"  alpha_shrinkage: planted\nbeta_floor:\n  {METHOD}:\n    e0: 0.12\n"
    )  # fmt: skip
    path = tmp / "protocol.yaml"
    path.write_text(text, encoding="utf-8")
    sha = tmp / "protocol.sha256"
    sha.write_text(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  protocol.yaml\n",
                   encoding="utf-8")  # fmt: skip
    return path, sha


def _rows(base: float) -> list[list[float]]:
    a = base - 0.01 * np.arange(N)[:, None] - np.arange(len(CLASSES))[None, :]
    a[:, 2] = -np.inf
    return list(a.tolist())


def _county(
    fips: str, base: float, cap: float, sd: float, **over: Any
) -> fitted.Fitted:
    keys = [repr(0.0), repr(cap / 2), repr(cap)]
    rows = _rows(base)
    sm = np.asarray(rows)
    sm[:, 2] = -np.inf
    body: dict[str, Any] = {
        "county_fips": fips,
        "alpha": {fips: dict(zip(CLASSES, [base, base - 1, -math.inf, base - 3],
                                 strict=True))},  # fmt: skip
        "alpha_draws": {fips: rows},
        "shock_sd": sd,
        "labels": [f"planted fixture, fit years {YEARS[0]}-{YEARS[-1]}"],
        "fit_counties": [fips],
        "alpha_draws_by_beta": {k: {fips: _rows(base - i * 0.1)} if i else
                                {fips: rows} for i, k in enumerate(keys)},
        "beta_sweep_label": fitted.SWEEP_LABEL,
        "alpha_pooled_2_4_by_beta": {k: {fips: [base - 1.5] * N} for k in keys},
        "pooled_2_4_label": fitted.POOLED_LABEL,
        "alpha_smooth_by_beta": {k: {fips: sm.tolist()} for k in keys},
        "smooth_label": fitted.SMOOTH_LABEL,
    }  # fmt: skip
    body.update(over)
    return planted(**body)


def _bps(path: Path, units: dict[str, float]) -> Path:
    cols = ("year", "county_fips", "structure", "bldgs", "units")
    rows: dict[str, list[Any]] = {k: [] for k in cols}
    rng = np.random.default_rng(11)
    for c, u in units.items():
        for y in YEARS:
            for s, share, upb in (
                ("1-unit", 0.6, 1),
                ("2-units", 0.05, 2),
                ("3-4 units", 0.05, 3),
                ("5+ units", 0.3, 40),
            ):
                n = u * share * float(rng.uniform(0.7, 1.3))
                rows["year"].append(y)
                rows["county_fips"].append(c)
                rows["structure"].append(s)
                rows["units"].append(n)
                rows["bldgs"].append(n / upb)
    out = path / "permits-bps.parquet"
    pq.write_table(pa.table(rows), out)
    return out


@pytest.fixture
def stage1(tmp_path: Path) -> dict[str, Any]:
    proto = _protocol(tmp_path)
    folder = tmp_path / "s1"
    files = [_county("12001", -4.0, 1.0, 0.8), _county("12003", -5.0, 0.8, 0.4),
             _county("12007", -4.5, 1.2, 0.6)]  # fmt: skip
    paths = [fitted.write(f, folder, *proto) for f in files]
    bps = _bps(tmp_path, {"12001": 1500.0, "12003": 60.0, "12007": 40.0})
    return {"paths": paths, "proto": proto, "bps": bps, "tmp": tmp_path}


def _pool(stage1: dict[str, Any], paths: list[Path] | None = None) -> fp.Pool:
    path, sha = stage1["proto"]
    return fp.pool(paths or stage1["paths"], stage1["bps"], REGIONS,
                   protocol_path=path, sha_path=sha, allow_planted=True)  # fmt: skip


def test_the_pool_holds_one_sd_one_cap_and_the_shares(stage1: dict[str, Any]) -> None:
    p = _pool(stage1)
    assert p.counties == ["12001", "12003", "12007"] and p.years == YEARS
    assert p.beta_cap == 0.8  # the smallest county cap
    w = p.details["weights"]
    want = math.sqrt((w["12001"] * 0.64 + w["12003"] * 0.16 + w["12007"] * 0.36)
                     / sum(w.values()))  # fmt: skip
    assert p.shock_sd == pytest.approx(want, rel=1e-14)
    assert abs(sum(p.shares) - 1.0) < 1e-12 and min(p.shares) >= 0
    assert p.pool_rule == "1.1.0" and p.draws_points == POINTS
    out = fp.write_pool(p, stage1["tmp"] / "pool.json")
    assert fp.read_pool(out) == p


def test_a_one_county_pool_keeps_its_own_settings(stage1: dict[str, Any]) -> None:
    p = _pool(stage1, stage1["paths"][:1])
    assert (p.shock_sd, p.shares, p.beta_cap) == (0.8, [0.0, 0.0, 1.0], 1.0)


def test_files_that_differ_in_draws_are_refused(stage1: dict[str, Any]) -> None:
    other = fitted.write(_county("12005", -4.0, 1.0, 0.5, draws_seed=1),
                         stage1["tmp"] / "s1", *stage1["proto"])  # fmt: skip
    with pytest.raises(ValueError, match="draws_seed"):
        _pool(stage1, [*stage1["paths"], other])


def test_the_pool_needs_a_registered_pool_rule(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text("version: 1\n", encoding="utf-8")
    sha = tmp_path / "p.sha256"
    sha.write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "  p.yaml\n",
                   encoding="utf-8")  # fmt: skip
    with pytest.raises(ValueError, match="no pool_rule"):
        protocol.pool_rule(path, sha)
    assert protocol.pool_rule() == "1.1.0"  # the real, registered protocol


def _stage2(stage1: dict[str, Any], p: fp.Pool) -> list[fitted.Fitted]:
    base = {"12001": -4.0, "12003": -5.0, "12007": -4.5}
    return [_county(c, base[c], p.beta_cap, p.shock_sd, shock_shares=p.shares,
                    fit_counties=p.counties,
                    shock_shares_label=fp.SHARES_LABEL)
            for c in p.counties]  # fmt: skip


def test_shrink_writes_valid_files_with_shrunk_alpha(stage1: dict[str, Any]) -> None:
    p = _pool(stage1)
    files = _stage2(stage1, p)
    names = [f"{c}-x.json" for c in p.counties]
    out, info = fp.shrink_files(files, p, stage1["bps"], REGIONS, names)
    assert info["shrunk"]
    for f, g in zip(files, out, strict=True):
        path = fitted.write(g, stage1["tmp"] / "s3", *stage1["proto"])
        back = fitted.load(g.county_fips, path.stem.split("-", 1)[1], path.parent,
                           *stage1["proto"], allow_planted=True)  # fmt: skip
        assert back.alpha_array().shape == f.alpha_array().shape
        assert back.notes["unshrunk_file"] == f"{g.county_fips}-x.json"
        assert np.isneginf(
            np.asarray(back.alpha_smooth_by_beta["0.0"][g.county_fips])[:, 2]
        ).all()  # the 3-4 smooth column stays -inf
    # the small, noisy counties move more than Alachua, which has the most history
    move = {
        g.county_fips: float(
            np.abs(g.alpha_array()[:, 0] - f.alpha_array()[:, 0]).mean()
        )
        for f, g in zip(files, out, strict=True)
    }
    assert move["12001"] < move["12003"] and move["12001"] < move["12007"]


def test_a_one_county_shrink_returns_the_file_unchanged(stage1: dict[str, Any]) -> None:
    p = _pool(stage1, stage1["paths"][:1])
    f = _county("12001", -4.0, 1.0, 0.8)
    out, info = fp.shrink_files([f], p, stage1["bps"], REGIONS, ["12001-x.json"])
    assert out == [f] and not info["shrunk"]


def test_shrink_refuses_files_not_refitted_under_the_pool(
    stage1: dict[str, Any],
) -> None:
    p = _pool(stage1)
    files = [dataclasses.replace(f, shock_sd=0.1) for f in _stage2(stage1, p)]
    with pytest.raises(ValueError, match="not refitted under the pool"):
        fp.shrink_files(files, p, stage1["bps"], REGIONS, ["a", "b", "c"])


# --- the one-county file is unchanged; the stage-2 file carries the pool ------------


def _assemble(pool: Any = None) -> fitted.Fitted:
    a = np.asarray(_rows(-4.0))[:, None, :]
    by = {repr(0.0): a, repr(0.5): a - 0.1}
    return fw.assemble(county="12001", by_beta=by,
                       pooled={k: v[:, :, 1] for k, v in by.items()},
                       smooth_by=by, seed=42, points=POINTS, shock_sd=0.8,
                       shock_sd_by_class=[0.3, 0.9, math.nan, 1.0],
                       target_new_plat=[1.0, 0.0, 0.0, 2.0], nb_k=[0.1] * 4,
                       upb=[1.0, 2.0, 3.0, 40.0],
                       rho_y={"pooled": 0.0, "by_class": [0.0] * 4},
                       e_prior_high=0.47, data_lock_sha="a" * 64, code_sha="b" * 40,
                       pool=pool, own_shock_sd=0.8)  # fmt: skip


def _pool_of(counties: list[str]) -> fp.Pool:
    return fp.Pool(counties=counties, shock_sd=0.8,
                   shares=[0.2, 0.1, 0.7] if len(counties) > 1 else [0.0, 0.0, 1.0],
                   beta_cap=0.5, years=YEARS, draws_seed=42, draws_points=POINTS,
                   e_to_beta=[[0.0, 0.0], [0.47, 0.0]], files=[], details={},
                   protocol_sha="c" * 64, pool_rule="1.1.0")  # fmt: skip


@pytest.mark.filterwarnings("ignore:Mean of empty slice")
def test_a_one_county_pool_assembles_the_same_bytes() -> None:
    sha = "d" * 64
    assert fitted._bytes(_assemble(_pool_of(["12001"])), sha) == fitted._bytes(
        _assemble(), sha
    )


@pytest.mark.filterwarnings("ignore:Mean of empty slice")
def test_a_pooled_file_carries_the_shares_counties_and_label() -> None:
    f = _assemble(_pool_of(["12001", "12003"]))
    assert f.shock_shares == [0.2, 0.1, 0.7] and f.fit_counties == ["12001", "12003"]
    assert f.shock_shares_label == fp.SHARES_LABEL and f.shock_sd_label == fp.SD_LABEL
    assert f.notes["own_shock_sd"] == repr(0.8)
    assert any("pooled fit of 2 counties" in x for x in f.labels)
    fitted._check_shares(f)


# --- command line ---------------------------------------------------------------------


def test_the_commands_parse_and_only_alachua_pools_off_the_server(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    args = cli.build_parser().parse_args(
        ["fit", "pool", "--files", "a/12003-x.json", "--out", str(tmp_path / "p.json")]
    )
    assert args.action == "pool" and args.files == ["a/12003-x.json"]
    with pytest.raises(ValueError, match="Alachua only"):
        fp.cli_pool(args)
    args = cli.build_parser().parse_args(
        ["fit", "write-fitted", "--pairs", "p.json", "--pool", "pool.json"]
    )
    assert args.pool == Path("pool.json")
    args = cli.build_parser().parse_args(
        ["fit", "shrink", "--pool", "p.json", "--files", "x.json"]
    )
    assert isinstance(args, argparse.Namespace) and args.action == "shrink"


def test_the_shrunk_files_pass_the_one_per_run_check_of_hazard_run(
    stage1: dict[str, Any],
) -> None:
    from b2p import hazard_run

    p = _pool(stage1)
    out, _ = fp.shrink_files(_stage2(stage1, p), p, stage1["bps"], REGIONS,
                             ["a", "b", "c"])  # fmt: skip
    params = [hazard_run.params_of(f, n=N, seed=f.draws_seed, points=POINTS,
                                   option_rule="smooth_max@2.0.0")
              for f in out]  # fmt: skip
    first = params[0]
    for q in params[1:]:
        assert (q.e_to_beta, q.shares, q.shock_sd) == (
            first.e_to_beta,
            first.shares,
            first.shock_sd,
        )
        assert [b for b, _ in q.alpha_by_beta or ()] == [
            b for b, _ in first.alpha_by_beta or ()
        ]


# --- D3 and D4 (team lead 2026-12-03, pool_rule 1.1.0) --------------------------------


def test_the_pool_measures_a_class_some_county_could_not(
    stage1: dict[str, Any],
) -> None:
    nan = math.nan
    k = dict(zip(CLASSES, [0.1, nan, 0.2, 0.3], strict=True))
    rho = {"pooled": 0.1, "by_class": dict(zip(CLASSES, [0.1, nan, 0.2, 0.3],
                                               strict=True))}  # fmt: skip
    small = fitted.write(_county("12005", -5.5, 1.0, 0.5, nb_k=k, rho_y=rho),
                         stage1["tmp"] / "s1", *stage1["proto"])  # fmt: skip
    p = _pool(stage1, [*stage1["paths"], small])
    two = CLASSES[1]
    assert set(p.nb_k_by_class) == {two} and set(p.rho_y_by_class) == {two}
    files = [fitted.load(*q.stem.split("-", 1), q.parent, *stage1["proto"],
                         allow_planted=True) for q in stage1["paths"]]  # fmt: skip
    data = fp.read_bps(stage1["bps"], [f.county_fips for f in files], YEARS)
    w = [float(data[f.county_fips]["bldgs"][:, 1].sum()) for f in files]
    want = sum(wi * f.nb_k[two] for wi, f in zip(w, files, strict=True)) / sum(w)
    assert p.nb_k_by_class[two] == pytest.approx(want, rel=1e-12)
    assert fp.read_pool(fp.write_pool(p, stage1["tmp"] / "pool.json")) == p


def test_a_county_with_no_own_sd_is_left_out_of_the_shared_sd(
    stage1: dict[str, Any],
) -> None:
    from b2p.fit_write import OWN_SD_LABEL, OWN_SD_NOT_FOUND

    without = _pool(stage1)
    flat = fitted.write(_county("12005", -5.5, 1.0, 0.0,
                                notes={OWN_SD_NOT_FOUND: OWN_SD_LABEL}),
                        stage1["tmp"] / "s1", *stage1["proto"])  # fmt: skip
    p = _pool(stage1, [*stage1["paths"], flat])
    assert p.counties == ["12001", "12003", "12005", "12007"]
    w = p.details["weights"]
    want = math.sqrt((w["12001"] * 0.64 + w["12003"] * 0.16 + w["12007"] * 0.36)
                     / (w["12001"] + w["12003"] + w["12007"]))  # fmt: skip
    assert p.shock_sd == pytest.approx(want, rel=1e-14)
    assert without.shock_sd == pytest.approx(want, rel=1e-14)
    with pytest.raises(ValueError, match="no fit county has its own shock sd"):
        _pool(stage1, [flat])


def test_class_value_weights_by_buildings_and_skips_nan() -> None:
    assert fp.class_value([1.0, math.nan, 3.0], [1.0, 5.0, 3.0]) == 2.5
    assert fp.class_value([1.0, 3.0], [0.0, 0.0]) == 2.0
    assert fp.class_value([math.nan], [4.0]) is None


def test_the_shares_never_go_below_zero_by_rounding() -> None:
    # 2026-12-03: with no county component, 1 - a - b was -2.8e-17 and read_pool
    # refused the pool.
    logs = {
        "a": np.log([10.0, 20, 40, 10]),
        "b": np.log([12.0, 25, 50, 12]),
        "c": np.log([30.0, 15, 60, 30]),
        "d": np.log([33.0, 17, 66, 33]),
    }
    shares, _ = fp.anova_shares(logs, {"a": "r1", "b": "r1", "c": "r2", "d": "r2"})
    assert min(shares) >= 0 and abs(sum(shares) - 1.0) <= 1e-12


def test_a_sweep_below_1e_4_loads_back_rising(tmp_path: Path) -> None:
    """The file is written with sorted keys, and a beta under 1e-4 prints as
    '7.5e-05', which sorts after '0.00015' as text. Load reads the sweep back in
    numeric order, so the file and its pool are accepted (Clay, live run
    2026-12-08)."""
    proto = _protocol(tmp_path)
    path = fitted.write(_county("12019", -4.0, 1.5e-4, 0.5), tmp_path / "s1", *proto)
    text = path.read_text(encoding="utf-8")
    assert text.index('"0.00015"') < text.index('"7.5e-05"')  # text order on disk
    back = fitted.load("12019", path.stem.split("-", 1)[1], path.parent, *proto,
                       allow_planted=True)  # fmt: skip
    want = [repr(0.0), repr(7.5e-05), repr(1.5e-04)]
    assert back.alpha_draws_by_beta is not None
    assert list(back.alpha_draws_by_beta) == want
    assert list(back.alpha_pooled_2_4_by_beta or {}) == want
    assert list(back.alpha_smooth_by_beta or {}) == want
    other = fitted.write(_county("12003", -5.0, 1.5e-4, 0.4), tmp_path / "s1", *proto)
    bps = _bps(tmp_path, {"12019": 900.0, "12003": 60.0})
    p = fp.pool([path, other], bps, REGIONS, protocol_path=proto[0],
                sha_path=proto[1], allow_planted=True)  # fmt: skip
    assert sorted(p.counties) == ["12003", "12019"]
