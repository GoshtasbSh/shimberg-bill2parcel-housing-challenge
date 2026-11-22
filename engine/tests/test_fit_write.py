"""These tests check b2p.fit_write, the writer of the real fitted-parameter file (lead
GO
V20-fit 2026-11-16; schema agreed with V21): alpha per draw at the registered beta
point and refitted per draw at every beta of the registered sweep, so the BPS target
is matched at each beta, and the by-beta fields of b2p.fitted. Session V20 made them;
every number is planted.
"""

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from b2p import fit, fitted, protocol
from b2p import fit_write as fw
from b2p.hazard import CLASSES
from b2p.options import R_DEV_CLASSES
from test_fit_floor import neutral, pair, target_of
from test_fitted import METHOD, _protocol, alpha_rows, planted

BETAS = [0.0, 0.02, 0.04, 0.06, 0.08]


def test_alpha_by_beta_matches_the_target_at_every_beta_and_draw() -> None:
    base, _ = pair(seed=3, lots=60)
    u = neutral(4)
    t = target_of(base, 0.05)
    got = fw.alpha_by_beta(base, u, t, 0.0, BETAS)
    assert list(got) == [repr(b) for b in BETAS]
    ok = t > 0
    for b in BETAS:
        a = got[repr(b)]
        assert a.shape == (4, 1, len(CLASSES))
        units = fit.annual_units(fit.picked(base, u), a, np.full(4, b), 0.0)
        assert np.all(np.abs(units[:, ok] - t[ok]) <= 1e-9 * t[ok])
    assert not np.allclose(got["0.0"][:, 0, ok[0]], got["0.08"][:, 0, ok[0]])


def test_the_sweep_betas_are_the_registered_rule() -> None:
    rule = protocol.beta_rule()
    betas = fw.sweep_betas(rule, 0.0809)
    assert betas[0] == 0.0 and len(betas) == rule.sweep_points
    assert betas == pytest.approx(np.linspace(0, 0.0809, 5).tolist())


def _by_beta(n: int = 64, keys: list[float] | None = None) -> dict[str, Any]:
    keys = BETAS if keys is None else keys
    return {repr(b): {"12001": alpha_rows(n)} for b in keys}


