# These tests check the per-option for-sale cost stack in the simulation (V21 WP2,
# lead decision "For-sale stack in simulation", 2026-11-16): for-sale options use the
# fixed keys soft_cost_share_for_sale and builder_margin_for_sale (V11e, 1.12.x) in
# every draw, never the drawn soft and margin; rental options keep the drawn keys,
# byte for byte; the deterministic number equals the simulation at the median draw.
# Session V21 made them; the key values are planted (V11e registers the real ones).
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p.assumptions import AssumptionSet, load_assumptions
from b2p.draws import FOR_SALE_KEYS, draw_frame
from b2p.options import COST_GROUPS

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "assumptions" / "fl-2026q3.yaml"
V2 = ROOT / "assumptions" / "fl-2026q3-v2.yaml"
SOFT_FS, MARGIN_FS = 0.051, 0.0  # planted here; V11e registers the values


def _item(key: str, value: float, **extra: Any) -> dict[str, Any]:
    return {
        "key": key, "value": value, "unit": "ratio", "step": "pro_forma",
        "source": {"kind": "estimate", "ref": None, "verified": False},
        "note": "planted for a V21 test, never real", **extra,
    }  # fmt: skip


def with_keys(path: Path, tmp: Path, items: list[dict[str, Any]]) -> AssumptionSet:
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    new = {i["key"] for i in items}  # a planted item replaces a registered one
    content["assumptions"] = [
        a for a in content["assumptions"] if a["key"] not in new
    ] + items
    out = tmp / path.name
    out.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return load_assumptions(out)


def _without_keys(path: Path, tmp: Path) -> AssumptionSet:
    """The set with the for-sale keys removed (a run before V11e WP2d)."""
    tmp.mkdir(parents=True, exist_ok=True)
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    content["assumptions"] = [
        a for a in content["assumptions"] if a["key"] not in FOR_SALE_KEYS
    ]
    out = tmp / path.name
    out.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return load_assumptions(out)


def _planted(path: Path, tmp: Path) -> AssumptionSet:
    return with_keys(
        path, tmp,
        [_item(FOR_SALE_KEYS[0], SOFT_FS), _item(FOR_SALE_KEYS[1], MARGIN_FS)],
    )  # fmt: skip


def test_the_for_sale_keys_are_named_as_v11e_registers_them() -> None:
    assert FOR_SALE_KEYS == ("soft_cost_share_for_sale", "builder_margin_for_sale")


HARD = {
    "adu": "hard_cost_per_sqft",
    "classes_1_4": "hard_cost_scale_1_to_4_units",
    "class_5plus": "hard_cost_scale_5_plus_units",
}


@pytest.mark.parametrize("path", [V1, V2])
def test_for_sale_draws_hold_soft_and_margin_fixed(path: Path, tmp_path: Path) -> None:
    from b2p.draws import frame_of

    s = _planted(path, tmp_path)
    by = {
        a.key: float(a.value) for a in s.assumptions if isinstance(a.value, float | int)
    }
    rng = np.random.default_rng(5)
    n = 16
    v = {k: by[k] * rng.uniform(0.8, 1.2, n) for k in HARD.values()}
    soft_a = {**v, "soft_cost_share": rng.uniform(0.2, 0.3, n),
              "builder_margin": rng.uniform(0.1, 0.2, n)}  # fmt: skip
    soft_b = {**v, "soft_cost_share": rng.uniform(0.2, 0.3, n),
              "builder_margin": rng.uniform(0.1, 0.2, n)}  # fmt: skip
    fa, fb = frame_of(s, soft_a, n), frame_of(s, soft_b, n)
    assert fa.margin_k_for_sale == fb.margin_k_for_sale == 1.0 + MARGIN_FS
    assert fa.cost_mult_for_sale is not None and fb.cost_mult_for_sale is not None
    # the drawn soft share and margin never reach a for-sale option
    assert fa.cost_mult_for_sale.tobytes() == fb.cost_mult_for_sale.tobytes()
    for j, g in enumerate(COST_GROUPS):
        h, h0 = v[HARD[g]], by[HARD[g]]
        want = (h * (1.0 + SOFT_FS)) / (h0 * (1.0 + SOFT_FS))
        assert fa.cost_mult_for_sale[:, j].tobytes() == want.tobytes(), g
    assert not np.array_equal(fa.margin_k, fb.margin_k)  # rental margin is drawn


