# These tests check the registered pieces of the `b2p sensitivity` job (V26 WP3,
# B14, D-1.25): the groups addendum (validation/sensitivity-addendum.yaml, hashed into
# every output), the design map onto the dims columns and the county z, the indices
# with their t(R-1) intervals and the nested-prefix convergence check. Session
# V26-sobol made them; every number is planted or analytic, never real.
import copy
import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p import analyses, hazard_draws, sensitivity
from scipy.stats import t as student_t  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
ADDENDUM = ROOT / "validation" / "sensitivity-addendum.yaml"


def _raw() -> dict[str, Any]:
    out: dict[str, Any] = yaml.safe_load(ADDENDUM.read_text(encoding="utf-8"))
    return copy.deepcopy(out)


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    p = tmp_path / "addendum.yaml"
    p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return p


# ---- the addendum (WP-C) ----------------------------------------------------------


def test_the_registered_addendum_holds_the_leads_groups() -> None:
    a, sha = sensitivity.load_addendum(ADDENDUM)
    assert sha == hashlib.sha256(ADDENDUM.read_bytes()).hexdigest()
    got = {g.id: (tuple(g.columns), g.county_z) for g in a.groups}
    assert got == {
        "G1": ((0, 1, 2, 3), False),
        "G2": ((5, 6, 7), False),
        "G3": ((4, 8), False),
        "G4": ((13,), False),
        "G5": (tuple(range(16, 27)), True),
        "G6": ((27,), False),
        "G7": ((14,), False),
    }
    assert (a.replicates, a.points, a.seed) == (8, 512, 20261122)
    assert a.analysis == "sobol_saltelli_jansen@1.0.0"
    assert a.convergence.prefixes == [128, 256, 512]
    assert (a.convergence.max_change, a.convergence.max_half_width) == (0.05, 0.10)
    left = {x.column for x in a.left_out}
    assert left == set(sensitivity.LEFT_OUT)
    assert all(x.reason.strip() and x.input.strip() for x in a.left_out)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda d: d["groups"][1]["columns"].append(0), "more than one group"),
        (lambda d: d["groups"][0]["columns"].append(9), "left out"),
        (lambda d: d["groups"][0]["columns"].append(40), "dims column"),
        (lambda d: d["groups"][3].update(columns=[]), "at least 1"),
        (lambda d: d["groups"][1].update(id="G1"), "ids"),
        (lambda d: d["groups"].pop(3), "in no group"),
        (lambda d: d["groups"][0].update(county_z=True), "county z"),
        (lambda d: d.update(points=500), r"2\^k"),
        (lambda d: d.update(replicates=1), "replicates"),
        (lambda d: d.update(analysis="sobol_saltelli_jansen@9.9.9"), "registered"),
        (lambda d: d["convergence"].update(prefixes=[128, 512, 256]), "rising"),
        (lambda d: d["convergence"].update(prefixes=[128, 256]), "last prefix"),
        (lambda d: d.update(extra=1), "extra"),
    ],
)
def test_a_bad_addendum_is_refused(tmp_path: Path, change: Any, why: str) -> None:
    data = _raw()
    change(data)
    with pytest.raises(ValueError, match=why):
        sensitivity.load_addendum(_write(tmp_path, data))


# ---- the design map ---------------------------------------------------------------


def test_the_design_maps_groups_to_dims_columns_and_county_z() -> None:
    a, _ = sensitivity.load_addendum(ADDENDUM)
    dm = sensitivity.design_map(a, counties=2)
    width = sum(len(g.columns) for g in a.groups) + 2
    assert dm.d == width
    g5 = [g.id for g in a.groups].index("G5")
    # G5's design columns are its 11 dims columns and the two county z columns
    assert len(dm.groups[g5]) == 13
    pts = np.random.default_rng(1).random((5, dm.d))
    u, z = sensitivity.expand(pts, dm, counties=2)
    assert u.shape == (5, hazard_draws.D_MAX) and z.shape == (5, 2)
    for j, col in enumerate(dm.dims):
        if col is not None:
            np.testing.assert_array_equal(u[:, col], pts[:, j])
    fixed = sorted(
        set(range(hazard_draws.D_MAX)) - {c for c in dm.dims if c is not None}
    )
    assert (u[:, fixed] == 0.5).all()  # every other column at its median
    ks = [j for j, c in enumerate(dm.county) if c is not None]
    np.testing.assert_allclose(z, sensitivity.normal_quantile(pts[:, ks]))


# ---- indices, intervals and convergence (WP-D) ------------------------------------