def test_a_real_file_needs_the_beta_sweep(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    f = planted(planted=False)
    with pytest.raises(ValueError, match="alpha_draws_by_beta"):
        fitted.write(f, tmp_path / "fitted", path, sha)


def test_the_by_beta_fields_round_trip(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    f = planted(alpha_draws_by_beta=_by_beta(), beta_sweep_label=fitted.SWEEP_LABEL)
    out = fitted.write(f, tmp_path / "fitted", path, sha)
    got = fitted.load("12001", out.stem.split("-")[1], tmp_path / "fitted", path, sha,
                      allow_planted=True)  # fmt: skip
    assert got.alpha_draws_by_beta is not None
    assert list(got.alpha_draws_by_beta) == [repr(b) for b in BETAS]
    a = np.asarray(got.alpha_draws_by_beta["0.0"]["12001"], dtype=float)
    assert np.array_equal(a, got.alpha_array(), equal_nan=True)


@pytest.mark.parametrize(
    ("by", "match"),
    [
        (_by_beta(keys=[0.0, 0.04, 0.02, 0.06, 0.08]), "rising"),
        (_by_beta(keys=[0.0, 0.02, -0.04, 0.06, 0.08]), ">= 0"),
        (_by_beta(n=63), "rows"),
        ({repr(b): {"12003": alpha_rows()} for b in BETAS}, "county"),
        ({"x": {"12001": alpha_rows()}}, "float"),
    ],
)
def test_bad_by_beta_fields_are_refused(
    tmp_path: Path, by: dict[str, Any], match: str
) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    f = planted(alpha_draws_by_beta=by, beta_sweep_label=fitted.SWEEP_LABEL)
    with pytest.raises(ValueError, match=match):
        fitted.write(f, tmp_path / "fitted", path, sha)


def test_the_zero_beta_rows_must_equal_alpha_draws(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    by = _by_beta()
    by["0.0"]["12001"][0][0] = -99.0
    f = planted(alpha_draws_by_beta=by, beta_sweep_label=fitted.SWEEP_LABEL)
    with pytest.raises(ValueError, match="alpha_draws"):
        fitted.write(f, tmp_path / "fitted", path, sha)


def test_the_cli_has_fit_write_fitted() -> None:
    from b2p.cli import build_parser

    args = build_parser().parse_args(
        ["fit", "write-fitted", "--pairs", "p.json", "--out", "x"]
    )
    assert args.command == "fit" and args.action == "write-fitted"
    assert args.pairs == Path("p.json") and args.out == Path("x")


def test_assemble_builds_a_valid_real_file(tmp_path: Path) -> None:
    by = {repr(b): np.asarray(alpha_rows())[:, None, :] for b in BETAS}
    f = fw.assemble(
        county="12001", by_beta=by, seed=7, points=4, shock_sd=0.79,
        pooled={k: np.asarray(v)[:, :, 1] for k, v in by.items()}, smooth_by=by,
        shock_sd_by_class=[0.26, 0.96, math.nan, 1.03],
        target_new_plat=[99.8, 0.5, 0.0, 410.6],
        nb_k=[0.025, 0.7, 0.0, 0.37], upb=[1.0, 2.0, 3.0, 43.7],
        rho_y={"pooled": 0.024, "by_class": [0.0, 0.0, 0.0, 0.0]},
        e_prior_high=0.4741, data_lock_sha="a" * 64, code_sha="b" * 40,
    )  # fmt: skip
    assert f.planted is False and f.beta_sweep_label == fitted.SWEEP_LABEL
    assert f.e_to_beta == [(0.0, 0.0), (0.4741, 0.0)]
    assert list(f.alpha_draws) == ["12001"]
    assert np.array_equal(np.asarray(f.alpha_draws["12001"]), np.asarray(alpha_rows()),
                          equal_nan=True)  # fmt: skip
    assert f.methods == {METHOD: fw.METHOD_LABEL, fw.SMOOTH_METHOD: fitted.SMOOTH_LABEL}
    fitted._check(f)  # a valid real file except the protocol binding


# --- strict JSON (lead, merge hold 2026-11-16) ----------------------------------------


def _bad_constant(name: str) -> None:
    raise ValueError(f"non-standard JSON constant {name}")


def test_an_unfit_cell_is_written_as_null_and_read_back_as_nan(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    f = planted(alpha_draws_by_beta=_by_beta(), beta_sweep_label=fitted.SWEEP_LABEL)
    out = fitted.write(f, tmp_path / "fitted", path, sha)
    text = out.read_text(encoding="utf-8")
    raw = json.loads(text, parse_constant=_bad_constant)  # strict: no NaN token
    assert '"NaN"' not in text and "NaN" not in text
    assert raw["alpha_draws"]["12001"][5][0] is None
    assert raw["alpha_draws_by_beta"]["0.0"]["12001"][5][0] is None
    assert raw["alpha_unfit_label"] == fitted.UNFIT_LABEL
    assert raw["schema"] == fitted.SCHEMA == 4
    got = fitted.load("12001", out.stem.split("-")[1], tmp_path / "fitted", path, sha,
                      allow_planted=True)  # fmt: skip
    assert np.array_equal(got.alpha_array(), np.asarray(alpha_rows()), equal_nan=True)
    assert math.isnan(got.alpha_draws["12001"][5][0])
    assert np.isneginf(got.alpha_array()[:, 2]).all()  # zero target keeps its text


def test_an_unfit_cell_gives_zero_units_never_nan() -> None:
    base, _ = pair(seed=3, lots=60)
    u = neutral(4)
    t = target_of(base, 0.05)
    a = fit.fit_alpha(fit.picked(base, u), u.beta, t, 0.0).alpha
    a[:, 0, 0] = math.nan  # class 0 unfit in every draw
    from b2p import hazard_draws as hd

    v = hd.with_alpha(u, a)
    units = fit.annual_units(fit.picked(base, v), v.alpha, v.beta, 0.0)
    assert np.isfinite(units).all()
    assert units.shape == (4, 1, len(CLASSES))  # draws x counties x classes
    assert (units[:, 0, 0] == 0.0).all()
    assert (units[:, 0, 2:] > 0).all()
    with pytest.raises(ValueError, match="NaN"):
        dataclasses.replace(u, alpha=a)  # the engine refuses a NaN alpha outright


def test_the_unfit_label_says_null_means_zero_units() -> None:
    assert "null" in fitted.UNFIT_LABEL and "0 units" in fitted.UNFIT_LABEL


# --- the pooled 2-4 unit hazard class (lead decision 2026-11-19) --------------------

TWO, THREE_FOUR = CLASSES.index("2-units"), CLASSES.index("3-4 units")


def test_the_registered_option_class_rule() -> None:
    r = protocol.option_class_rule()
    assert r == {"1-unit": "1-unit", "2-units": protocol.POOLED_2_4,
                 "3-4 units": protocol.POOLED_2_4, "5+ units": "5+ units"}  # fmt: skip


def _rule_file(tmp: Path, body: str) -> tuple[Path, Path]:
    import hashlib

    path = tmp / "protocol.yaml"
    path.write_text(f"schema_version: 1\n{body}beta_floor: {{}}\n", encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(protocol.canonical(path.read_text()).encode()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


_OK = ("option_class_rule:\n  version: 1.0.0\n  hazard_class:\n"
       "    1-unit: 1-unit\n    2-units: 2-4 units pooled\n"
       "    3-4 units: 2-4 units pooled\n    5+ units: 5+ units\n")  # fmt: skip


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ("", "NOT FOUND"),
        (_OK.replace("    5+ units: 5+ units\n", ""), "every BPS class"),
        (_OK.replace("1-unit: 1-unit", "1-unit: 2-4 units pooled"), "1-unit"),
        (_OK.replace("5+ units: 5+ units", "5+ units: 3-4 units"), "5\\+ units"),
    ],
)
def test_a_bad_option_class_rule_is_refused(
    tmp_path: Path, body: str, match: str
) -> None:
    p, s = _rule_file(tmp_path, body)
    with pytest.raises(ValueError, match=match):
        protocol.option_class_rule(p, s)


def test_an_edited_option_class_rule_is_refused(tmp_path: Path) -> None:
    p, s = _rule_file(tmp_path, _OK)
    assert protocol.option_class_rule(p, s)["3-4 units"] == protocol.POOLED_2_4
    p.write_text(p.read_text().replace("3-4 units: 2-4", "3-4 units:  2-4"))
    with pytest.raises(ValueError, match="pre-registered"):
        protocol.option_class_rule(p, s)


def test_pooling_moves_3_4_unit_options_into_the_2_unit_cell() -> None:
    base, _ = pair(seed=3, lots=60)
    got = fw.pool_2_4(base)
    cls, old = np.asarray(got.cls), np.asarray(base.cls)
    assert not (cls == THREE_FOUR).any()
    assert np.array_equal(
        cls[old == THREE_FOUR], np.full((old == THREE_FOUR).sum(), TWO)
    )
    keep = old != THREE_FOUR
    assert np.array_equal(cls[keep], old[keep])
    assert np.array_equal(np.asarray(got.units), np.asarray(base.units))


def test_the_pooled_target_is_the_2_and_3_4_unit_sum_only() -> None:
    t = np.array([[5.0, 2.0, 0.75, 9.0]])
    assert fw.pool_target(t).tolist() == [[0.0, 2.75, 0.0, 0.0]]
    assert t.tolist() == [[5.0, 2.0, 0.75, 9.0]]  # not changed in place


def test_the_pooled_alpha_matches_the_summed_target_at_every_beta_and_draw() -> None:
    base, _ = pair(seed=3, lots=60)
    u = neutral(4)
    t = target_of(base, 0.05)
    t[:, THREE_FOUR] = max(float(t[0, TWO]), 0.5)  # both classes carry a target
    got = fw.pooled_by_beta(base, u, t, 0.0, BETAS)
    assert list(got) == [repr(b) for b in BETAS]
    pooled = fw.pool_2_4(base)
    p = fit.picked(pooled, u)
    for b in BETAS:
        a = got[repr(b)]
        assert a.shape == (4, 1)
        full = np.full((4, 1, len(CLASSES)), -np.inf)
        full[:, :, TWO] = a
        units = fit.annual_units(p, full, np.full(4, b), 0.0)[:, 0, TWO]
        want = t[0, TWO] + t[0, THREE_FOUR]
        assert np.all(np.abs(units - want) <= 1e-9 * want)


def test_the_pooled_fit_leaves_the_other_classes_alone() -> None:
    """A cell's alpha depends on its own atoms and target only, so the 1-unit and 5+
    alphas of a pooled fit with every target equal the per-class fit."""
    base, _ = pair(seed=3, lots=60)
    u = neutral(4)
    t = target_of(base, 0.05)
    t[:, THREE_FOUR] = max(float(t[0, TWO]), 0.5)
    per = fw.alpha_by_beta(base, u, t, 0.0, [0.0])["0.0"]
    tp = t.copy()
    tp[:, TWO] += tp[:, THREE_FOUR]
    tp[:, THREE_FOUR] = 0.0
    pool = fw.alpha_by_beta(fw.pool_2_4(base), u, tp, 0.0, [0.0])["0.0"]
    for k in (CLASSES.index("1-unit"), CLASSES.index("5+ units")):
        assert np.array_equal(per[:, :, k], pool[:, :, k], equal_nan=True)
    one = fw.pooled_by_beta(base, u, t, 0.0, [0.0])["0.0"]
    assert np.array_equal(one, pool[:, :, TWO], equal_nan=True)


def _pooled(n: int = 64, keys: list[float] | None = None) -> dict[str, Any]:
    keys = BETAS if keys is None else keys
    col = (-5.0 - 0.01 * np.arange(n)).tolist()
    col[3] = math.nan  # one unfit draw
    return {repr(b): {"12001": list(col)} for b in keys}


def _real(**over: Any) -> fitted.Fitted:
    kw: dict[str, Any] = {"alpha_draws_by_beta": _by_beta(),
                          "beta_sweep_label": fitted.SWEEP_LABEL,
                          "alpha_pooled_2_4_by_beta": _pooled(),
                          "pooled_2_4_label": fitted.POOLED_LABEL}  # fmt: skip
    return planted(**(kw | over))


def test_a_real_file_needs_the_pooled_alpha(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    f = _real(planted=False, alpha_pooled_2_4_by_beta=None)
    with pytest.raises(ValueError, match="alpha_pooled_2_4_by_beta"):
        fitted.write(f, tmp_path / "fitted", path, sha)


def test_the_pooled_alpha_round_trips(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    out = fitted.write(_real(), tmp_path / "fitted", path, sha)
    got = fitted.load("12001", out.stem.split("-")[1], tmp_path / "fitted", path, sha,
                      allow_planted=True)  # fmt: skip
    assert got.pooled_2_4_label == fitted.POOLED_LABEL
    assert got.alpha_pooled_2_4_by_beta is not None
    a = np.asarray(got.alpha_pooled_2_4_by_beta["0.04"]["12001"], dtype=float)
    assert a.shape == (64,) and math.isnan(a[3]) and a[0] == -5.0


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"alpha_pooled_2_4_by_beta": _pooled(keys=BETAS[:4])}, "same betas"),
        ({"alpha_pooled_2_4_by_beta": _pooled(n=63)}, "values"),
        (
            {
                "alpha_pooled_2_4_by_beta": {
                    repr(b): {"12003": _pooled()["0.0"]["12001"]} for b in BETAS
                }
            },
            "county",
        ),  # fmt: skip
        ({"pooled_2_4_label": "x"}, "pooled_2_4_label"),
    ],
)
def test_bad_pooled_fields_are_refused(
    tmp_path: Path, over: dict[str, Any], match: str
) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    with pytest.raises(ValueError, match=match):
        fitted.write(_real(**over), tmp_path / "fitted", path, sha)


def test_a_pooled_plus_inf_is_refused(tmp_path: Path) -> None:
    path, sha = _protocol(tmp_path, 0.12)
    by = _pooled()
    by["0.02"]["12001"][0] = math.inf
    with pytest.raises(ValueError, match="\\+inf"):
        fitted.write(_real(alpha_pooled_2_4_by_beta=by), tmp_path / "fitted", path, sha)


def test_draws_subset_slices_every_per_draw_field() -> None:
    """V21 merge: draws carry the for-sale cost stack (cost_fs) and r_dev (V21 WP2);
    a draw subset must slice them with the other per-draw fields."""
    u = neutral(8)
    rng = np.random.default_rng(3)
    u = dataclasses.replace(
        u, cost_fs=rng.uniform(0.9, 1.2, np.asarray(u.cost).shape), k_fs=1.1,
        r_dev=rng.uniform(0.0, 1.0, (u.n, len(R_DEV_CLASSES))),
    )  # fmt: skip
    idx = np.array([1, 4, 6])
    sub = fw.draws_subset(u, idx)
    assert sub.n == 3
    assert np.array_equal(sub.cost_fs, np.asarray(u.cost_fs)[idx])
    assert np.array_equal(sub.r_dev, np.asarray(u.r_dev)[idx])
    assert fw.draws_subset(neutral(8), idx).cost_fs is None
