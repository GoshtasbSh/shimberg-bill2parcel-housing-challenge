"""Monotonicity property tests on every registry box axis (ARCH-12b, D-1.2, FI-3).

The axes are generated from validation/protocol.yaml: one test per axis sweeps that
axis over its range (every other input held at a draw) and checks g (or z) moves in
the direction b2p.hazard certifies per atom; the registry sign is an assertion only.
Binary axes are tested as steps. An axis without a test blocks the settle. Every
input is synthetic, plus the real Alachua atoms of a run when B2P_SETTLE_RUN is set.
Session V18 (WP2) made this file.
"""

import os
from pathlib import Path

import numpy as np
import pytest
import yaml
from b2p import hazard
from b2p.hazard import Atoms, Draws, Overrides
from b2p.options import COST_GROUPS
from test_hazard import pin_max_g  # noqa: F401 (the fixture)
from test_settle import NO_CAP, draws, synthetic

pytestmark = pytest.mark.usefixtures("pin_max_g")

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = yaml.safe_load((ROOT / "validation" / "protocol.yaml").read_text("utf-8"))
AXES = {a["name"]: a for a in PROTOCOL["axes"]}
G_AXES = [n for n, a in AXES.items() if a["enters"] == "g"]
Z_AXES = [n for n, a in AXES.items() if a["enters"] == "z"]
SOURCES = ["synthetic", "alachua"]
POINTS = 33


def key_range(axis: str) -> tuple[float, float]:
    """The axis's key range from protocol.yaml: a uniform's ends, or value +/- 3
    spreads of a normal_abs (clipped above 0): the box a run's draws span."""
    r = AXES[axis]["range"]
    d = r["distribution"]
    if d["kind"] == "uniform":
        return float(d["low"]), float(d["high"])
    lo = max(float(r["value"]) - 3.0 * float(d["spread"]), 1e-3)
    return lo, float(r["value"]) + 3.0 * float(d["spread"])


def sweep(u: Draws, j: int, axis: str) -> Draws:
    """POINTS draws equal to draw j of u but for axis, swept over its key range and
    mapped into the evaluator's input as b2p.draws does (cost = hard x (1 + soft)
    over its set value per group, premium = (1 + key) / (1 + value), k = 1 +
    margin, the rest one to one)."""
    lo, hi = key_range(axis)
    x = np.linspace(lo, hi, POINTS)
    value = float(AXES[axis]["range"]["value"])
    one = {f: np.repeat(np.asarray(getattr(u, f))[j : j + 1], POINTS, axis=0)
           for f in ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind",
                     "alpha", "shock", "beta", "alpha_adu")}  # fmt: skip
    field, groups = hazard.AXIS_FIELDS[axis]
    if field == "cost":
        ratio = (1.0 + x) / (1.0 + value) if axis == "soft_cost_share" else x / value
        for g in groups:
            one["cost"][:, g] = one["cost"][:, g] * ratio
    elif field == "premium":
        one["premium"] = (1.0 + x) / (1.0 + value)
    elif field == "k":
        one["k"] = 1.0 + x
    else:
        one[field] = x
    return Draws(cap0=u.cap0, **one)


def source(name: str) -> tuple[Atoms, Draws]:
    if name == "alachua":
        run = os.environ.get("B2P_SETTLE_RUN")
        if not run:
            pytest.skip("B2P_SETTLE_RUN unset: real Alachua atoms need a run folder")
        from b2p.atoms import run_atoms

        a = run_atoms(Path(run)).atoms
        return a, draws(n=8, counties=int(np.asarray(a.county).max()) + 1)
    return synthetic(atoms=256, seed=51), draws(n=8, seed=52)


