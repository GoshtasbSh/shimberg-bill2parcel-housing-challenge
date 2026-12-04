"""This module holds the statistics of the D-4.8 backtest pass rule (TL1).

It is the equivalence form. It gives the t interval over the six origins, the
equivalence test (an interval must lie inside a margin; "contains 0.80" is
withdrawn), the randomized PIT and 80% coverage for counts (Czado, Gneiting and Held
2009), the count CRPS from a cdf table, the persistence ensemble score (observed
counts, no negative-binomial noise) and the pooled gate.
Session V26 (WP1) made it.
"""

from typing import Any

import numpy as np
from scipy import stats  # type: ignore[import-untyped]

Array = np.ndarray

# Central 80% interval of the PIT: a cell is covered when its PIT lies in [0.1, 0.9].
LOW, HIGH = 0.1, 0.9


def pooled_ci(x: Array, level: float) -> tuple[float, float, float]:
    """Return (mean, low, high) of the two-sided t interval at level over x.

    With six origins the quantile is t_5 = 2.015 at level 0.90 (D-4.8 (1)). Raise
    ValueError for fewer than two values.
    """
    x = np.asarray(x, dtype=float)
    if x.size < 2:
        raise ValueError(f"a t interval needs at least 2 values, got {x.size}")
    t = float(stats.t.ppf((1 + level) / 2, df=x.size - 1))
    mean = float(x.mean())
    half = t * float(x.std(ddof=1)) / float(np.sqrt(x.size))
    return mean, mean - half, mean + half


def inside(ci: tuple[float, float], margin: tuple[float, float]) -> bool:
    """Return True when the interval lies strictly inside the margin (equivalence)."""
    return bool(ci[0] > margin[0] and ci[1] < margin[1])


def pooled_gate(
    coverage: Array, skill_values: Array, margin: tuple[float, float], level: float
) -> dict[str, Any]:
    """Return the pooled gate of D-4.8 (1) over per-origin coverage and CRPS skill.

    It passes when the t interval of coverage lies inside the margin and the lower end
    of the t interval of skill (vs the persistence ensemble) is above 0.
    """
    c_mean, c_lo, c_hi = pooled_ci(coverage, level)
    s_mean, s_lo, s_hi = pooled_ci(skill_values, level)
    cov_ok = inside((c_lo, c_hi), margin)
    return {
        "coverage_mean": c_mean,
        "coverage_ci": [c_lo, c_hi],
        "coverage_inside": cov_ok,
        "skill_mean": s_mean,
        "skill_lower": s_lo,
        "passed": bool(cov_ok and s_lo > 0),
    }


def nb_mixture_cdf(means: Array, k: float, upto: int) -> Array:
    """Return the cdf at 0..upto of the equal-weight mixture of NegBin(mean_d, k).

    The negative binomial has variance mean + mean^2 / k (k the dispersion). A draw
    with mean 0 is a point mass at 0.
    """
    m = np.asarray(means, dtype=float).reshape(-1, 1)
    if k <= 0 or not np.isfinite(k):
        raise ValueError(f"dispersion k must be finite and > 0, got {k}")
    z = np.arange(upto + 1)
    p = k / (k + m)
    return np.asarray(stats.nbinom.cdf(z[None, :], k, p).mean(axis=0))


def empirical_cdf(members: Array, upto: int) -> Array:
    """Return the cdf at 0..upto of an equal-weight ensemble of observed counts."""
    m = np.asarray(members, dtype=int)
    if m.size == 0 or m.min() < 0:
        raise ValueError("the ensemble needs at least one count >= 0")
    if m.max() > upto:
        raise ValueError(f"member {m.max()} is above upto {upto}")
    return np.cumsum(np.bincount(m, minlength=upto + 1)[: upto + 1]) / m.size


def _bounds(f: Array, y: Array) -> tuple[Array, Array]:
    y = np.asarray(y, dtype=int)
    if (y < 0).any():
        raise ValueError("observed counts must be >= 0")
    hi = np.where(y < f.size, f[np.minimum(y, f.size - 1)], 1.0)
    lo = np.where(
        y >= 1, np.where(y - 1 < f.size, f[np.clip(y - 1, 0, f.size - 1)], 1.0), 0.0
    )
    return lo, hi


def randomized_pit(f: Array, y: Array, rng: np.random.Generator) -> Array:
    """Return the randomized PIT F(y-1) + v (F(y) - F(y-1)), v ~ U(0, 1) from rng."""
    lo, hi = _bounds(f, y)
    v = rng.random(lo.shape)
    out: Array = lo + v * (hi - lo)
    return out


def covered80(u: Array) -> Array:
    """Return True where the PIT lies in the central 80% interval [0.1, 0.9]."""
    return (u >= LOW) & (u <= HIGH)


