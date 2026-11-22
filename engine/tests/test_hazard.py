"""Tests of the hazard evaluator b2p.hazard (ARCH-11, D-1.1, D-1.41, D-4.5).

They check evaluate against a plain per-parcel brute force at 1e-12, against the
independent V16 oracle within its committed tolerances, and the method contract of
AMENDMENT-A2. Every input is synthetic. Session V17 made this file.
"""

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from b2p import hazard, methods
from b2p.draws import cap_factor
from b2p.hazard import Adu, Atoms, Draws, Overrides

from oracle import model

ROOT = Path(__file__).resolve().parents[2]
TOL = yaml.safe_load((ROOT / "oracle" / "tolerances.yaml").read_text("utf-8"))[
    "outputs"
]
C = len(hazard.CLASSES)
ORACLE_CLASS = {"1": 0, "2": 1, "3-4": 2, "5+": 3}


def close(name: str, got: Any, want: Any) -> None:
    """Assert got == want within the V16 oracle's committed tolerance of name."""
    t = TOL[name]
    g, w = np.asarray(got, dtype=np.float64), np.asarray(want, dtype=np.float64)
    assert g.shape == w.shape, (name, g.shape, w.shape)
    bad = np.abs(g - w) > t["atol"] + t["rtol"] * np.abs(w)
    assert not bad.any(), (name, g[bad][:3], w[bad][:3])


def tight(got: Any, want: Any) -> None:
    """Assert got == want at 1e-12 (absolute plus relative)."""
    g, w = np.asarray(got, dtype=np.float64), np.asarray(want, dtype=np.float64)
    assert g.shape == w.shape, (g.shape, w.shape)
    bad = np.abs(g - w) > 1e-12 + 1e-12 * np.abs(w)
    assert not bad.any(), (g[bad][:3], w[bad][:3], int(bad.sum()))


def unit_atoms(g: Any, units: Any, valid: Any = None, adu: bool = False) -> Atoms:
    """Atoms whose option margins are exactly g at the neutral draws: acquisition
    1, no cost, value 1 + g, so RLV / acquisition - 1 = g. One row, one county."""
    g = np.asarray(g, dtype=np.float64)
    a, k = g.shape
    fin = np.zeros((a, k, hazard.NFIN))
    fin[:, :, 0] = 1.0 + g
    fin[:, :, 3] = 1.0
    u = np.broadcast_to(np.asarray(units, dtype=np.float64), (a, k)).copy()
    cls = np.array([ORACLE_CLASS[model.bps_class(int(x))] for x in u.ravel()])
    ok = np.ones((a, k), bool) if valid is None else np.asarray(valid, bool)
    extra = None
    if adu:  # an ADU of value 2 and cost 1: g_ADU = (2 - 1) / 1 = 1
        afin = np.zeros((a, hazard.NFIN))
        afin[:, 0], afin[:, 2] = 2.0, 1.0
        extra = Adu(afin, np.zeros(a), np.ones(a), np.ones(a, bool))
    return Atoms(
        row=np.zeros(a, np.int64),
        n_rows=1,
        county=np.zeros(a, np.int64),
        parcels=np.ones(a),
        millage=np.zeros(a),
        fin=fin,
        carry=np.zeros((a, k)),
        cap=np.ones((a, k)),
        units=u,
        cls=cls.reshape(a, k),
        group=np.ones((a, k), np.int64),
        for_sale=np.zeros((a, k), bool),
        valid=ok,
        tau=0.0,
        adu=extra,
    )


def neutral(
    n: int,
    alpha: Any,
    beta: Any,
    shock: Any = 0.0,
    alpha_adu: Any = -np.inf,
    counties: int = 1,
) -> Draws:
    """Draws with every multiplier 1 and no financing: only the hazard inputs move."""
    one = np.ones(n)
    return Draws(
        cost=np.ones((n, 3)),
        premium=one,
        cap_rate=np.full(n, 0.05),
        cap0=0.05,
        k=one,
        rate=np.zeros(n),
        ltc=np.zeros(n),
        wind=one,
        alpha=np.broadcast_to(np.asarray(alpha, np.float64), (n, counties, C)).copy(),
        shock=np.broadcast_to(np.asarray(shock, np.float64), (n, counties)).copy(),
        beta=np.broadcast_to(np.asarray(beta, np.float64), (n,)).copy(),
        alpha_adu=np.broadcast_to(
            np.asarray(alpha_adu, np.float64), (n, counties)
        ).copy(),
    )


# V21: the max_g tests pin max_g@1.0.0 (the registry default is smooth_max@2.0.0)
MAX_G = methods.ref("option_rule", "max_g")
NO_CAP = methods.resolve(
    {
        **methods.default_methods(),
        "option_rule": MAX_G,
        "demand_ceiling": methods.ref("demand_ceiling", "none"),
    }
)


@pytest.fixture
def pin_max_g(monkeypatch: pytest.MonkeyPatch) -> None:
    """V21: a test of the max_g path and its settle runs with max_g@1.0.0 as the
    registry default (smooth_max@2.0.0 is the default since 2026-11-19)."""
    monkeypatch.setattr(
        methods, "DEFAULTS", {**methods.DEFAULTS, "option_rule": "max_g"}
    )


pytestmark = pytest.mark.usefixtures("pin_max_g")


# --- the V16 oracle -----------------------------------------------------------