@pytest.mark.parametrize("path", [V1, V2])
def test_rental_draws_are_the_same_bytes_with_the_keys(
    path: Path, tmp_path: Path
) -> None:
    plain = draw_frame(_without_keys(path, tmp_path / "plain"), 64, 42)
    keyed = draw_frame(_planted(path, tmp_path), 64, 42)
    for name in ("cost_mult", "margin_k", "rent_mult", "interest_rate",
                 "loan_to_cost", "wind_mult", "cap_rate"):  # fmt: skip
        assert np.asarray(getattr(plain, name)).tobytes() == (
            np.asarray(getattr(keyed, name)).tobytes()
        ), name
    assert plain.cost_mult_for_sale is None and plain.margin_k_for_sale is None


def test_at_the_set_values_the_for_sale_multiplier_is_one(tmp_path: Path) -> None:
    """At the median draw (every key at its set value) the for-sale cost multiplier
    is exactly 1, so the simulation equals the deterministic pro forma there."""
    from b2p.draws import frame_of

    s = _planted(V2, tmp_path)
    f = frame_of(s, {}, 3)
    assert f.cost_mult_for_sale is not None
    assert (f.cost_mult_for_sale == 1.0).all()


def test_one_key_without_the_other_is_refused(tmp_path: Path) -> None:
    _without_keys(V2, tmp_path / "bare")
    s = with_keys(
        tmp_path / "bare" / V2.name, tmp_path, [_item(FOR_SALE_KEYS[0], SOFT_FS)]
    )
    with pytest.raises(ValueError, match="builder_margin_for_sale"):
        draw_frame(s, 64, 42)


def test_a_drawn_for_sale_key_is_refused(tmp_path: Path) -> None:
    dist = {"distribution": {"kind": "uniform", "low": 0.04, "high": 0.06}}
    s = with_keys(
        V2, tmp_path,
        [_item(FOR_SALE_KEYS[0], SOFT_FS, **dist), _item(FOR_SALE_KEYS[1], 0.0)],
    )  # fmt: skip
    with pytest.raises(ValueError, match="fixed"):
        draw_frame(s, 64, 42)


# --- the hazard evaluator (2.x) ------------------------------------------------------

import dataclasses  # noqa: E402

from b2p import hazard  # noqa: E402
from test_hazard import NO_CAP, _draws, _parcels  # noqa: E402

K_FS = 1.0 + MARGIN_FS


def _fs(u: hazard.Draws, seed: int) -> hazard.Draws:
    rng = np.random.default_rng(seed)
    cost_fs = rng.uniform(0.85, 1.15, np.asarray(u.cost).shape)
    return dataclasses.replace(u, cost_fs=cost_fs, k_fs=K_FS)


def test_for_sale_slots_read_the_fixed_stack_rental_slots_the_drawn_one() -> None:
    a = _parcels(41, 900, 3, 4, 2)
    u = _draws(41, 32, 2)
    u_fs = _fs(u, 41)
    got = hazard.margins(a, u_fs)
    plain = hazard.margins(a, u)
    fixed = hazard.margins(
        a, dataclasses.replace(u, cost=u_fs.cost_fs, k=np.full(u.n, K_FS))
    )
    sale = np.asarray(a.for_sale, bool) & np.asarray(a.valid, bool)
    rent = ~np.asarray(a.for_sale, bool) & np.asarray(a.valid, bool)
    assert sale.any() and rent.any()
    assert got[:, rent].tobytes() == plain[:, rent].tobytes()
    assert got[:, sale].tobytes() == fixed[:, sale].tobytes()


