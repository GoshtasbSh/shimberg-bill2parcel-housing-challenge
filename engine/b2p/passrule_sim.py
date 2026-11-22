"""This module runs the D-4.8 (5) power and false-pass simulation of the pass rule.

Synthetic origins go through the count predictive: each cell is a negative-binomial
building count, its observed count is drawn so that the origin's true pooled coverage is
the asked value, and coverage is scored with the randomized PIT. Origins are AR(1)
correlated (rho) around the true coverage with a between-origin SD. Only fit years
(before 2020) may feed the cells; the sealed years are refused.
Session V26 (WP1) made it.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from b2p import passrule

Array = np.ndarray

# The first sealed backtest origin (D-1.38: origins 2020-2025).
FIRST_SEALED = 2020
ORIGINS = 6
# Exact constants of a cell need its cdf to reach 1 within this tail mass.
TAIL = 1e-12
CHUNK = 2000


class SealedYear(ValueError):
    """A sealed backtest year was asked for before the pass rule is registered."""


@dataclass(frozen=True)
class Cell:
    """One county x class cell: mean yearly buildings and NegBin dispersion k."""

    mean_bldgs: float
    k: float


def require_fit_years(years: list[int]) -> None:
    """Raise SealedYear when any year is a sealed origin year (2020 or later)."""
    bad = sorted(y for y in years if y >= FIRST_SEALED)
    if bad:
        raise SealedYear(
            f"sealed backtest years {bad} must not be read before the sealed read"
        )


def _upto(c: Cell) -> int:
    from scipy import stats  # type: ignore[import-untyped]

    if c.mean_bldgs <= 0:
        return 0
    p = c.k / (c.k + c.mean_bldgs)
    return int(stats.nbinom.ppf(1 - TAIL, c.k, p)) + 1


def inside_outside(c: Cell) -> tuple[float, float]:
    """Return (a, b): P(covered | V inside [0.1, 0.9]) and P(covered | V outside).

    The observed count is y = Q(V) for the cell's predictive cdf F; its randomized PIT
    is uniform on I_y = [F(y-1), F(y)]. With A = [0.1, 0.9]: P(cov, V in A) = sum
    |I_y n A|^2 / |I_y| and P(cov, V not in A) = sum |I_y n A| |I_y \\ A| / |I_y|.
    A calibrated predictive (V uniform) gives 0.8 a + 0.2 b = 0.8 exactly.
    """
    f = passrule.nb_mixture_cdf(np.array([c.mean_bldgs]), c.k, _upto(c))
    f[-1] = 1.0
    lo = np.concatenate([[0.0], f[:-1]])
    width = f - lo
    keep = width > 0
    lo, hi, width = lo[keep], f[keep], width[keep]
    ins = np.clip(np.minimum(hi, passrule.HIGH) - np.maximum(lo, passrule.LOW), 0, None)
    out = width - ins
    inside = passrule.HIGH - passrule.LOW
    a = float((ins**2 / width).sum()) / inside
    b = float((ins * out / width).sum()) / (1 - inside)
    return a, b


def ar1(rng: np.random.Generator, n: int, origins: int, rho: float) -> Array:
    """Return n x origins standard normal series with lag-1 correlation rho."""
    e = rng.standard_normal((n, origins))
    z = np.empty_like(e)
    z[:, 0] = e[:, 0]
    s = np.sqrt(1 - rho**2)
    for j in range(1, origins):
        z[:, j] = rho * z[:, j - 1] + s * e[:, j]
    return z


def _constants(cells: list[Cell]) -> tuple[Array, Array]:
    ab = np.array([inside_outside(c) for c in cells])
    return ab[:, 0], ab[:, 1]


def _rate(
    a: Array, b: Array, target: float, sd: float, rho: float,
    margin: tuple[float, float], n: int, rng: np.random.Generator, level: float,
) -> tuple[float, float]:  # fmt: skip
    from scipy import stats

    abar, bbar = float(a.mean()), float(b.mean())

    t = float(stats.t.ppf((1 + level) / 2, df=ORIGINS - 1))
    passed = 0
    expected = 0.0
    for start in range(0, n, CHUNK):
        m = min(CHUNK, n - start)
        z = ar1(rng, m, ORIGINS, rho)
        c = np.clip((target + sd * z - bbar) / (abar - bbar), 0.0, 1.0)
        p = c[:, :, None] * a[None, None, :] + (1 - c[:, :, None]) * b[None, None, :]
        expected += float(p.mean(axis=2).sum())
        cov = (rng.random(p.shape) < p).mean(axis=2)
        mean = cov.mean(axis=1)
        half = t * cov.std(axis=1, ddof=1) / np.sqrt(ORIGINS)
        passed += int(((mean - half > margin[0]) & (mean + half < margin[1])).sum())
    return passed / n, expected / (n * ORIGINS)


def pass_rate(
    cells: list[Cell], target: float, sd: float, rho: float,
    margin: tuple[float, float], n: int, seed: int, level: float = 0.90,
) -> float:  # fmt: skip
    """Return the share of n simulated 6-origin runs whose pooled CI is in margin."""
    a, b = _constants(cells)
    rng = np.random.default_rng(seed)
    return _rate(a, b, target, sd, rho, margin, n, rng, level)[0]


def table(
    cells: list[Cell], coverages: list[float], sds: list[float], rhos: list[float],
    margin: tuple[float, float], n: int, seed: int, level: float = 0.90,
) -> list[dict[str, Any]]:  # fmt: skip
    """Return one row per (rho, sd, true coverage) with pass rate and Monte Carlo SE.

    Rows of one (rho, sd) share their random stream (common random numbers), seeded
    by SeedSequence([seed, i_rho, i_sd]), so the table reproduces byte for byte.
    coverage_expected is the pooled coverage the cells can reach (lumpy cells clip).
    """
    a, b = _constants(cells)
    rows: list[dict[str, Any]] = []
    for i, rho in enumerate(rhos):
        for j, sd in enumerate(sds):
            for cov in coverages:
                rng = np.random.default_rng(np.random.SeedSequence([seed, i, j]))
                r, e = _rate(a, b, cov, sd, rho, margin, n, rng, level)
                rows.append({
                    "rho": rho, "sd": sd, "coverage": cov,
                    "coverage_expected": round(e, 4), "pass_rate": r,
                    "mc_se": float(np.sqrt(r * (1 - r) / n)),
                })  # fmt: skip
    return rows


def register_verdict(
    rows: list[dict[str, Any]], rho: float, sd: float, limit: float = 0.10
) -> dict[str, Any]:
    """Return whether the margins may be registered at (rho, sd): false-pass <= limit.

    False-pass is the pass rate at true coverage 0.72 and 0.88 (D-4.8 (5)).
    """
    fp = {
        r["coverage"]: r["pass_rate"]
        for r in rows
        if r["rho"] == rho and r["sd"] == sd and r["coverage"] in (0.72, 0.88)
    }
    if set(fp) != {0.72, 0.88}:
        raise ValueError(f"rows lack coverage 0.72 and 0.88 at rho {rho}, sd {sd}")
    return {
        "rho": rho, "sd": sd, "limit": limit, "false_pass": fp,
        "register": all(v <= limit for v in fp.values()),
    }  # fmt: skip


# Dispersion used when a class shows no overdispersion over the fit years (Poisson).
POISSON_K = 1e6


def fit_cells(path: Any, fips: list[str], years: Any) -> dict[tuple[str, str], Cell]:
    """Return one Cell per county x structure class from BPS buildings of fit years.

    mean_bldgs is the county's mean yearly buildings (a missing county-year row counts
    0); k is one method-of-moments dispersion per class pooled over counties, sum m^2 /
    sum (s^2 - m), POISSON_K when that is not positive. Labelled estimate: V20's fitted
    nb_k replaces it once merged. Raise SealedYear for any year from 2020 on.
    """
    import duckdb

    from b2p.backtest import STRUCTURES

    yrs = sorted(int(y) for y in years)
    require_fit_years(yrs)
    con = duckdb.connect()
    got = con.execute(
        "SELECT county_fips, structure, year, sum(bldgs) FROM read_parquet(?) "
        "WHERE year BETWEEN ? AND ? AND county_fips IN (SELECT unnest(?)) "
        "GROUP BY ALL",
        [str(path), yrs[0], yrs[-1], fips],
    ).fetchall()
    b = np.zeros((len(fips), len(STRUCTURES), len(yrs)))
    fi = {f: i for i, f in enumerate(fips)}
    si = {s: i for i, s in enumerate(STRUCTURES)}
    yi = {y: i for i, y in enumerate(yrs)}
    for f, s, y, n in got:
        if s in si and int(y) in yi:
            b[fi[f], si[s], yi[int(y)]] = float(n)
    m = b.mean(axis=2)
    v = b.var(axis=2, ddof=1)
    out: dict[tuple[str, str], Cell] = {}
    for j, s in enumerate(STRUCTURES):
        den = float((v[:, j] - m[:, j]).sum())
        k = float((m[:, j] ** 2).sum()) / den if den > 0 else POISSON_K
        for f, i in fi.items():
            out[(f, s)] = Cell(mean_bldgs=float(m[i, j]), k=k)
    return out


def size_from_r(r: float) -> float:
    """Return the NegBin size k = 1 / r from V20's overdispersion r (variance m + r
    m^2, b2p.fit_inputs.nb_dispersion); r <= 0 is Poisson (POISSON_K)."""
    return POISSON_K if r <= 0 else 1.0 / r


def rho_ci(rho: float, years: int, level: float = 0.80) -> tuple[float, float]:
    """Return the two-sided level interval of a lag-1 correlation from `years` values,
    rho +/- z / sqrt(years) (Bartlett's large-sample SE), capped to [-0.99, 0.99]."""
    from scipy import stats

    h = float(stats.norm.ppf((1 + level) / 2)) / float(np.sqrt(years))
    return max(-0.99, rho - h), min(0.99, rho + h)