def test_golden_synthetic_fixture_of_the_v16_oracle() -> None:
    f = json.loads((ROOT / "oracle/fixtures/golden_synthetic.json").read_text("utf-8"))
    i, want = f["inputs"], f["expected"]
    alpha = np.zeros(C)
    opts = i["options"]
    atoms = unit_atoms([[o["g"] for o in opts]], [[o["units"] for o in opts]], adu=True)
    logit = math.log(i["adu_probability"] / (1 - i["adu_probability"]))
    u = neutral(1, alpha, i["beta"], alpha_adu=logit)
    got = hazard.evaluate(atoms, u, methods=NO_CAP)
    close(
        "five_year_redevelopment_units",
        got.uncapped[0, 0],
        want["five_year_redevelopment_units"],
    )
    close("five_year_adu_units", got.adu[0, 0], want["five_year_adu_units"])
    cls = ORACLE_CLASS[want["max_g_option_class"]]
    assert np.flatnonzero(got.units[0, :, 0]).tolist() == [cls]
    today = i["today_options"]
    base = hazard.evaluate(
        unit_atoms([[o["g"] for o in today]], [[o["units"] for o in today]]),
        u,
        methods=NO_CAP,
    )
    close(
        "bill_minus_today_units",
        got.uncapped[0, 0] - base.uncapped[0, 0],
        want["bill_minus_today_units"],
    )


def _random_lots(seed: int, lots: int, k: int) -> tuple[Any, ...]:
    rng = np.random.default_rng(seed)
    g = rng.normal(0.0, 1.5, (lots, k))
    g[rng.random((lots, k)) < 0.15] = 0.25  # ties across slots
    units = rng.choice([1, 2, 3, 4, 5, 6, 40], (lots, k))
    valid = rng.random((lots, k)) < 0.8
    return g, units, valid


def test_max_g_matches_the_v16_oracle() -> None:
    """Every lot and draw: pick, class, units, annual hazard, five-year units and
    ADUs equal the independent oracle within its committed tolerances."""
    lots, k, n = 60, 4, 7
    g, units, valid = _random_lots(11, lots, k)
    rng = np.random.default_rng(12)
    alpha = rng.normal(-3.0, 2.0, (n, 1, C))
    alpha[0, 0, 0], alpha[1, 0, 3] = np.inf, -np.inf
    beta = np.abs(rng.normal(1.0, 1.0, n))
    beta[2] = 0.0
    shock = rng.normal(0.0, 0.5, (n, 1))
    alpha_adu = rng.normal(-1.0, 1.0, (n, 1))
    atoms = unit_atoms(g, units, valid, adu=True)
    u = neutral(n, alpha, beta, shock, alpha_adu)
    parcel = Atoms(**{**atoms.__dict__, "row": np.arange(lots), "n_rows": lots})
    got = hazard.evaluate(parcel, u, methods=NO_CAP)
    _, keep = methods.max_g(
        np.where(valid, g, -np.inf)[None].repeat(n, axis=0),
        alpha,
        shock,
        beta,
        np.zeros(lots, np.int64),
        atoms.units,
        atoms.cls,
        valid,
    )
    for d in range(n):
        for j in range(lots):
            slots = np.flatnonzero(valid[j])
            options = [
                model.Option(
                    float(g[j, s]),
                    int(units[j, s]),
                    float(alpha[d, 0, atoms.cls[j, s]]),
                )
                for s in slots
            ]
            p_adu = model.sigmoid(float(alpha_adu[d, 0] + beta[d] * 1.0))
            want = model.evaluate(
                options, float(beta[d]), shock=float(shock[d, 0]), adu_probability=p_adu
            )
            where = (d, j)
            close(
                "five_year_redevelopment_units",
                got.uncapped[j, d],
                want["five_year_redevelopment_units"],
            )
            close("five_year_adu_units", got.adu[j, d], want["five_year_adu_units"])
            row = got.units[j, :, d]
            if want["five_year_redevelopment_units"] > 0:
                cls = ORACLE_CLASS[want["max_g_option_class"]]
                assert np.flatnonzero(row).tolist() == [cls], where
                picked = int(slots[want["max_g_option_index"]])
                assert atoms.units[j, picked] == want["max_g_option_units"], where
            else:
                assert not row.any(), where
            tight(keep[d, j], (1.0 - want["annual_hazard"]) ** 5)


def test_mnl_matches_the_v16_oracle() -> None:
    f = json.loads((ROOT / "oracle/fixtures/golden_mnl.json").read_text("utf-8"))
    i, want = f["inputs"], f["expected"]
    g0 = np.array([[[o["g"] for o in i["options"]]]])
    un = np.array([[float(o["units"]) for o in i["options"]]])
    cls = np.array([[ORACLE_CLASS[model.bps_class(int(x))] for x in un[0]]])
    a0 = np.zeros((1, 1, C))
    a0[0, 0, cls[0]] = [o["alpha"] for o in i["options"]]
    none = np.zeros(1, np.int64)
    by, keep = methods.mnl(
        g0, a0, np.zeros((1, 1)), np.array([float(i["beta"])]), none, un, cls,
        np.ones((1, 2), bool),
    )  # fmt: skip
    close(
        "mnl_five_year_redevelopment_units",
        by.sum(),
        want["mnl_five_year_redevelopment_units"],
    )
    close(
        "mnl_five_year_house_retention_probability",
        keep[0, 0],
        want["mnl_five_year_house_retention_probability"],
    )
    lots, k, n = 40, 4, 5
    g, units, valid = _random_lots(21, lots, k)
    valid[:, 0] = True
    rng = np.random.default_rng(22)
    alpha = rng.normal(-2.0, 1.5, (n, C))
    beta = np.abs(rng.normal(1.0, 1.0, n))
    shock = rng.normal(0.0, 0.5, n)
    cls = np.array([[ORACLE_CLASS[model.bps_class(int(x))] for x in r] for r in units])
    by, keep = methods.mnl(
        np.where(valid, g, -np.inf)[None].repeat(n, axis=0),
        alpha[:, None, :],
        shock[:, None],
        beta,
        np.zeros(lots, np.int64),
        units.astype(np.float64),
        cls,
        valid,
    )
    for d in range(n):
        for j in range(lots):
            options = [
                model.Option(
                    float(g[j, s]), int(units[j, s]), float(alpha[d, cls[j, s]])
                )
                for s in np.flatnonzero(valid[j])
            ]
            w = model.evaluate(
                options, float(beta[d]), shock=float(shock[d]), method="mnl"
            )
            close(
                "mnl_five_year_redevelopment_units",
                by[d, j].sum(),
                w["mnl_five_year_redevelopment_units"],
            )
            close(
                "mnl_five_year_house_retention_probability",
                keep[d, j],
                w["mnl_five_year_house_retention_probability"],
            )