def test_the_settle_box_covers_the_for_sale_stack() -> None:
    """Settled atoms give the dense bytes (the box uses each slot's own cost and k)."""
    a = _parcels(42, 2000, 3, 4, 2)
    u = _fs(_draws(42, 32, 2), 42)
    u = dataclasses.replace(u, alpha=np.asarray(u.alpha) + 30.0)
    dense = hazard.evaluate(a, u, methods=NO_CAP, settle=False)
    fast = hazard.evaluate(a, u, methods=NO_CAP, settle=True)
    st = hazard._settle(a, u, hazard.NO_OVERRIDES, NO_CAP.option_rule)
    assert (st.p1 | st.p0 | st.skip).any()
    for name in ("units", "uncapped", "adu"):
        assert getattr(dense, name).tobytes() == getattr(fast, name).tobytes(), name


def test_soft_and_margin_do_not_enter_a_for_sale_slot() -> None:
    a = _parcels(43, 900, 3, 4, 2)
    u = _fs(_draws(43, 32, 2), 43)
    signs = hazard.registry_signs(a, u)
    sale = np.asarray(a.for_sale, bool) & np.asarray(a.valid, bool)
    for axis in ("soft_cost_share", "builder_margin"):
        assert (signs[axis][sale] == 0).all(), axis


def test_bad_for_sale_draws_are_refused() -> None:
    u = _draws(44, 16, 2)
    with pytest.raises(ValueError, match="cost_fs"):
        dataclasses.replace(u, cost_fs=np.ones((3, 3)), k_fs=1.0)
    with pytest.raises(ValueError, match="k_fs"):
        dataclasses.replace(u, cost_fs=np.ones(np.asarray(u.cost).shape), k_fs=None)


def test_the_hazard_draws_carry_the_for_sale_stack(tmp_path: Path) -> None:
    from b2p import hazard_draws

    s = _planted(V2, tmp_path)
    hd = hazard_draws.build(
        s, counties=["12001"], seed=42, e_ppf=lambda x: np.asarray(x),
        e_to_beta=[(0.0, 0.0), (1.0, 1.0)], shock_sd=0.0, shares=(1.0, 0.0, 0.0),
        points=4,
    )  # fmt: skip
    f = draw_frame(s, 64, 42)
    assert hd.u.k_fs == K_FS and hd.u.cost_fs is not None
    assert np.asarray(hd.u.cost_fs).shape == np.asarray(hd.u.cost).shape
    assert f.cost_mult_for_sale is not None


# --- the 1.x simulation (feasible_units, the financed kernels) ------------------------

from b2p.draws import FinanceDraws  # noqa: E402
from b2p.histograms import Stratum, bin_edges, from_points  # noqa: E402
from b2p.simulate import brute_force_financed, feasible_units  # noqa: E402
from test_financing import OPTS, TERMS  # noqa: E402


def _sale_case(seed: int, n: int = 500) -> tuple[Any, Any]:
    rng = np.random.default_rng(seed)
    strata = [Stratum("12001", "s", "bill", o, "vacant") for o in OPTS]
    st = np.sort(rng.integers(0, len(OPTS), n))
    h_ = rng.uniform(1e5, 6e5, n)
    o_ = rng.uniform(0.0, 1e5, n)
    f_ = rng.uniform(0.0, 3e5, n)
    v_ = (1.2 * (h_ + o_) + f_) * rng.uniform(0.8, 1.25, n)
    fin = np.stack([v_, h_, o_, f_], axis=1)
    units = rng.integers(1, 5, n).astype(float)
    sale = (rng.random(n) < 0.4).astype(np.int64)
    h = from_points(strata, st, np.ones(n), np.ones(n), units,
                    bin_edges(0.25, 4.0, 8), valuation=sale, fin=fin,
                    finance=TERMS)  # fmt: skip
    return h, (st, fin, units, sale)