def _ishigami(x: np.ndarray) -> np.ndarray:
    a, b = 7.0, 0.1
    y = (x - 0.5) * 2 * math.pi
    return (
        np.sin(y[:, 0]) + a * np.sin(y[:, 1]) ** 2 + b * y[:, 2] ** 4 * np.sin(y[:, 0])
    )


def _f(design: analyses.SaltelliDesign) -> dict[tuple[Any, ...], np.ndarray]:
    return {k: _ishigami(v) for k, v in design.points().items()}


def test_intervals_are_the_index_plus_or_minus_t_r_minus_1_se() -> None:
    d = analyses.saltelli_design(3, 256, 8, [(0,), (1,), (2,)], 5)
    rows = sensitivity.indices(d, _f(d))
    tq = float(student_t.ppf(0.975, 7))
    assert sensitivity.T_QUANTILE(8) == pytest.approx(tq)
    for r in rows:
        lo, hi = r["first_ci"]
        assert lo == pytest.approx(r["first"] - tq * r["first_se"])
        assert hi == pytest.approx(r["first"] + tq * r["first_se"])
        lo, hi = r["total_ci"]
        assert hi - lo == pytest.approx(2 * tq * r["total_se"])
    # analytic Ishigami: S1 0.314, S2 0.442, S3 0; T1 0.558, T3 0.244
    assert rows[0]["first"] == pytest.approx(0.314, abs=0.05)
    assert rows[1]["first"] == pytest.approx(0.442, abs=0.05)
    assert rows[2]["total"] == pytest.approx(0.244, abs=0.05)


def test_convergence_reads_nested_prefixes_of_the_same_design() -> None:
    d = analyses.saltelli_design(3, 512, 8, [(0,), (1,), (2,)], 5)
    f = _f(d)
    c = sensitivity.convergence(d, f, [128, 256, 512], 0.05, 0.10)
    small = analyses.saltelli_design(3, 256, 8, [(0,), (1,), (2,)], 5)
    at256 = sensitivity.indices(small, _f(small))  # the 256 prefix, run on its own
    assert [r["first"] for r in c["by_prefix"]["256"]] == pytest.approx(
        [r["first"] for r in at256], abs=1e-12
    )
    full = sensitivity.indices(d, f)
    change = max(
        max(abs(a["first"] - b["first"]), abs(a["total"] - b["total"]))
        for a, b in zip(full, at256, strict=True)
    )
    assert c["max_change"] == pytest.approx(change, abs=1e-12)
    width = max(max(r["first_ci"][1] - r["first"], r["total_ci"][1] - r["total"])
                for r in full)  # fmt: skip
    assert c["max_half_width"] == pytest.approx(width, abs=1e-12)
    assert c["converged"] is (change <= 0.05 and width <= 0.10)


def test_a_far_off_design_is_stamped_not_converged() -> None:
    d = analyses.saltelli_design(3, 512, 8, [(0,), (1,), (2,)], 5)
    c = sensitivity.convergence(d, _f(d), [128, 256, 512], 1e-9, 1e-9)
    assert c["converged"] is False and c["stamp"] == sensitivity.NOT_CONVERGED


def test_a_constant_output_is_not_computed_never_a_crash() -> None:
    d = analyses.saltelli_design(2, 16, 8, [(0,), (1,)], 5)
    f = {k: np.zeros(len(v)) for k, v in d.points().items()}
    got = sensitivity.analyse(d, f, [4, 8, 16], 0.05, 0.10)
    assert got["indices"] is None and "zero variance" in got["not_computed"]


def test_an_effect_that_is_0_within_rounding_is_not_computed() -> None:
    """Alachua bench (2026-11-22): the fees, ADU and parking effects were rounding
    noise (mean about 1e-14 on a today of thousands); the run snaps them to 0
    (b2p.rqmc.sign_tol), so the job must not decompose their noise."""
    from b2p import rqmc

    d = analyses.saltelli_design(2, 16, 8, [(0,), (1,)], 5)
    pts = d.points()
    noise = {k: 1e-12 * (v[:, 0] - 0.5) for k, v in pts.items()}
    today = {k: np.full(len(v), 4000.0) for k, v in pts.items()}
    tol = float(rqmc.sign_tol(4000.0))
    got = sensitivity.analyse(d, noise, [4, 8, 16], 0.05, 0.10, tol=tol)
    assert got["indices"] is None and got["not_computed"] == sensitivity.ROUNDING
    real = {k: v[:, 0] for k, v in pts.items()}
    assert sensitivity.analyse(d, real, [4, 8, 16], 0.05, 0.10, tol=tol)["indices"]
    assert today  # the tolerance reads today's level, as the run's own results