@pytest.mark.parametrize("src", SOURCES)
@pytest.mark.parametrize("axis", G_AXES)
def test_g_is_monotone_along_every_registry_axis(axis: str, src: str) -> None:
    a, u = source(src)
    valid = np.asarray(a.valid, dtype=bool)
    if not valid.any():
        pytest.skip("no valid option slot in these atoms")
    lines = [sweep(u, j, axis) for j in range(u.n)]
    box = Draws(cap0=u.cap0, **{
        f: np.concatenate([np.asarray(getattr(s, f)) for s in lines])
        for f in ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind",
                  "alpha", "shock", "beta", "alpha_adu")
    })  # fmt: skip
    sign = hazard.registry_signs(a, box)[axis]
    scale = hazard.bounds(a, box).scale[:, None]
    tol = 1e-12 * scale + 1e-300
    checked = 0
    for s in lines:
        step = np.diff(hazard.margins(a, s), axis=0)
        t = np.broadcast_to(tol[None], step.shape)
        up = np.broadcast_to(((sign == 1) & valid)[None], step.shape)
        down = np.broadcast_to(((sign == -1) & valid)[None], step.shape)
        flat = np.broadcast_to(((sign == 0) & valid)[None], step.shape)
        assert (step[up] >= -t[up]).all(), axis
        assert (step[down] <= t[down]).all(), axis
        assert (np.abs(step[flat]) <= t[flat]).all(), axis
        checked += int(((sign != 2) & valid).sum())
    assert checked > 0
    # The registry sign is an assertion only (ARCH-12b): a certified sign never
    # contradicts it, except the cap rate on a rent slot whose insurance exceeds its
    # gross value at the box's top premium and lowest wind (protocol.yaml scope).
    want = AXES[axis]["sign"]
    against = (sign == (1 if want == "-" else -1)) & valid
    if axis == "cap_rate":
        fin = np.asarray(a.fin, dtype=np.float64)
        ins = fin[..., 4] + float(box.wind.min()) * fin[..., 5]
        upside = ins > float(box.premium.max()) * fin[..., 0]
        against &= ~upside
    assert not against.any(), (axis, int(against.sum()))


@pytest.mark.parametrize("axis", Z_AXES)
def test_z_is_monotone_along_beta_and_shock(axis: str) -> None:
    a, u = synthetic(atoms=64, seed=53), draws(n=4, seed=54)
    g = hazard.margins(a, u)[0]
    x = np.linspace(0.0, 5.0, POINTS)
    if axis == "beta":  # z = alpha + shock + beta g: the sign of g (protocol.yaml)
        z = x[:, None, None] * g[None]
        step = np.diff(z, axis=0)
        ok = np.asarray(a.valid, bool)[None] & np.isfinite(step)
        assert (np.sign(step[ok]) * np.sign(np.broadcast_to(g, step.shape)[ok])
                >= 0).all()  # fmt: skip
    else:  # the shock enters z with coefficient 1: "+"
        z = x[:, None, None] + g[None]
        assert (np.diff(z, axis=0)[:, np.asarray(a.valid, bool)] > 0).all()
    assert AXES[axis]["enters"] == "z"


def test_fee_presence_is_a_binary_step_that_never_raises_g() -> None:
    a, u = synthetic(atoms=256, seed=55), draws(n=8, seed=56)
    valid = np.asarray(a.valid, dtype=bool)
    off = hazard.margins(a, u, Overrides())
    on = hazard.margins(a, u, Overrides(fee_per_unit=5e3, fee_multiplier=1.0))
    assert (on[:, valid] <= off[:, valid]).all()
    assert (on[:, valid] < off[:, valid]).any()
    assert "fee_presence" in hazard.STEP_AXES


def test_every_axis_and_step_has_a_monotonicity_test_and_nothing_else(
    request: pytest.FixtureRequest,
) -> None:
    assert set(hazard.MONOTONE_TESTS) == set(AXES) | set(hazard.STEP_AXES)
    text = Path(__file__).read_text("utf-8")
    collected = {i.nodeid for i in request.session.items}
    for axis, test_id in hazard.MONOTONE_TESTS.items():
        path, name = test_id.split("::")
        assert path == "engine/tests/test_monotone.py", axis
        func = name.split("[")[0]
        assert f"def {func}(" in text, (axis, test_id)
        if any(c.startswith(f"{path}::{func}") for c in collected):
            assert test_id in collected, (axis, test_id)  # the exact test exists
    assert set(hazard.AXIS_FIELDS) == set(G_AXES) | set(Z_AXES)


def test_cost_axes_move_only_their_groups() -> None:
    for axis, group in (
        ("hard_cost_per_sqft", "adu"),
        ("hard_cost_scale_1_to_4_units", "classes_1_4"),
        ("hard_cost_scale_5_plus_units", "class_5plus"),
    ):
        assert hazard.AXIS_FIELDS[axis] == ("cost", (COST_GROUPS.index(group),))
    assert hazard.AXIS_FIELDS["soft_cost_share"] == (
        "cost",
        tuple(range(len(COST_GROUPS))),
    )


def far() -> tuple[Atoms, Draws]:
    return synthetic(), draws()


def test_an_untested_axis_blocks_the_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    a, u = far()
    assert hazard.settle(a, u).p1.any()
    every = hazard.MONOTONE_TESTS
    for axis in [*AXES, *hazard.STEP_AXES]:
        tests = {k: v for k, v in hazard.MONOTONE_TESTS.items() if k != axis}
        monkeypatch.setattr(hazard, "MONOTONE_TESTS", tests)
        s = hazard.settle(a, u)
        assert not (s.p1 | s.p0).any(), axis
        fast = hazard.evaluate(a, u, methods=NO_CAP)
        dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
        assert fast.units.tobytes() == dense.units.tobytes()
    # restore the tests only (undo would also drop the pin_max_g fixture, V21)
    monkeypatch.setattr(hazard, "MONOTONE_TESTS", every)
    assert hazard.settle(a, u).p1.any()