def _fs_draws(seed: int, n: int = 129) -> tuple[Any, Any, FinanceDraws, Any]:
    rng = np.random.default_rng(seed)
    c = rng.uniform(0.85, 1.2, (n, 3))
    c_fs = rng.uniform(0.9, 1.1, (n, 3))
    r = rng.uniform(0.85, 1.15, n)
    f = FinanceDraws(1.0 + rng.uniform(0.10, 0.20, n),
                     np.maximum(0.08 + 0.01 * rng.standard_normal(n), 1e-9),
                     rng.uniform(0.6, 0.8, n))  # fmt: skip
    return c, r, f, c_fs


def _brute_fs(case: Any, c: Any, r: Any, f: FinanceDraws, c_fs: Any) -> Any:
    st, fin, units, sale = case
    out = np.zeros((len(OPTS), r.size))
    for i in range(st.size):
        o = OPTS[st[i]]
        g = st[i]  # OPTS are in COST_GROUPS order: adu, classes_1_4, class_5plus
        if sale[i]:
            ok = brute_force_financed(
                fin[i], TERMS.alpha[o], TERMS.cap[o], TERMS.tau,
                c_fs[:, g], np.ones(r.size), np.full(r.size, K_FS), f.rate, f.ltc,
            )  # fmt: skip
        else:
            ok = brute_force_financed(
                fin[i], TERMS.alpha[o], TERMS.cap[o], TERMS.tau,
                c[:, g], r, f.k, f.rate, f.ltc,
            )  # fmt: skip
        out[st[i]] += units[i] * ok
    return out


@pytest.mark.parametrize("seed", [1, 2])
def test_1x_for_sale_atoms_read_the_fixed_stack_draw_by_draw(seed: int) -> None:
    h, case = _sale_case(seed)
    c, r, f, c_fs = _fs_draws(seed + 20)
    got, _ = feasible_units(h, c, r, finance=f, for_sale=(c_fs, K_FS))
    want = _brute_fs(case, c, r, f, c_fs)
    assert np.abs(got - want).max() <= 1e-12 * max(1.0, np.abs(want).max())
    assert want.sum() > 0


def test_1x_without_the_stack_the_bytes_do_not_move() -> None:
    h, _ = _sale_case(3)
    c, r, f, _ = _fs_draws(23)
    a, pa = feasible_units(h, c, r, finance=f)
    b, pb = feasible_units(h, c, r, finance=f, for_sale=None)
    assert a.tobytes() == b.tobytes() and pa.tobytes() == pb.tobytes()


def test_1x_rental_atoms_are_the_same_bytes_with_the_stack() -> None:
    h, (st, fin, units, sale) = _sale_case(4)
    c, r, f, c_fs = _fs_draws(24)
    rent_only = from_points(
        h.strata, st[sale == 0], np.ones(int((sale == 0).sum())),
        np.ones(int((sale == 0).sum())), units[sale == 0], bin_edges(0.25, 4.0, 8),
        valuation=sale[sale == 0], fin=fin[sale == 0], finance=TERMS,
    )  # fmt: skip
    a, _ = feasible_units(rent_only, c, r, finance=f)
    b, _ = feasible_units(rent_only, c, r, finance=f, for_sale=(c_fs, K_FS))
    assert a.tobytes() == b.tobytes()


# --- the 1.x benchmark-4 r_dev path -------------------------------------------------