def crps_from_cdf(f: Array, y: int) -> float:
    """Return the CRPS of an integer predictive with cdf f at 0..upto for count y.

    CRPS = sum over z of (F(z) - 1{y <= z})^2; the cdf must reach 1 by upto (the tail
    beyond adds nothing then). Raise ValueError when y is above upto.
    """
    if y < 0 or y >= f.size:
        raise ValueError(f"count {y} is outside 0..{f.size - 1}")
    z = np.arange(f.size)
    return float(((f - (z >= y)) ** 2).sum())


def crps_units(f: Array, y: int, upb: float) -> float:
    """Return the CRPS in units of a building-count predictive (units = bldgs x upb)."""
    return upb * crps_from_cdf(f, y)


def skill(model: Array, persistence: Array) -> float:
    """Return CRPS skill 1 - sum(model CRPS) / sum(persistence CRPS) over the cells."""
    den = float(np.sum(persistence))
    if den <= 0:
        raise ValueError(f"persistence CRPS must sum to > 0, got {den}")
    return 1.0 - float(np.sum(model)) / den


# Fixed choices of the registered rule (D-4.8, D-1.8, TL1; STATUS "V26 prep answers").
ORIGINS = [2020, 2021, 2022, 2023, 2024, 2025]
LEVEL = 0.90
POOLED_MARGIN = [0.75, 0.85]
COUNTY_MARGIN = [0.65, 0.95]
FALSE_PASS_LIMIT = 0.10
PIT_SEED = 20261116
STAMP_NON_DEFAULT = "method variant: not backtested"
# For-sale cost sweep (STATUS "For-sale cost stack"; assumptions 1.13.1): diagnostic
# only, the verdict is computed at the registered point.
FOR_SALE_POINTS = [(0.0514, 0.1569, True), (0.0514, 0.0, False),
                   (0.0514, 0.1708, False), (0.25, 0.15, False)]  # fmt: skip


def section(methods_default: dict[str, str]) -> dict[str, Any]:
    """Return the pass_rule section to register in validation/protocol.yaml.

    Every number is a design choice of D-4.8 (labelled estimate there); the section is
    deterministic, so the registered sha reproduces.
    """
    t = float(stats.t.ppf((1 + LEVEL) / 2, df=len(ORIGINS) - 1))
    return {
        "version": "1.0.0",
        "form": "equivalence",
        "source": "06-DESIGN D-4.8 (TL1), D-1.8, D-1.38; design choices, estimate",
        "origins": list(ORIGINS),
        "level": LEVEL,
        "t_quantile": round(t, 6),
        "pooled": {"coverage_margin": list(POOLED_MARGIN), "skill_lower_above": 0.0},
        "county": {
            "coverage_margin": list(COUNTY_MARGIN),
            "coverage_interval": 0.80,
            "p_skill_above_zero_min": 0.8,
            "own_data_weight_min": 0.5,
            "shrink": "beta-binomial coverage, normal-normal skill, toward pooled",
        },
        "class_flags": "diagnostic; not passed if shrunk interval wholly below 0.65",
        "predictive": "NegBin buildings x units per building, k per class, fit <= t-1",
        "persistence": {"years_before_origin": 5, "negbin_noise": False},
        "pit": {
            "method": "randomized (Czado, Gneiting and Held 2009)",
            "seed": PIT_SEED,
            "verdict_seeds": [PIT_SEED + 1 + i for i in range(100)],
            "seed_share_cut": 0.95,
        },
        "false_pass": {
            "limit": FALSE_PASS_LIMIT,
            "at": [0.72, 0.88],
            "under": "rho_hat",
        },
        "rollback_cutoff": "pin_roll_year",
        "rollback_cutoff_note": (
            "D-1.38 note: a parcel is rolled back to land when ACT_YR_BLT >= the PIN "
            "roll year (t-1 for origin t, y-1 for fit year y); STATUS V15 rollback "
            "cutoff and V20 WP3b cutoff correction"
        ),
        "methods_default": dict(methods_default),
        "stamp_non_default_method": STAMP_NON_DEFAULT,
        "sensitivity_for_sale": {
            "diagnostic_only": True,
            "verdict_at": "registered",
            "points": [
                {"soft": s, "margin": m, "registered": r} for s, m, r in FOR_SALE_POINTS
            ],
        },
    }


def validate(s: dict[str, Any]) -> None:
    """Raise ValueError when a pass_rule section departs from the registered form."""
    if s.get("form") != "equivalence":
        raise ValueError("pass_rule form must be equivalence (contains 0.80 withdrawn)")
    lo, hi = s["pooled"]["coverage_margin"]
    if not lo < 0.80 < hi:
        raise ValueError(f"pooled margin [{lo}, {hi}] must hold 0.80 strictly inside")
    clo, chi = s["county"]["coverage_margin"]
    if not (clo <= lo and chi >= hi):
        raise ValueError("county margin must contain the pooled margin")
    if s["false_pass"]["limit"] > FALSE_PASS_LIMIT:
        raise ValueError(f"false-pass limit must be <= {FALSE_PASS_LIMIT:.2f}")
    seeds = s["pit"]["verdict_seeds"]
    if len(set(seeds)) != 100 or s["pit"]["seed"] in seeds:
        raise ValueError(
            "verdict_seeds must be 100 distinct seeds other than the PIT seed"
        )


