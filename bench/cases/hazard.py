"""This script times b2p.hazard.evaluate (ARCH-11) on synthetic atoms for the
hazard_evaluate bench case: the default option rule with the demand ceiling, and the
unregistered MNL candidate for the A2-M10 comparison.

Session V17 made it. It reads no data: 8,192 atoms (two blocks) with 6 option slots
and an ADU at 1,024 draws from a fixed seed, every number an estimate. It prints
"stage <name> <seconds>" and "metric <name> <value>" lines; bench/cases/__init__.py
runs it in a subprocess per warm run. Session V18 (ARCH-12, AR2) adds the interval
settle: "evaluate" now settles, "evaluate dense" is the same call without it,
"settle" the settle alone, and the "far" pair repeats both with the planted alpha
moved to +60 / -60 per county so that atoms settle (the AR2 gate: settle wall below
the dense wall saved).
"""

import time

import numpy as np
from b2p import hazard, methods
from b2p.histograms import NFIN

ATOMS, SLOTS, DRAWS, ROWS, COUNTIES = 8192, 6, 1024, 4, 2


def atoms() -> hazard.Atoms:
    """Return the synthetic atoms (fixed seed)."""
    rng = np.random.default_rng(17)
    fin = np.zeros((ATOMS, SLOTS, NFIN))
    fin[:, :, 0] = rng.uniform(2e5, 3e6, (ATOMS, SLOTS))
    fin[:, :, 1] = rng.uniform(1e5, 1.5e6, (ATOMS, SLOTS))
    fin[:, :, 2] = rng.uniform(1e3, 2e5, (ATOMS, SLOTS))
    fin[:, :, 3] = rng.uniform(5e4, 9e5, (ATOMS, SLOTS))
    fin[:, :, 4:] = rng.uniform(0, 4e4, (ATOMS, SLOTS, 2))
    units = rng.choice([1.0, 2.0, 4.0, 6.0, 48.0], (ATOMS, SLOTS))
    cls = np.select([units == 1, units == 2, units <= 4], [0, 1, 2], 3)
    afin = np.zeros((ATOMS, NFIN))
    afin[:, 0] = rng.uniform(8e4, 3e5, ATOMS)
    afin[:, 1] = rng.uniform(5e4, 2e5, ATOMS)
    afin[:, 2] = rng.uniform(0, 2e4, ATOMS)
    return hazard.Atoms(
        row=np.sort(rng.integers(0, ROWS, ATOMS)),
        n_rows=ROWS,
        county=rng.integers(0, COUNTIES, ATOMS),
        parcels=rng.integers(1, 40, ATOMS).astype(np.float64),
        millage=rng.choice([0.0, 17.5, 21.25], ATOMS),
        fin=fin,
        carry=rng.uniform(0.5, 0.9, (ATOMS, SLOTS)),
        cap=rng.choice([0.8, 0.85], (ATOMS, SLOTS)),
        units=units,
        cls=cls,
        group=np.where(cls == 3, 2, 1),
        for_sale=rng.random((ATOMS, SLOTS)) < 0.3,
        valid=rng.random((ATOMS, SLOTS)) < 0.75,
        tau=0.0055,
        adu=hazard.Adu(
            afin,
            rng.uniform(0.5, 0.7, ATOMS),
            np.full(ATOMS, 0.85),
            rng.random(ATOMS) < 0.6,
        ),
    )


def draws() -> hazard.Draws:
    """Return the synthetic draws (fixed seed; planted alpha and beta)."""
    rng = np.random.default_rng(18)
    n = DRAWS
    return hazard.Draws(
        cost=rng.uniform(0.8, 1.4, (n, 3)),
        premium=rng.uniform(0.8, 1.3, n),
        cap_rate=rng.uniform(0.04, 0.07, n),
        cap0=0.055,
        k=rng.uniform(1.05, 1.2, n),
        rate=rng.uniform(0.05, 0.11, n),
        ltc=rng.uniform(0.5, 0.8, n),
        wind=rng.uniform(0.5, 1.5, n),
        alpha=rng.normal(-3.0, 1.0, (n, COUNTIES, len(hazard.CLASSES))),
        shock=rng.normal(0.0, 0.4, (n, COUNTIES)),
        beta=np.abs(rng.normal(1.5, 1.0, n)),
        alpha_adu=rng.normal(-4.0, 1.0, (n, COUNTIES)),
    )


def main() -> None:
    """Time each stage once and print the stage and metric lines."""
    a, u = atoms(), draws()
    ceiling = np.full(ROWS, 5.0e4)
    t = time.perf_counter()
    got = hazard.evaluate(a, u, ceiling=ceiling)
    wall = time.perf_counter() - t
    print(f"stage evaluate {wall:.6f}")
    t = time.perf_counter()
    dense = hazard.evaluate(a, u, ceiling=ceiling, settle=False)
    dense_wall = time.perf_counter() - t
    print(f"stage evaluate dense {dense_wall:.6f}")
    t = time.perf_counter()
    st = hazard.settle(a, u)
    settle_wall = time.perf_counter() - t
    print(f"stage settle {settle_wall:.6f}")
    shift = np.where(np.arange(COUNTIES) == 0, 60.0, -60.0)[None, :, None]
    far = hazard.Draws(**{**u.__dict__, "alpha": u.alpha + shift})
    t = time.perf_counter()
    hazard.evaluate(a, far, ceiling=ceiling)
    far_wall = time.perf_counter() - t
    print(f"stage evaluate far {far_wall:.6f}")
    t = time.perf_counter()
    hazard.evaluate(a, far, ceiling=ceiling, settle=False)
    far_dense = time.perf_counter() - t
    print(f"stage evaluate far dense {far_dense:.6f}")
    t = time.perf_counter()
    sf = hazard.settle(a, far)
    far_settle = time.perf_counter() - t
    print(f"stage settle far {far_settle:.6f}")
    run = methods.Resolved(methods.mnl, methods.bebr_identity, {})
    t = time.perf_counter()
    other = hazard.evaluate(a, u, ceiling=ceiling, methods=run)
    print(f"stage evaluate mnl {time.perf_counter() - t:.6f}")
    reads = float(np.asarray(a.valid).sum()) * DRAWS
    print(f"metric atoms {ATOMS}")
    print(f"metric draws {DRAWS}")
    print(f"metric ns_per_option_draw {wall / reads * 1e9:.3f}")
    print(f"metric settled_share {float((st.p1 | st.p0 | st.skip).mean()):.6f}")
    print(f"metric settled_share_far {float((sf.p1 | sf.p0 | sf.skip).mean()):.6f}")
    print(f"metric dense_saved_s {dense_wall - (wall - settle_wall):.6f}")
    print(f"metric dense_saved_far_s {far_dense - (far_wall - far_settle):.6f}")
    print(f"metric units_max_diff {float(np.abs(got.units - dense.units).max()):.3e}")
    print(f"metric units_mean {float(got.uncapped.sum(axis=0).mean()):.6f}")
    print(f"metric units_mean_mnl {float(other.uncapped.sum(axis=0).mean()):.6f}")


if __name__ == "__main__":
    main()