@pytest.mark.parametrize("spread", [0.15, 0.01])
def test_r_dev_path_for_sale_options_read_the_fixed_stack(spread: float) -> None:
    """A brute force re-run per draw: the townhouse (for sale) reads value 1 and the
    for-sale cost multiplier; the other options the drawn cost and rent."""
    from dataclasses import replace

    from b2p.histograms import feasible_rule, option_choice
    from b2p.pipeline import RUN_OPTIONS
    from b2p.rdev import RDev, price, sums
    from test_rdev import K, _synthetic_path

    base = _synthetic_path(400, 13)
    sale = np.zeros(base.units.shape, dtype=bool)
    sale[RUN_OPTIONS.index("townhouse")] = True
    p = replace(base, for_sale=sale)
    n = 64
    rng = np.random.default_rng(6)
    u = 0.5 + (rng.uniform(0.0, 1.0, n) - 0.5) * (1.0 if spread > 0.1 else 0.1)
    c = np.exp(rng.normal(0.0, spread, (n, 3)))
    c_fs = np.exp(rng.normal(0.0, spread, (n, 3)))
    rent = np.exp(rng.normal(0.0, spread, n))
    got_u, got_p = sums(p, p.stratum, K, c, rent, u, for_sale=(c_fs, K_FS))
    want_u = np.zeros((K, n))
    want_p = np.zeros((K, n))
    rows = np.arange(p.parcels)
    r = RDev(tuple(p.low), tuple(p.high), p.q0)
    for d in range(n):
        res, bc, br = price(p, rows, r.at(u[d : d + 1])[0])
        best = option_choice(p.allowed, p.units, p.computed, res - p.floor, True)
        for i in range(p.parcels):
            o = int(best[i])
            rr = 1.0 if sale[o, i] else rent[d]
            cc = (c_fs if sale[o, i] else c)[d, p.group[o]]
            ok = feasible_rule(bc[o, i : i + 1], br[o, i : i + 1], cc, rr)
            if ok[0]:
                want_u[o, d] += p.units[o, i]
                want_p[o, d] += 1
    assert np.array_equal(got_u, want_u) and np.array_equal(got_p, want_p)
    same_u, same_p = sums(p, p.stratum, K, c, rent, u)
    plain_u, plain_p = sums(p, p.stratum, K, c, rent, u, for_sale=None)
    assert (
        same_u.tobytes() == plain_u.tobytes() and same_p.tobytes() == plain_p.tobytes()
    )


# --- the deterministic terms and the median draw ---------------------------------


def test_deterministic_terms_equal_the_simulation_at_the_median_draw() -> None:
    """At the median draw (every key at its set value) a for-sale atom reads cost 1
    and 1 + the fixed margin, which is what the deterministic terms give it
    (V11e's FinanceTerms.k0_by_option / k0_of)."""
    h, _ = _sale_case(5)
    det = dataclasses.replace(
        h, finance=dataclasses.replace(TERMS, k0_by_option=dict.fromkeys(OPTS, K_FS))
    )
    one = np.ones((1, 3))
    at_median = FinanceDraws(np.array([TERMS.k0]), np.array([TERMS.rate0]),
                             np.array([TERMS.ltc0]))  # fmt: skip
    sim, _ = feasible_units(det, one, np.ones(1), finance=at_median,
                            for_sale=(one, K_FS))  # fmt: skip
    deterministic, _ = feasible_units(det, one, np.ones(1))
    assert sim.tobytes() == deterministic.tobytes()
    # and the for-sale stack is what moved it
    plain, _ = feasible_units(h, one, np.ones(1))
    assert not np.array_equal(plain, deterministic)


def test_p_profit_reads_for_sale_rows_at_the_fixed_stack(tmp_path: Path) -> None:
    from b2p.draws import frame_of
    from b2p.simulate import p_profit

    s = _planted(V1, tmp_path)
    rng = np.random.default_rng(9)
    n = 32
    v = {"hard_cost_per_sqft": 200.0 * rng.uniform(0.8, 1.2, n),
         "soft_cost_share": rng.uniform(0.2, 0.3, n),
         "builder_margin": rng.uniform(0.1, 0.2, n)}  # fmt: skip
    frame = frame_of(s, v, n)
    m = 40
    fin = np.stack(
        [rng.uniform(5e5, 9e5, m), rng.uniform(2e5, 4e5, m),
         rng.uniform(0, 5e4, m), rng.uniform(1e5, 3e5, m)], axis=1,
    )  # fmt: skip
    options = np.array(["adu"] * m)
    sale = rng.random(m) < 0.5
    bc = np.ones(m)
    got = p_profit(bc, bc, frame, options=options, for_sale=sale, fin=fin,
                   terms=TERMS)  # fmt: skip
    f = frame.finance()
    assert f is not None and frame.cost_mult_for_sale is not None
    want = np.zeros(m)
    for d in range(n):
        for i in range(m):
            if sale[i]:
                c, k, r = frame.cost_mult_for_sale[d, 0], K_FS, 1.0
            else:
                c, k, r = frame.cost_mult[d, 0], f.k[d], float(frame.rent_mult[d])
            w = float(f.wind[d]) if f.wind is not None else 1.0
            want[i] += brute_force_financed(
                fin[i], TERMS.alpha["adu"], TERMS.cap["adu"], TERMS.tau, c, r, k,
                f.rate[d], f.ltc[d], wind=w,
            )  # fmt: skip
    assert np.allclose(got, want / n, rtol=0, atol=1e-12)