_FLOOR = "\nbeta_floor:\n"


def register(
    s: dict[str, Any],
    evidence: dict[str, Any],
    *,
    path: Any = None,
    sha_path: Any = None,
) -> str:
    """Write pass_rule (with its simulation evidence) into validation/protocol.yaml
    once, just before beta_floor (which register_e0 needs last), and re-register the
    sha; return the new sha. Refuse an edited file, a second registration, a rule
    that fails validate and evidence whose false-pass check did not pass (D-4.8 (5))."""
    import yaml

    from b2p import protocol
    from b2p.io import atomic_write

    path = path or protocol.PROTOCOL
    sha_path = sha_path or protocol.SHA_FILE
    protocol.check(path, sha_path)
    text = path.read_text(encoding="utf-8")
    if "\npass_rule:\n" in text:
        raise ValueError("refused: pass_rule is already registered; never changed")
    if not evidence.get("register"):
        raise ValueError("refused: false-pass above the limit; margins not registered")
    validate(s)
    if text.count(_FLOOR) != 1:
        raise ValueError("refused: protocol.yaml must hold one beta_floor section")
    head, tail = text.split(_FLOOR)
    lines = head.split("\n")
    cut = len(lines)
    while cut > 0 and lines[cut - 1].startswith("#"):
        cut -= 1
    note = (
        "# The backtest pass rule (06-DESIGN D-4.8, TL1 equivalence form; D-1.8,\n"
        "# D-1.38), registered by b2p.passrule.register before the sealed read and\n"
        "# never changed afterwards. Session V26 (WP1) wrote it; evidence holds its\n"
        "# false-pass check.\n"
    )
    body = yaml.safe_dump({"pass_rule": {**s, "evidence": evidence}},
                          sort_keys=False, allow_unicode=True, width=100)  # fmt: skip
    new_text = (
        "\n".join(lines[:cut]) + "\n" + note + body + "\n"
        + "\n".join(lines[cut:]) + _FLOOR + tail
    )  # fmt: skip
    atomic_write(path, new_text.encode("utf-8"))
    new = protocol.sha(path)
    atomic_write(sha_path, f"{new}  {path.name}\n".encode())
    return new


def load(*, path: Any = None, sha_path: Any = None) -> dict[str, Any]:
    """Return the registered pass_rule; refuse an edited file or a changed rule."""
    from b2p import protocol
    from b2p.rules import read_yaml

    path = path or protocol.PROTOCOL
    sha_path = sha_path or protocol.SHA_FILE
    protocol.check(path, sha_path)
    data: dict[str, Any] = dict(read_yaml(path))
    if "pass_rule" not in data:
        raise ValueError("refused: no pass_rule registered; the sealed read waits")
    s: dict[str, Any] = data["pass_rule"]
    validate(s)
    return s


# The protocol sha the lead approved for the sealed read (STOP answer 2026-11-16,
# STATUS "V26 STOP answers"; delegated, team lead may override). WP2 reads only
# under it.
# lead approved 2026-11-22, option_class_rule 2.0.0 smooth, e0 re-measured
# on FGIO 2026-11-18; re-registered 2026-11-28 with pool_rule 1.0.0 (Step 2
# session B, team lead approval; no Alachua value changes); again 2026-11-28 with
# validation_rule 1.0.0 (Step 2 session D; no Alachua value changes); again
# 2026-12-03 with pool_rule 1.1.0 (D2 to D4, team lead approval; no Alachua
# value changes)
APPROVED_SHA = "08b805dea4fbea5ace2d2aa951922de40980e13d3ecca087b28ef7c46dd64929"


def require_sealed_read(
    methods_map: dict[str, str], *, path: Any = None, sha_path: Any = None
) -> dict[str, Any]:
    """Return the registered pass_rule when a sealed read may start: the protocol is
    unedited, its sha is APPROVED_SHA, and the run's methods map equals methods_default
    (A2-M4: a backtest never selects a method). Refuse anything else."""
    from b2p import protocol

    path = path or protocol.PROTOCOL
    sha_path = sha_path or protocol.SHA_FILE
    have = protocol.check(path, sha_path)
    if have != APPROVED_SHA:
        raise ValueError(
            f"refused: protocol sha {have} is not the approved sha {APPROVED_SHA}"
        )
    rule = load(path=path, sha_path=sha_path)
    if dict(methods_map) != dict(rule["methods_default"]):
        raise ValueError(
            "refused: the run's methods map differs from methods_default; a sealed "
            "read scores the registered default methods only (A2-M4)"
        )
    return rule