def test_registry_signs_follow_each_atoms_own_derivative() -> None:
    a, u = synthetic(atoms=256, seed=57), draws(n=32, seed=58)
    s = hazard.registry_signs(a, u)
    assert set(s) == set(G_AXES)
    b = hazard.bounds(a, u)
    valid = np.asarray(a.valid, dtype=bool)
    for axis in G_AXES:
        field, groups = hazard.AXIS_FIELDS[axis]
        own = b.signs[..., hazard.G_FIELDS.index(field)]
        inside = np.isin(np.asarray(a.group), groups) if field == "cost" else True
        want = np.where(inside, own, 0)
        assert (s[axis][valid] == want[valid]).all(), axis
    # an axis that does not enter a slot (another cost group) has sign 0
    adu_only = s["hard_cost_per_sqft"][valid & (np.asarray(a.group) != 0)]
    assert (adu_only == 0).all()


def test_each_field_sign_is_its_own_with_carry_zero_and_a_sale_slot() -> None:
    # carry 0 and tau 0: the rate and loan-to-cost do not enter g (sign 0), k and
    # cost do (-1); a for-sale slot reads no premium and no cap rate (0), a rent
    # slot with no insurance gains with the premium (+1) and loses with the cap
    # rate (-1). Pins every column of Bounds.signs to its own field.
    a, u = synthetic(atoms=8, slots=2, seed=59), draws(n=16, seed=60)
    fin = np.asarray(a.fin, dtype=np.float64).copy()
    fin[..., 4:] = 0.0
    sale = np.zeros((8, 2), bool)
    sale[:, 1] = True
    flat = Atoms(
        **{
            **a.__dict__,
            "fin": fin,
            "carry": np.zeros((8, 2)),
            "for_sale": sale,
            "valid": np.ones((8, 2), bool),
            "tau": 0.0,
        }
    )
    sg = hazard.bounds(flat, u).signs
    col = {f: sg[..., hazard.G_FIELDS.index(f)] for f in hazard.G_FIELDS}
    assert (col["rate"] == 0).all() and (col["ltc"] == 0).all()
    assert (col["k"] == -1).all() and (col["cost"] == -1).all()
    assert (col["premium"][:, 0] == 1).all() and (col["premium"][:, 1] == 0).all()
    assert (col["cap_rate"][:, 0] == -1).all() and (col["cap_rate"][:, 1] == 0).all()
    assert (col["wind"] == 0).all()


def test_axis_fields_are_the_fields_draw_frame_moves() -> None:
    # Pins every AXIS_FIELDS entry against b2p.draws: frame_at (the one-key form
    # of draw_frame, the same _frame mapping) at the two ends of the axis's range,
    # read by Draws.from_frame. Exactly the named evaluator field moves (for a cost
    # axis exactly its groups' columns), and it rises with the key.
    from b2p.assumptions import load_assumptions
    from b2p.draws import FRAME_KEYS, frame_at, percentile_value
    from b2p.histograms import FinanceTerms

    s = load_assumptions(ROOT / "assumptions" / "fl-2026q3.yaml")
    by_key = {x.key: x for x in s.assumptions}
    base = {k: percentile_value(by_key[k], 0.5) for k in FRAME_KEYS if k in by_key}
    terms = FinanceTerms(1.15, 0.08, 0.7, 0.0055, {}, {}, w0=1.0)
    fields = ("cost", "premium", "cap_rate", "k", "rate", "ltc", "wind")
    for axis in G_AXES:
        lo, hi = key_range(axis)
        ends = [
            Draws.from_frame(frame_at(s, {**base, axis: x}), terms, np.zeros((1, 4)), 1)
            for x in (lo, hi)
        ]
        moved = {
            f for f in fields
            if not np.array_equal(getattr(ends[0], f), getattr(ends[1], f))
        }  # fmt: skip
        field, groups = hazard.AXIS_FIELDS[axis]
        assert moved == {field}, (axis, moved)
        a, b = np.asarray(getattr(ends[0], field)), np.asarray(getattr(ends[1], field))
        if field == "cost":
            cols = set(np.flatnonzero((a != b).any(axis=0)).tolist())
            assert cols == set(groups), (axis, cols)
            assert (b[:, list(groups)] > a[:, list(groups)]).all(), axis
        else:
            assert (b > a).all(), axis