def test_derive_v2_carries_the_for_sale_keys(tmp_path: Path) -> None:
    """V11e registered the keys in 1.12.1; derive_v2 copies them into the 2.x set,
    so the no-drift test keeps the two files equal."""
    from b2p.assumptions import derive_v2

    v1 = {a.key: a for a in load_assumptions(V1).assumptions}
    assert all(k in v1 for k in FOR_SALE_KEYS)
    out = tmp_path / "v2.yaml"
    out.write_text(derive_v2(V1.read_text(encoding="utf-8")), encoding="utf-8")
    by = {a.key: a for a in load_assumptions(out).assumptions}
    for k in FOR_SALE_KEYS:
        assert by[k].value == v1[k].value and by[k].source == v1[k].source, k
    shipped = {a.key: a.value for a in load_assumptions(V2).assumptions}
    assert all(shipped[k] == v1[k].value for k in FOR_SALE_KEYS)


# --- one deterministic for-sale margin for both paths (V11e k0_of, lead decision) -----


def test_the_agreement_check_and_the_simulation_read_the_same_for_sale_margin() -> None:
    """The deterministic agreement check (_agree_fin, V11e) prices an option at
    FinanceTerms.k0_of(option); the simulation's deterministic for-sale k must be
    that same value for every option valued for sale, from the same run.json
    financing block."""
    from b2p.histograms import FinanceTerms
    from b2p.pipeline import financing_report
    from b2p.simulate import _for_sale_of
    from test_proforma import default_params

    params = default_params()
    terms = FinanceTerms.from_report(financing_report(params))
    sale_opts = financing_report(params)["for_sale_stack"]["options"]
    assert sale_opts
    h, _ = _sale_case(6)
    h = dataclasses.replace(
        h, finance=dataclasses.replace(
            TERMS, k0=terms.k0, k0_by_option={
                o: terms.k0_of(sale_opts[0]) for o in OPTS
            },
        ),
    )  # fmt: skip
    got = _for_sale_of(h, np.ones((4, 3)), None, None)
    assert got is not None
    for o in sale_opts:
        assert got[1] == terms.k0_of(o) == 1.0 + params["builder_margin_for_sale"], o
    assert got[1] != terms.k0  # the rental margin is a different number


def test_a_run_without_a_for_sale_stack_reads_none() -> None:
    from b2p.simulate import _for_sale_of

    h, _ = _sale_case(7)
    assert h.finance is not None and not h.finance.k0_by_option
    assert _for_sale_of(h, np.ones((4, 3)), None, None) is None


def test_for_sale_options_with_two_margins_are_refused() -> None:
    from b2p.simulate import _for_sale_of

    h, _ = _sale_case(8)
    two = {OPTS[0]: K_FS, OPTS[1]: K_FS + 0.1, OPTS[2]: K_FS}
    h = dataclasses.replace(h, finance=dataclasses.replace(TERMS, k0_by_option=two))
    with pytest.raises(ValueError, match="one for-sale margin"):
        _for_sale_of(h, np.ones((4, 3)), None, None)