def test_mnl_is_not_registered() -> None:
    """A2-M10: the bench gate is not judged yet, so mnl stays a candidate."""
    assert "mnl" not in methods.REGISTRY["option_rule"]
    assert methods.MNL_CANDIDATE.needs_refit and not methods.MNL_CANDIDATE.monotone_in_z


def test_margin_is_rlv_over_acquisition_minus_one_on_the_oracle_pro_forma() -> None:
    """g = RLV / acquisition - 1 (A1-5a row 2), RLV from the oracle's pro forma."""
    value, hard, soft, mult = 900_000.0, 300_000.0, 0.2, 1.1
    fees, parking, review, margin, acq = 20_000.0, 15_000.0, 5_000.0, 0.12, 210_000.0
    rate, ltc, cap, tau, months = 0.08, 0.65, 0.8, 0.0055, 14.7
    carry_f = 0.5 * (months + 2) / 12
    total = hard * (1 + soft) * mult + fees + parking + review
    loan = min(ltc * total, cap * value)
    pf = model.pro_forma(
        value,
        hard_cost=hard,
        soft_share=soft,
        cost_multiplier=mult,
        fees=fees,
        parking=parking,
        review=review,
        carry=carry_f * rate * loan,
        loan_closing_taxes=tau * loan,
        builder_margin=margin,
        acquisition=acq,
    )
    fin = np.zeros((1, 1, hazard.NFIN))
    fin[0, 0, :4] = value, hard * (1 + soft), fees + parking + review, acq
    atoms = Atoms(
        row=np.zeros(1, np.int64),
        n_rows=1,
        county=np.zeros(1, np.int64),
        parcels=np.ones(1),
        millage=np.zeros(1),
        fin=fin,
        carry=np.full((1, 1), carry_f),
        cap=np.full((1, 1), cap),
        units=np.ones((1, 1)),
        cls=np.zeros((1, 1), np.int64),
        group=np.ones((1, 1), np.int64),
        for_sale=np.zeros((1, 1), bool),
        valid=np.ones((1, 1), bool),
        tau=tau,
    )
    u = neutral(1, np.zeros(C), 1.0)
    u = Draws(
        **{
            **u.__dict__,
            "cost": np.full((1, 3), mult),
            "k": np.array([1 + margin]),
            "rate": np.array([rate]),
            "ltc": np.array([ltc]),
        }
    )
    g = hazard.margins(atoms, u)
    tight(g[0, 0, 0], pf["residual_land_value"] / acq - 1.0)
    assert not math.isclose(g[0, 0, 0], pf["margin_g"])  # not the retired form


# --- brute force per parcel -----------------------------------------------------


