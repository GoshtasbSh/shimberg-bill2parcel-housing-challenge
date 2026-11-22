"""These tests check b2p.e0_area, the e0 denominator the team lead chose (STATUS "e0
denominator and beta", 2026-11-16): H0 = NAL residential living area in the whole 100 m
EPSG:3087 cells that hold a treated parcel, new floor area = units x unit_sqft_multi,
and the registered beta rule (point 0, a labelled sensitivity sweep on [0, beta_cap]).
Session V20 made them; every number is planted.
"""

import hashlib
import math
from pathlib import Path

import numpy as np
import pyproj
import pytest
from b2p import e0_area as ea
from b2p import fit, protocol
from test_fit_floor import neutral, pair, target_of

TO_M = pyproj.Transformer.from_crs("EPSG:4269", "EPSG:3087", always_xy=True)
TO_LL = pyproj.Transformer.from_crs("EPSG:3087", "EPSG:4269", always_xy=True)


def test_the_registered_cell_rule() -> None:
    r = ea.cell_rule()
    assert r.cell_m == 100.0 and r.crs == "EPSG:3087"
    assert r.residential_codes == ("000", "009") and r.min_units == 1
    assert r.unit_sqft_key == "unit_sqft_multi"
    assert "origin" in r.origin


def test_cells_are_100_m_squares_aligned_to_the_crs_origin() -> None:
    r = ea.cell_rule()
    x = np.array([560_050.0, 560_099.0, 560_101.0, 560_150.0])  # off the edge
    y = np.array([640_010.0, 640_010.0, 640_010.0, 640_199.0])
    lon, lat = TO_LL.transform(x, y)
    i, j = ea.cells(np.asarray(lon), np.asarray(lat), r)
    assert i.tolist() == [5600, 5600, 5601, 5601]
    assert j.tolist() == [6400, 6400, 6400, 6401]
    i2, _ = ea.cells(np.array([np.nan]), np.array([29.6]), r)
    assert i2[0] == ea.NO_CELL


def test_treated_atoms_are_those_whose_units_change() -> None:
    base, plus = pair(seed=3, lots=60)
    got = ea.treated(base, plus)
    valid = np.asarray(base.valid) | np.asarray(plus.valid)
    want = (valid & (np.asarray(plus.units) != np.asarray(base.units))).any(axis=1)
    assert np.array_equal(got, want) and got.any() and not got.all()


def test_h0_is_residential_living_area_in_the_treated_cells() -> None:
    r = ea.cell_rule()
    # parcels: A, B in cell (5600, 6400); C in (5601, 6400); D alone in (5700, 6400)
    pts = {"A": (560_010.0, 640_010.0), "B": (560_090.0, 640_090.0),
           "C": (560_150.0, 640_050.0), "D": (570_050.0, 640_050.0)}  # fmt: skip
    ids = list(pts)
    xy = np.array([pts[p] for p in ids])
    lon, lat = TO_LL.transform(xy[:, 0], xy[:, 1])
    nal = {
        "A": (1, 1200, "001"), "B": (2, 2500, "008"),
        "C": (0, 268_000_000, "087"),  # state parcel, no units: never counted
        "D": (1, 1500, "001"),
    }  # fmt: skip
    got = ea.year_area(
        atom_parcels=["A", "C", "D"], treated=np.array([True, True, False]),
        parcel_ids=ids, lon=np.asarray(lon), lat=np.asarray(lat),
        nal_ids=list(nal), nal_units=[nal[p][0] for p in nal],
        nal_area=[nal[p][1] for p in nal], nal_use=[nal[p][2] for p in nal], rule=r,
    )  # fmt: skip
    assert got.cells == 2  # A's cell and C's cell
    assert got.h0_sqft == 1200 + 2500  # B is in A's cell; C has no units
    assert got.in_cell.tolist() == [True, True, False]
    assert got.cell_parcels == 3
    assert got.mean_cell_sqm == pytest.approx(3700 / 2 / ea.SQFT_PER_SQM)


def test_e_area_is_the_stock_of_floor_area_on_the_cells() -> None:
    base, plus = pair(seed=3, lots=60)
    u = neutral(2)
    t = target_of(base, 0.05)
    full = fit.CapacityPair(base, plus, 1.1)
    mask = np.arange(base.size) % 2 == 0
    h0, sqft = 50_000.0, 1000.0
    got = ea.e_at(full, mask, u, t, 0.0, h0, sqft, 0.0)
    alpha = fit.fit_alpha(fit.picked(base, u), np.zeros(2), t, 0.0).alpha
    sub = ea.subset(full, mask)
    u0 = fit.five_year_units(fit.picked(sub.base, u), alpha, np.zeros(2), 0.0).sum(
        axis=(1, 2)).mean()  # fmt: skip
    u1 = fit.five_year_units(fit.picked(sub.plus, u), alpha, np.zeros(2), 0.0).sum(
        axis=(1, 2)).mean()  # fmt: skip
    want = math.log((h0 + sqft * u1) / (h0 + sqft * u0)) / math.log1p(0.10)
    assert got.e == pytest.approx(want, rel=1e-12)
    assert got.u0 == pytest.approx(u0) and got.u1 == pytest.approx(u1)
    assert 0 <= got.capacity_bound <= got.e + 1e-12