def test_a_for_sale_atom_whose_option_has_no_for_sale_margin_is_refused() -> None:
    from b2p.simulate import _for_sale_of

    h, (st, _, _, sale) = _sale_case(9)
    assert (sale[st == 0] == 1).any()
    part = {OPTS[1]: K_FS, OPTS[2]: K_FS}  # OPTS[0] has for-sale atoms, no margin
    h = dataclasses.replace(h, finance=dataclasses.replace(TERMS, k0_by_option=part))
    with pytest.raises(ValueError, match="no for-sale margin"):
        _for_sale_of(h, np.ones((4, 3)), None, None)


# --- Draws.from_frame: the same deterministic for-sale fallback (lead, WP2 check) ----

from b2p.draws import DrawFrame  # noqa: E402
from b2p.histograms import FinanceTerms  # noqa: E402


def _hand_frame(n: int = 3, **extra: Any) -> DrawFrame:
    """A frame without drawn finance (frame.finance() None): deterministic terms."""
    base: dict[str, Any] = dict(
        cost_mult=np.array([[1.0, 1.1, 1.2]] * n), rent_mult=np.ones(n),
        cap_rate=np.full(n, 0.06), interest_rate=np.full(n, 0.08),
        take_up=np.zeros((n, 3)), veto=np.zeros(n), keys=[],
    )  # fmt: skip
    return DrawFrame(**{**base, **extra})


def _terms(by: dict[str, float]) -> FinanceTerms:
    return FinanceTerms(1.15, 0.08, 0.7, 0.0, {}, {}, k0_by_option=by)


def test_from_frame_takes_the_terms_for_sale_margin_when_the_frame_has_none() -> None:
    """Like simulate._for_sale_of: a deterministic frame without the stack reads the
    for-sale margin of the run's terms (k0_of, the value _agree_fin reads) at the
    frame's own cost."""
    frame = _hand_frame()
    assert frame.finance() is None and frame.margin_k_for_sale is None
    terms = _terms(dict.fromkeys(("townhouse", "single_family_detached"), K_FS))
    u = hazard.Draws.from_frame(frame, terms, np.zeros((1, 4)), 0.0)
    assert u.k_fs == terms.k0_of("townhouse") == K_FS
    assert np.asarray(u.cost_fs).tobytes() == np.asarray(u.cost).tobytes()
    assert np.all(np.asarray(u.k) == terms.k0)  # rental rows keep k0


def test_from_frame_without_a_stack_anywhere_has_none() -> None:
    u = hazard.Draws.from_frame(_hand_frame(), _terms({}), np.zeros((1, 4)), 0.0)
    assert u.k_fs is None and u.cost_fs is None


def test_from_frame_refuses_a_frame_and_terms_that_disagree() -> None:
    frame = _hand_frame(
        cost_mult_for_sale=np.array([[1.0, 1.0, 1.0]] * 3), margin_k_for_sale=K_FS
    )
    terms = _terms({"townhouse": K_FS + 0.05})
    with pytest.raises(ValueError, match="for-sale margin"):
        hazard.Draws.from_frame(frame, terms, np.zeros((1, 4)), 0.0)
    same = hazard.Draws.from_frame(frame, _terms({"townhouse": K_FS}),
                                   np.zeros((1, 4)), 0.0)  # fmt: skip
    assert same.k_fs == K_FS


def test_from_frame_and_the_simulation_read_the_same_for_sale_margin() -> None:
    """One helper for both: the two paths can never diverge."""
    from b2p.simulate import _for_sale_of

    terms = _terms(dict.fromkeys(OPTS, K_FS))
    h, _ = _sale_case(10)
    h = dataclasses.replace(h, finance=dataclasses.replace(
        TERMS, k0_by_option=terms.k0_by_option))  # fmt: skip
    sim = _for_sale_of(h, np.ones((3, 3)), None, None)
    u = hazard.Draws.from_frame(_hand_frame(), terms, np.zeros((1, 4)), 0.0)
    assert sim is not None and sim[1] == u.k_fs