def _parcels(seed: int, lots: int, k: int, rows: int, counties: int) -> Atoms:
    rng = np.random.default_rng(seed)
    base = max(lots // 4, 1)  # few distinct lots, so atoms merge
    pick = np.sort(rng.integers(0, base, lots))
    fin = np.zeros((base, k, hazard.NFIN))
    fin[:, :, 0] = rng.uniform(2e5, 3e6, (base, k))
    fin[:, :, 1] = rng.uniform(1e5, 1.5e6, (base, k))
    fin[:, :, 2] = rng.uniform(1e3, 2e5, (base, k))
    fin[:, :, 3] = rng.uniform(5e4, 9e5, (base, k))
    fin[:, :, 4] = rng.uniform(0, 3e4, (base, k))
    fin[:, :, 5] = rng.uniform(0, 5e4, (base, k))
    units = rng.choice([1.0, 2.0, 4.0, 6.0, 48.0], (base, k))
    cls = np.select([units == 1, units == 2, units <= 4], [0, 1, 2], 3)
    valid = rng.random((base, k)) < 0.75
    afin = np.zeros((base, hazard.NFIN))
    afin[:, 0] = rng.uniform(8e4, 3e5, base)
    afin[:, 1] = rng.uniform(5e4, 2e5, base)
    afin[:, 2] = rng.uniform(0, 2e4, base)
    afin[:, 4:] = rng.uniform(0, 4e3, (base, 2))
    row = np.sort(rng.integers(0, rows, base))
    a = Atoms(
        row=row,
        n_rows=rows,
        county=rng.integers(0, counties, base),
        parcels=np.ones(base),
        millage=rng.choice([0.0, 17.5, 21.25], base),
        fin=fin,
        carry=rng.uniform(0.5, 0.9, (base, k)),
        cap=rng.choice([0.8, 0.85], (base, k)),
        units=units,
        cls=cls,
        group=np.where(cls == 3, 2, 1),
        for_sale=rng.random((base, k)) < 0.3,
        valid=valid,
        tau=0.0055,
        adu=Adu(
            afin,
            rng.uniform(0.5, 0.7, base),
            np.full(base, 0.85),
            rng.random(base) < 0.6,
        ),
    )
    order = np.argsort(a.row[pick], kind="stable")
    return _take(a, pick[order])


def _take(a: Atoms, i: Any) -> Atoms:
    d = a.adu
    assert d is not None
    return Atoms(
        row=a.row[i],
        n_rows=a.n_rows,
        county=a.county[i],
        parcels=a.parcels[i],
        millage=a.millage[i],
        fin=a.fin[i],
        carry=a.carry[i],
        cap=a.cap[i],
        units=a.units[i],
        cls=a.cls[i],
        group=a.group[i],
        for_sale=a.for_sale[i],
        valid=a.valid[i],
        tau=a.tau,
        adu=Adu(d.fin[i], d.carry[i], d.cap[i], d.valid[i]),
    )


def _draws(seed: int, n: int, counties: int) -> Draws:
    rng = np.random.default_rng(seed)
    return Draws(
        cost=rng.uniform(0.8, 1.4, (n, 3)),
        premium=rng.uniform(0.8, 1.3, n),
        cap_rate=rng.uniform(0.04, 0.07, n),
        cap0=0.055,
        k=rng.uniform(1.05, 1.2, n),
        rate=rng.uniform(0.05, 0.11, n),
        ltc=rng.uniform(0.5, 0.8, n),
        wind=rng.uniform(0.5, 1.5, n),
        alpha=rng.normal(-3.0, 1.0, (n, counties, C)),
        shock=rng.normal(0.0, 0.4, (n, counties)),
        beta=np.abs(rng.normal(1.5, 1.0, n)),
        alpha_adu=rng.normal(-4.0, 1.0, (n, counties)),
    )


def _residual(
    f: Any,
    carry: float,
    cap: float,
    tau: float,
    c: float,
    r: float,
    q: float,
    u: Draws,
    d: int,
    fee: float,
) -> tuple[float, float]:
    """Return (residual, total cost) of one option at draw d, in plain floats."""
    total = c * f[1] + (f[2] + fee)
    value = r * f[0] - (q * f[4] + q * u.wind[d] * f[5])
    phi = carry * u.rate[d] + tau
    cost = u.k[d] * total + phi * min(u.ltc[d] * total, cap * value)
    return value - cost, cost


def brute(
    a: Atoms, u: Draws, ov: Overrides = hazard.NO_OVERRIDES, rule: str = "max_g"
) -> tuple[Any, Any]:
    """Return (units (rows, C, n), adu (rows, n)) lot by lot and draw by draw."""
    units = np.zeros((a.n_rows, C, u.n))
    adu = np.zeros((a.n_rows, u.n))
    assert a.adu is not None
    fee = ov.fee_per_unit * ov.fee_multiplier
    for j in range(a.size):
        for d in range(u.n):
            q = float(cap_factor(u.cap0, u.cap_rate[d], a.millage[j]))
            r = float(u.premium[d]) * q * ov.rent_scale
            co = int(a.county[j])
            best, best_g = -1, -math.inf
            for s in range(a.valid.shape[1]):
                if not a.valid[j, s]:
                    continue
                rs, qs = (1.0, 1.0) if a.for_sale[j, s] else (r, q)
                c = float(u.cost[d, a.group[j, s]]) * ov.cost_scale
                rlv, _ = _residual(
                    a.fin[j, s],
                    a.carry[j, s],
                    a.cap[j, s],
                    a.tau,
                    c,
                    rs,
                    qs,
                    u,
                    d,
                    fee * a.units[j, s],
                )
                g = rlv / a.fin[j, s, 3] - 1.0
                if g > best_g:
                    best, best_g = s, g
            p = 0.0
            if best >= 0:
                cl = int(a.cls[j, best])
                z = u.alpha[d, co, cl] + u.shock[d, co] + u.beta[d] * best_g
                p = model.sigmoid(float(z))
                units[a.row[j], cl, d] += (
                    a.parcels[j] * a.units[j, best] * model.five_year_probability(p)
                )
            if a.adu.valid[j]:
                c = float(u.cost[d, hazard.ADU_GROUP]) * ov.cost_scale
                rlv, cost = _residual(
                    a.adu.fin[j],
                    a.adu.carry[j],
                    a.adu.cap[j],
                    a.tau,
                    c,
                    r,
                    q,
                    u,
                    d,
                    fee,
                )
                pa = model.sigmoid(float(u.alpha_adu[d, co] + u.beta[d] * rlv / cost))
                adu[a.row[j], d] += a.parcels[j] * model.adu_units(pa, p)
    return units, adu


def test_atoms_match_brute_force_per_parcel() -> None:
    """ARCH-11 gate: brute force over parcels vs the atom path, 1e-12."""
    parcels = _parcels(31, lots=240, k=3, rows=4, counties=2)
    u = _draws(32, 23, 2)
    want_units, want_adu = brute(parcels, u)
    atoms = hazard.group_atoms(parcels)
    assert atoms.size < parcels.size
    assert atoms.parcels.sum() == parcels.size
    for a in (parcels, atoms):
        got = hazard.evaluate(a, u, methods=NO_CAP)
        tight(got.units, want_units)
        tight(got.adu, want_adu)
        tight(got.uncapped, want_units.sum(axis=1))
    assert want_units.sum() > 0 and want_adu.sum() > 0


def test_overrides_match_brute_force_and_a_rebuilt_job() -> None:
    """D-3.2, D-4.5: a slider recomputes from components; the same numbers as a job
    whose atoms and draws already hold the change."""
    parcels = _parcels(41, lots=90, k=3, rows=2, counties=1)
    u = _draws(42, 9, 1)
    ov = Overrides(
        cost_scale=1.07, rent_scale=0.96, fee_per_unit=1_800.0, fee_multiplier=1.5
    )
    got = hazard.evaluate(parcels, u, ov, methods=NO_CAP)
    want_units, want_adu = brute(parcels, u, ov)
    tight(got.units, want_units)
    tight(got.adu, want_adu)
    assert not np.array_equal(
        got.units, hazard.evaluate(parcels, u, methods=NO_CAP).units
    )
    fee = Overrides(fee_per_unit=1_800.0, fee_multiplier=1.5)
    fin = parcels.fin.copy()
    fin[:, :, 2] += 2_700.0 * np.where(parcels.valid, parcels.units, 0.0)
    assert parcels.adu is not None
    afin = parcels.adu.fin.copy()
    afin[:, 2] += 2_700.0
    job = Atoms(
        **{**parcels.__dict__, "fin": fin, "adu": parcels.adu._replace(fin=afin)}
    )
    slider = hazard.evaluate(parcels, u, fee, methods=NO_CAP)
    rebuilt = hazard.evaluate(job, u, methods=NO_CAP)
    assert slider.units.tobytes() == rebuilt.units.tobytes()
    assert slider.adu.tobytes() == rebuilt.adu.tobytes()


def test_same_bytes_at_any_draw_tile_and_on_a_rerun(monkeypatch: Any) -> None:
    parcels = _parcels(51, lots=120, k=3, rows=3, counties=2)
    u = _draws(52, 21, 2)
    first = hazard.evaluate(parcels, u, methods=NO_CAP)
    again = hazard.evaluate(parcels, u, methods=NO_CAP)
    assert first.units.tobytes() == again.units.tobytes()
    for tile in (1, 5, 64):
        monkeypatch.setattr(hazard, "_TILE_DRAWS", tile)
        other = hazard.evaluate(parcels, u, methods=NO_CAP)
        assert other.units.tobytes() == first.units.tobytes(), tile
        assert other.adu.tobytes() == first.adu.tobytes(), tile


def test_blocks_of_atoms_add_up(monkeypatch: Any) -> None:
    """More atoms than one block: the block loop loses and repeats nothing."""
    parcels = _parcels(61, lots=300, k=2, rows=5, counties=2)
    u = _draws(62, 6, 2)
    whole = hazard.evaluate(parcels, u, methods=NO_CAP)
    monkeypatch.setattr(hazard, "ATOM_CHUNK", 37)
    blocks = hazard.evaluate(parcels, u, methods=NO_CAP)
    tight(blocks.units, whole.units)
    tight(blocks.adu, whole.adu)
    in_blocks = hazard.margins(parcels, u)
    monkeypatch.setattr(hazard, "ATOM_CHUNK", 4096)
    np.testing.assert_array_equal(in_blocks, hazard.margins(parcels, u))
    assert np.isnan(in_blocks).sum() == (~parcels.valid).sum() * u.n


# --- the model rules -----------------------------------------------------------


def test_ties_go_to_the_first_slot_and_its_class_alpha() -> None:
    atoms = unit_atoms([[0.5, 0.5]], [[1, 6]])
    alpha = np.array([-2.0, 0.0, 0.0, 2.0])
    got = hazard.evaluate(atoms, neutral(1, alpha, 1.0), methods=NO_CAP)
    p = model.sigmoid(-2.0 + 0.5)
    tight(got.units[0, :, 0], [model.five_year_probability(p), 0, 0, 0])


def test_five_year_transform_endpoints() -> None:
    atoms = unit_atoms([[0.1]], [[6]])
    zero = hazard.evaluate(atoms, neutral(1, np.full(C, -np.inf), 1.0), methods=NO_CAP)
    one = hazard.evaluate(atoms, neutral(1, np.full(C, np.inf), 1.0), methods=NO_CAP)
    assert zero.uncapped[0, 0] == 0.0
    assert one.uncapped[0, 0] == 6.0


def test_a_lot_with_no_valid_option_adds_nothing() -> None:
    atoms = unit_atoms([[0.3, 0.9]], [[2, 4]], valid=[[False, False]])
    got = hazard.evaluate(atoms, neutral(3, np.zeros(C), 0.0), methods=NO_CAP)
    assert not got.units.any()


def test_an_invalid_slot_never_wins() -> None:
    atoms = unit_atoms([[9.0, 0.1]], [[40, 1]], valid=[[False, True]])
    got = hazard.evaluate(atoms, neutral(1, np.zeros(C), 1.0), methods=NO_CAP)
    assert np.flatnonzero(got.units[0, :, 0]).tolist() == [0]


def test_adu_is_its_own_class_and_competes_with_redevelopment() -> None:
    """D-1.41: never in the BPS sum; P_r = 1 gives 0 ADUs; P_r = 0 gives
    1 - (1 - P_a)^5; at most one ADU per lot."""
    atoms = unit_atoms([[0.2]], [[2]], adu=True)
    p_a = model.sigmoid(-1.0 + 1.0 * 1.0)
    never = hazard.evaluate(
        atoms, neutral(1, np.full(C, -np.inf), 1.0, alpha_adu=-1.0), methods=NO_CAP
    )
    tight(never.adu[0, 0], model.five_year_probability(p_a))
    assert never.uncapped[0, 0] == 0.0 and not never.units.any()
    always = hazard.evaluate(
        atoms, neutral(1, np.full(C, np.inf), 1.0, alpha_adu=-1.0), methods=NO_CAP
    )
    assert always.adu[0, 0] == 0.0
    sure = hazard.evaluate(
        atoms, neutral(1, np.full(C, -np.inf), 1.0, alpha_adu=np.inf), methods=NO_CAP
    )
    assert sure.adu[0, 0] == 1.0
    no_adu = Atoms(**{**atoms.__dict__, "adu": None})
    assert not hazard.evaluate(
        no_adu, neutral(1, np.zeros(C), 1.0), methods=NO_CAP
    ).adu.any()


def test_bill_minus_today_on_the_same_draws() -> None:
    """Two rows (today, bill) of one call share every draw (D-1.1)."""
    g = np.array([[0.1, -9.0], [0.1, 0.6]])
    a = unit_atoms(g, [[1, 6], [1, 6]], valid=[[True, False], [True, True]])
    both = Atoms(**{**a.__dict__, "row": np.array([0, 1]), "n_rows": 2})
    u = neutral(
        5,
        np.linspace(-1, 1, C),
        np.linspace(0.5, 2.5, 5),
        shock=np.linspace(-0.3, 0.3, 5)[:, None],
    )
    got = hazard.evaluate(both, u, methods=NO_CAP)
    for d in range(5):
        bill = model.evaluate(
            [
                model.Option(0.1, 1, u.alpha[d, 0, 0]),
                model.Option(0.6, 6, u.alpha[d, 0, 3]),
            ],
            float(u.beta[d]),
            shock=float(u.shock[d, 0]),
        )
        today = model.evaluate(
            [model.Option(0.1, 1, u.alpha[d, 0, 0])],
            float(u.beta[d]),
            shock=float(u.shock[d, 0]),
        )
        close(
            "bill_minus_today_units",
            got.uncapped[1, d] - got.uncapped[0, d],
            bill["five_year_redevelopment_units"]
            - today["five_year_redevelopment_units"],
        )


# --- the demand ceiling and the method contract -------------------------------------


def _two_rows() -> tuple[Atoms, Draws]:
    a = unit_atoms([[0.4, 0.2], [0.1, 0.9]], [[2, 6], [1, 40]])
    a = Atoms(
        **{
            **a.__dict__,
            "row": np.array([0, 1]),
            "n_rows": 2,
            "parcels": np.array([300.0, 50.0]),
        }
    )
    return a, neutral(4, np.zeros(C), np.array([0.0, 1.0, 2.0, 3.0]))


def test_demand_ceiling_caps_the_sum() -> None:
    a, u = _two_rows()
    free = hazard.evaluate(a, u, methods=NO_CAP)
    cap = np.array([free.uncapped[0].min() * 0.5, np.inf])
    got = hazard.evaluate(a, u, ceiling=cap)
    for d in range(u.n):
        want = model.demand(
            0,
            1,
            0,
            1,
            0,
            {0: float(cap[0])},
            origin_year=1,
            proposed_units=float(free.uncapped[0, d]),
        )
        close(
            "demand_capped_units", got.units[0, :, d].sum(), want["demand_capped_units"]
        )
    assert got.units[1].tobytes() == free.units[1].tobytes()
    assert got.uncapped.tobytes() == free.uncapped.tobytes()
    share = got.units[0] / free.units[0].sum(axis=0)
    tight(share.sum(axis=0), cap[0] / free.uncapped[0])
    assert got.adu.tobytes() == free.adu.tobytes()


def test_no_ceiling_passes_the_sum() -> None:
    a, u = _two_rows()
    free = hazard.evaluate(a, u, methods=NO_CAP)
    same = hazard.evaluate(a, u, ceiling=np.array([0.0, 0.0]), methods=NO_CAP)
    assert same.units.tobytes() == free.units.tobytes()


def test_the_default_ceiling_method_needs_ceilings() -> None:
    a, u = _two_rows()
    with pytest.raises(ValueError, match="ceiling"):
        hazard.evaluate(a, u)
    with pytest.raises(ValueError, match="ceiling"):
        hazard.evaluate(a, u, ceiling=np.array([1.0, np.nan]))


def test_default_path_is_byte_identical_to_the_direct_call() -> None:
    """A2-M1 gate: the registry adds no arithmetic of its own."""
    parcels = _parcels(71, lots=150, k=3, rows=3, counties=2)
    u = _draws(72, 19, 2)
    cap = np.array([40.0, np.inf, 5.0])
    default = hazard.evaluate(parcels, u, ceiling=cap)
    named = hazard.evaluate(
        parcels, u, ceiling=cap, methods=methods.resolve(methods.default_methods())
    )
    direct = hazard.evaluate(
        parcels,
        u,
        ceiling=cap,
        methods=methods.Resolved(methods.max_g, methods.bebr_identity, {}),
    )
    for got in (named, direct):
        assert got.units.tobytes() == default.units.tobytes()
        assert got.uncapped.tobytes() == default.uncapped.tobytes()
        assert got.adu.tobytes() == default.adu.tobytes()


def test_an_unknown_method_is_refused_before_any_atom_is_read() -> None:
    with pytest.raises(ValueError, match="refused"):
        methods.resolve({**methods.default_methods(), "option_rule": "mnl@0.1.0"})


# --- refusals ------------------------------------------------------------------------


def test_bad_atoms_are_refused() -> None:
    a = unit_atoms([[0.1, 0.2], [0.3, 0.4]], [[1, 2], [1, 2]])
    with pytest.raises(ValueError, match="sorted"):
        Atoms(**{**a.__dict__, "row": np.array([1, 0]), "n_rows": 2})
    fin = a.fin.copy()
    fin[0, 0, 3] = 0.0
    with pytest.raises(ValueError, match="acquisition above 0"):
        Atoms(**{**a.__dict__, "fin": fin})
    fin = a.fin.copy()
    fin[1, 1, 0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        Atoms(**{**a.__dict__, "fin": fin})
    with pytest.raises(ValueError, match="class"):
        Atoms(**{**a.__dict__, "cls": np.full((2, 2), 7)})
    with pytest.raises(ValueError, match="one value per option slot"):
        Atoms(**{**a.__dict__, "units": np.ones((2, 3))})


def test_an_invalid_slot_may_hold_anything() -> None:
    a = unit_atoms([[0.1, 0.2]], [[1, 2]], valid=[[True, False]])
    fin = a.fin.copy()
    fin[0, 1] = np.nan
    b = Atoms(**{**a.__dict__, "fin": fin, "cls": np.array([[0, 99]])})
    u = neutral(2, np.zeros(C), 1.0)
    assert (
        hazard.evaluate(b, u, methods=NO_CAP).units.tobytes()
        == hazard.evaluate(a, u, methods=NO_CAP).units.tobytes()
    )


def test_bad_draws_and_overrides_are_refused() -> None:
    u = neutral(2, np.zeros(C), 1.0)
    with pytest.raises(ValueError, match="beta"):
        Draws(**{**u.__dict__, "beta": np.array([1.0, -0.1])})
    with pytest.raises(ValueError, match="NaN"):
        Draws(**{**u.__dict__, "alpha": np.full((2, 1, C), np.nan)})
    with pytest.raises(ValueError, match="one value per draw"):
        Draws(**{**u.__dict__, "rate": np.zeros(3)})
    a = unit_atoms([[0.1]], [[1]])
    with pytest.raises(ValueError, match="overrides"):
        hazard.evaluate(a, u, Overrides(cost_scale=0.0), methods=NO_CAP)
    far = Atoms(**{**a.__dict__, "county": np.array([3])})
    with pytest.raises(ValueError, match="counties"):
        hazard.evaluate(far, u, methods=NO_CAP)


def test_group_atoms_keeps_parcels_that_differ_in_one_key_apart() -> None:
    """ARCH-10 key test at the evaluator: lots differing only in the valuation path
    or in the fee (other cost) never share an atom."""
    a = unit_atoms([[0.1, 0.2]] * 4, [[1, 2]] * 4)
    sale = a.for_sale.copy()
    sale[1, 0] = True
    fin = a.fin.copy()
    fin[2, 1, 2] = 125.0
    b = hazard.group_atoms(Atoms(**{**a.__dict__, "for_sale": sale, "fin": fin}))
    assert b.size == 3
    assert b.parcels.tolist() == [2.0, 1.0, 1.0]
    assert hazard.group_atoms(a).size == 1


def test_draws_from_a_frame_read_its_rent_cost_and_finance() -> None:
    from b2p.draws import DrawFrame
    from b2p.histograms import FinanceTerms

    n = 3
    frame = DrawFrame(
        cost_mult=np.array([[1.0, 1.1, 1.2]] * n),
        rent_mult=np.ones(n),
        cap_rate=np.array([0.05, 0.06, 0.07]),
        interest_rate=np.array([0.07, 0.08, 0.09]),
        take_up=np.zeros((n, 3)),
        veto=np.zeros(n),
        keys=[],
        premium_mult=np.array([1.0, 1.1, 0.9]),
        cap_base=0.06,
        margin_k=np.array([1.1, 1.12, 1.15]),
        loan_to_cost=np.array([0.6, 0.65, 0.7]),
    )
    terms = FinanceTerms(1.12, 0.08, 0.65, 0.0055, {}, {}, w0=1.3)
    u = Draws.from_frame(frame, terms, np.zeros((2, C)), 1.5)
    assert u.n == n and u.alpha.shape == (n, 2, C)
    assert u.cap0 == 0.06 and u.premium.tolist() == [1.0, 1.1, 0.9]
    assert u.k.tolist() == [1.1, 1.12, 1.15] and u.wind.tolist() == [1.3] * n
    assert np.isneginf(u.alpha_adu).all() and not u.shock.any()
    assert u.beta.tolist() == [1.5] * n


# --- WP1 fix round (checker FAIL at 2d39567) ----------------------------------------


def test_unsigned_unsorted_rows_are_refused_and_no_parcel_is_lost() -> None:
    """np.diff wraps on unsigned rows; [0, 1, 0] must never pass and drop a lot."""
    a = unit_atoms([[0.1]] * 3, [[1]] * 3)
    for dtype in (np.uint32, np.uint64, np.uint8, np.int64):
        with pytest.raises(ValueError, match="sorted"):
            Atoms(**{**a.__dict__, "row": np.array([0, 1, 0], dtype), "n_rows": 2})
    with pytest.raises(ValueError, match="whole numbers"):
        Atoms(**{**a.__dict__, "row": np.array([0.0, 0.5, 1.0]), "n_rows": 2})
    u = neutral(1, np.full(C, np.inf), 1.0)
    ok = Atoms(**{**a.__dict__, "row": np.array([0, 0, 1], np.uint32), "n_rows": 2})
    got = hazard.evaluate(ok, u, methods=NO_CAP)
    assert got.uncapped[:, 0].tolist() == [2.0, 1.0]


def test_non_finite_or_negative_parcel_counts_are_refused() -> None:
    a = unit_atoms([[0.1]] * 2, [[1]] * 2)
    for bad in (np.nan, np.inf, -1.0):
        with pytest.raises(ValueError, match="parcels"):
            Atoms(**{**a.__dict__, "parcels": np.array([1.0, bad])})


def test_a_valid_adu_with_bad_numbers_is_refused() -> None:
    a = unit_atoms([[0.1]], [[1]], adu=True)
    d = a.adu
    assert d is not None
    with pytest.raises(ValueError, match="ADU"):
        Atoms(**{**a.__dict__, "adu": d._replace(carry=np.array([np.nan]))})
    with pytest.raises(ValueError, match="ADU"):
        Atoms(**{**a.__dict__, "adu": d._replace(cap=np.array([np.inf]))})
    free = d.fin.copy()
    free[0, 1:3] = 0.0  # no hard and no other cost: total ADU cost 0
    with pytest.raises(ValueError, match="ADU"):
        Atoms(**{**a.__dict__, "adu": d._replace(fin=free)})
    neg = d.fin.copy()
    neg[0, 1] = -5.0
    with pytest.raises(ValueError, match="ADU"):
        Atoms(**{**a.__dict__, "adu": d._replace(fin=neg)})
    # an invalid ADU may hold anything
    junk = d._replace(
        fin=np.full_like(d.fin, np.nan),
        carry=np.array([np.nan]),
        valid=np.array([False]),
    )
    b = Atoms(**{**a.__dict__, "adu": junk})
    got = hazard.evaluate(
        b, neutral(2, np.zeros(C), 1.0, alpha_adu=0.0), methods=NO_CAP
    )
    assert np.isfinite(got.units).all() and not got.adu.any()


def test_an_override_that_makes_the_adu_cost_zero_is_refused_not_nan() -> None:
    a = unit_atoms([[0.1]], [[1]], adu=True)  # ADU other cost 1, no hard cost
    u = neutral(2, np.zeros(C), 1.0, alpha_adu=0.0)
    with pytest.raises(ValueError, match="refused: .*ADU cost"):
        hazard.evaluate(a, u, Overrides(fee_per_unit=-1.0), methods=NO_CAP)
    with pytest.raises(ValueError, match="refused: .*ADU cost"):
        hazard.evaluate(a, u, Overrides(fee_per_unit=-3.0), methods=NO_CAP)


def test_nan_units_in_an_invalid_only_lot_contribute_zero() -> None:
    a = unit_atoms(
        [[0.3, 0.9], [0.1, 0.2]], [[2, 4], [1, 2]], valid=[[False, False], [True, True]]
    )
    units = a.units.copy()
    units[0] = np.nan
    b = Atoms(**{**a.__dict__, "units": units})
    u = neutral(3, np.zeros(C), 1.0)
    got = hazard.evaluate(b, u, methods=NO_CAP)
    want = hazard.evaluate(a, u, methods=NO_CAP)
    assert np.isfinite(got.units).all()
    assert got.units.tobytes() == want.units.tobytes()
    mnl = methods.Resolved(methods.mnl, methods.none, {})
    assert np.isfinite(hazard.evaluate(b, u, methods=mnl).units).all()


def test_bad_millage_and_cap_rate_are_refused() -> None:
    a = unit_atoms([[0.1]], [[1]])
    with pytest.raises(ValueError, match="millage"):
        Atoms(**{**a.__dict__, "millage": np.array([-1.0])})
    u = neutral(2, np.zeros(C), 1.0)
    with pytest.raises(ValueError, match="cap rate"):
        Draws(**{**u.__dict__, "cap_rate": np.array([0.05, 0.0])})
    with pytest.raises(ValueError, match="cap rate"):
        Draws(**{**u.__dict__, "cap0": 0.0})


def _empty(k: int, adu: bool) -> Atoms:
    z = np.zeros(0)
    return Atoms(
        row=np.zeros(0, np.int64),
        n_rows=3,
        county=np.zeros(0, np.int64),
        parcels=z,
        millage=z,
        fin=np.zeros((0, k, hazard.NFIN)),
        carry=np.zeros((0, k)),
        cap=np.zeros((0, k)),
        units=np.zeros((0, k)),
        cls=np.zeros((0, k), np.int64),
        group=np.zeros((0, k), np.int64),
        for_sale=np.zeros((0, k), bool),
        valid=np.zeros((0, k), bool),
        tau=0.0,
        adu=Adu(np.zeros((0, hazard.NFIN)), z, z, np.zeros(0, bool)) if adu else None,
    )


@pytest.mark.parametrize("k", [0, 2])
@pytest.mark.parametrize("adu", [False, True])
def test_zero_atoms_give_empty_results(k: int, adu: bool) -> None:
    a = _empty(k, adu)
    u = neutral(4, np.zeros(C), 1.0)
    got = hazard.evaluate(a, u, ceiling=np.full(3, 10.0))
    assert got.units.shape == (3, C, 4) and not got.units.any()
    assert got.uncapped.shape == (3, 4) and got.adu.shape == (3, 4)
    assert not got.adu.any()
    g = hazard.group_atoms(a)
    assert g.size == 0 and g.fin.shape == (0, k, hazard.NFIN)
    assert hazard.margins(a, u).shape == (4, 0, k)


def test_an_adu_only_lot_with_no_redevelopment_slot() -> None:
    """Zero option slots: no redevelopment, P_r = 0, the ADU hazard alone."""
    afin = np.zeros((2, hazard.NFIN))
    afin[:, 0], afin[:, 2] = 2.0, 1.0  # g_ADU = (2 - 1) / 1 = 1
    a = Atoms(
        row=np.array([0, 1]),
        n_rows=2,
        county=np.zeros(2, np.int64),
        parcels=np.array([1.0, 3.0]),
        millage=np.zeros(2),
        fin=np.zeros((2, 0, hazard.NFIN)),
        carry=np.zeros((2, 0)),
        cap=np.zeros((2, 0)),
        units=np.zeros((2, 0)),
        cls=np.zeros((2, 0), np.int64),
        group=np.zeros((2, 0), np.int64),
        for_sale=np.zeros((2, 0), bool),
        valid=np.zeros((2, 0), bool),
        tau=0.0,
        adu=Adu(afin, np.zeros(2), np.ones(2), np.array([True, True])),
    )
    u = neutral(3, np.zeros(C), 1.0, alpha_adu=-1.0)
    want = model.adu_units(model.sigmoid(-1.0 + 1.0), 0.0)
    for run in (NO_CAP, methods.Resolved(methods.mnl, methods.none, {})):
        got = hazard.evaluate(a, u, methods=run)
        assert not got.units.any()
        tight(got.adu, np.array([[want] * 3, [3 * want] * 3]))
    assert hazard.group_atoms(a).size == 2
    assert hazard.margins(a, u).shape == (3, 2, 0)