def test_the_floor_is_a_registrable_record() -> None:
    base, plus = pair(seed=3, lots=60)
    u = neutral(2)
    t = target_of(base, 0.05)
    full = fit.CapacityPair(base, plus, 1.1)
    mask = np.ones(base.size, bool)
    fl = ea.floor(full, mask, u, t, 0.0, 50_000.0, 1000.0)
    assert fl.numerator == "stock_floor_area" and fl.method == fit.DEFAULT_RULE
    assert fl.e0 == pytest.approx(ea.e_at(full, mask, u, t, 0.0, 5e4, 1e3, 0.0).e)
    assert fl.option_switch == pytest.approx(fl.e0 - fl.capacity_bound)


# --- the beta rule (point 0 plus a labelled sweep) ---------------------------------


def test_the_registered_beta_rule() -> None:
    b = protocol.beta_rule()
    assert b.point == 0.0 and b.sweep_points == 5
    assert b.note == "beta not identified by the study elasticity; sensitivity shown"
    grid = ea.beta_sweep(b, 0.08)
    assert grid.tolist() == pytest.approx([0.0, 0.02, 0.04, 0.06, 0.08])
    assert ea.beta_label(b, 0.0) == "beta = 0 (registered point; " + b.note + ")"
    assert ea.beta_label(b, 0.04).startswith("sensitivity: beta = 0.04")


def _write(tmp: Path, body: str) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    path.write_text(f"schema_version: 1\n{body}beta_floor: {{}}\n", encoding="utf-8")
    sha = tmp / "protocol.sha256"
    digest = hashlib.sha256(protocol.canonical(path.read_text()).encode()).hexdigest()
    sha.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha


NOTE = "beta not identified by the study elasticity; sensitivity shown"


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (f"beta_rule:\n  point: 0.1\n  sweep_points: 5\n  note: '{NOTE}'\n", "point"),
        (
            f"beta_rule:\n  point: 0.0\n  sweep_points: 1\n  note: '{NOTE}'\n",
            "sweep_points",
        ),
        ("beta_rule:\n  point: 0.0\n  sweep_points: 5\n  note: other\n", "note"),
        ("", "NOT FOUND"),
    ],
)
def test_a_bad_beta_rule_is_refused(tmp_path: Path, body: str, match: str) -> None:
    p, s = _write(tmp_path, body)
    with pytest.raises(ValueError, match=match):
        protocol.beta_rule(p, s)


def test_an_edited_sweep_grid_is_read(tmp_path: Path) -> None:
    p, s = _write(
        tmp_path, f"beta_rule:\n  point: 0.0\n  sweep_points: 3\n  note: '{NOTE}'\n"
    )
    b = protocol.beta_rule(p, s)
    assert ea.beta_sweep(b, 1.0).tolist() == [0.0, 0.5, 1.0]


def test_hazard_draws_take_the_beta_point() -> None:
    from b2p import hazard_draws as hd
    from b2p.assumptions import load_assumptions
    from b2p.pipeline import ASSUMPTIONS

    s = load_assumptions(ASSUMPTIONS)
    h = hd.build(s, counties=["12001"], seed=1, e_ppf=lambda u: 0.4 * u, beta=0.0,
                 shock_sd=0.1, shares=(0.0, 0.0, 1.0), points=4)  # fmt: skip
    assert (h.u.beta == 0.0).all()
    assert np.allclose(h.e, 0.4 * h.uniforms[:, hd.E_COLUMN])  # e is still drawn
    with pytest.raises(ValueError, match="one of"):
        hd.build(s, counties=["12001"], seed=1, e_ppf=lambda u: u, beta=0.0,
                 e_to_beta=[(0.0, 0.0), (1.0, 1.0)], shock_sd=0.1,
                 shares=(0.0, 0.0, 1.0), points=4)  # fmt: skip


def test_an_option_that_becomes_valid_at_plus_10_is_treated() -> None:
    from test_fit_floor import atoms

    g = np.zeros((2, 1))
    base = atoms(g, np.array([[0.0], [2.0]]), valid=np.array([[False], [True]]))
    plus = atoms(g, np.array([[3.0], [2.0]]), valid=np.array([[True], [True]]))
    assert ea.treated(base, plus).tolist() == [True, False]
