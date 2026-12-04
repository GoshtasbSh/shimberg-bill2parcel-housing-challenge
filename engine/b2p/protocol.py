"""This module guards the pre-registration file validation/protocol.yaml (06-DESIGN
D-1.39, D-4.8; ARCH-12b; AMENDMENT-A2 A2-M4, A2-M6): it checks the file against its
registered sha256 (validation/protocol.sha256), and writes the measured beta floor e0
of an option-rule method id into the file, once, re-registering the sha. The sha covers
the canonical form (canonical): only the assumption-set version token is normalised.
It also reads the registered study-elasticity prior e_prior (D-1.4 (c); V20 WP3c FIX3)
and gives its quantile function for the hazard draws (b2p.hazard_draws, column 15).

Session V20 made it (WP1). The sha covers the whole file (canonical form), so dims,
methods_default, the TL13 thresholds and e0 are all inside it; the team lead confirms
the registered
sha before any sealed read (RUNBOOK-v2 V20).
"""

import hashlib
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from b2p.download import REPO
from b2p.fit import Floor
from b2p.io import atomic_write
from b2p.rules import parse_yaml

PROTOCOL = REPO / "validation" / "protocol.yaml"
SHA_FILE = REPO / "validation" / "protocol.sha256"
_SECTION = "\nbeta_floor:\n"


# The assumption-set version token (lead decision 2026-11-16, option b: a relabel of the
# set's version in the axis sources, as main's 1.11.0 -> 1.12.1, is not an edit of a
# pre-registered value). Only this token is normalised; the file name, every value,
# range, distribution, key and all other text stay covered by the sha.
_VERSION_TOKEN = re.compile(r"(fl-\d{4}q\d\.yaml) \d+\.\d+\.\d+")


def canonical(text: str) -> str:
    """The registered form of the file: the assumption-set version token
    (fl-2026q3.yaml X.Y.Z) replaced by fl-2026q3.yaml <version>, nothing else."""
    return _VERSION_TOKEN.sub(r"\1 <version>", text)


def sha(path: Path = PROTOCOL) -> str:
    """The sha256 of the file's canonical form (UTF-8)."""
    text = path.read_text(encoding="utf-8")
    return hashlib.sha256(canonical(text).encode("utf-8")).hexdigest()


def registered(sha_path: Path = SHA_FILE) -> str:
    """The registered sha256 (first word of the sha file)."""
    words = sha_path.read_text(encoding="utf-8").split()
    if not words or len(words[0]) != 64:
        raise ValueError(f"{sha_path} holds no sha256")
    return words[0]


def check(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> str:
    """Return the registered sha; raise ValueError when the file differs from it."""
    have, want = sha(path), registered(sha_path)
    if have != want:
        raise ValueError(
            f"refused: {path.name} sha {have} differs from the registered sha {want}; "
            "a pre-registered value was edited"
        )
    return want


@dataclass(frozen=True)
class EPrior:
    """The registered e prior: kind (uniform, normal or lognormal_bounds) and its
    params, the study point, the study quantity, horizon and numerator type, and the
    source, derived arithmetic and label."""

    kind: str
    params: dict[str, float]
    point: float
    numerator_type: str
    horizon_years: float
    quantity: str
    source: str
    derived: str
    label: str


_KIND_PARAMS = {"uniform": ("low", "high"), "normal": ("mean", "sd"),
                "lognormal_bounds": ("p10", "p90")}  # fmt: skip
_E_TEXT = ("numerator_type", "quantity", "source", "derived", "label")


def e_prior(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> EPrior:
    """Return the registered e_prior; refuse an edited file, a missing section
    (NOT FOUND), an unknown kind and params that do not make a distribution."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("e_prior")
    if not isinstance(raw, dict):
        raise ValueError(f"refused: e_prior is NOT FOUND in {path.name} (D-1.4 (c))")
    kind = raw.get("kind")
    if kind not in _KIND_PARAMS:
        raise ValueError(f"e_prior kind {kind!r}: one of {sorted(_KIND_PARAMS)}")
    params: dict[str, float] = {}
    for name in _KIND_PARAMS[kind]:
        value = raw.get(name)
        if (
            not isinstance(value, int | float)
            or isinstance(value, bool)
            or not (math.isfinite(value))
        ):
            raise ValueError(f"e_prior {kind} needs a finite {name}, got {value!r}")
        params[name] = float(value)
    if kind == "uniform" and not 0.0 <= params["low"] < params["high"]:
        raise ValueError(f"e_prior uniform needs 0 <= low < high: {params}")
    if kind == "normal" and not params["sd"] > 0:
        raise ValueError(f"e_prior normal needs sd > 0: {params}")
    if kind == "lognormal_bounds" and not 0 < params["p10"] < params["p90"]:
        raise ValueError(f"e_prior lognormal_bounds needs 0 < p10 < p90: {params}")
    point, horizon = raw.get("point"), raw.get("horizon_years")
    if not isinstance(point, int | float) or not isinstance(horizon, int | float):
        raise ValueError("e_prior needs its study point and horizon_years")
    text = {k: raw.get(k) for k in _E_TEXT}
    if not all(isinstance(v, str) and v.strip() for v in text.values()):
        raise ValueError(f"e_prior needs {', '.join(_E_TEXT)} as text")
    if text["numerator_type"] not in ("stock", "flow"):
        raise ValueError(
            f"e_prior numerator_type must be stock or flow (D-1.4 R1), got "
            f"{text['numerator_type']!r}"
        )
    if not (math.isfinite(horizon) and horizon > 0):
        raise ValueError(f"e_prior horizon_years must be > 0, got {horizon}")
    if kind == "uniform" and not params["low"] <= point <= params["high"]:
        raise ValueError(
            f"e_prior point {point} lies outside [low, high] = "
            f"[{params['low']}, {params['high']}]"
        )
    return EPrior(kind, params, float(point), str(text["numerator_type"]),
                  float(horizon), str(text["quantity"]), str(text["source"]),
                  str(text["derived"]), str(text["label"]))  # fmt: skip


def e_ppf(prior: EPrior) -> Callable[[Any], Any]:
    """The quantile function of the prior: u in [0, 1] -> e (uniform low + u (high -
    low); normal mean + sd z; lognormal_bounds exp(m + s z) through p10 and p90)."""
    import numpy as np
    from scipy.special import ndtri  # type: ignore[import-untyped]

    q = prior.params
    if prior.kind == "uniform":
        return lambda u: (
            q["low"] + np.asarray(u, dtype=np.float64) * (q["high"] - q["low"])
        )
    if prior.kind == "normal":
        return lambda u: q["mean"] + q["sd"] * ndtri(np.asarray(u, dtype=np.float64))
    z90 = float(ndtri(0.9))
    lo, hi = math.log(q["p10"]), math.log(q["p90"])
    m, sd = (lo + hi) / 2.0, (hi - lo) / (2.0 * z90)
    return lambda u: np.exp(m + sd * ndtri(np.asarray(u, dtype=np.float64)))


@dataclass(frozen=True)
class AduRate:
    """The registered ADU rate (D-1.41): per_year ADUs (low, point, high) of the
    counted jurisdiction, the lot count n_lots and the per_lot rate (None while NOT
    FOUND), and the denominator, derived arithmetic, source and label."""

    kind: str
    u_column: int
    per_year: dict[str, float]
    n_lots: int | None
    per_lot: dict[str, float] | None
    denominator: str
    derived: str
    source: str
    label: str


_LPH = ("low", "point", "high")
_ADU_TEXT = ("denominator", "derived", "source", "label")


def _not_found(x: Any) -> bool:
    return isinstance(x, str) and x.strip().upper() == "NOT FOUND"


def _triple(name: str, x: Any) -> dict[str, float]:
    if not isinstance(x, dict) or sorted(x) != sorted(_LPH):
        raise ValueError(f"adu_rate {name} needs low, point and high, got {x!r}")
    v = {k: x[k] for k in _LPH}
    if not all(isinstance(y, int | float) and not isinstance(y, bool)
               and math.isfinite(y) and y > 0 for y in v.values()):  # fmt: skip
        raise ValueError(f"adu_rate {name}: every value finite and > 0, got {v}")
    if not v["low"] <= v["point"] <= v["high"]:
        raise ValueError(f"adu_rate {name}: low <= point <= high, got {v}")
    return {k: float(y) for k, y in v.items()}


def adu_rate(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> AduRate:
    """Return the registered adu_rate (D-1.41); refuse an edited file, a missing
    section (NOT FOUND), a kind other than uniform, rates out of order, a per_lot
    rate without its lot count (or the reverse) or one that is not per_year / n_lots,
    and a label that does not say estimate."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("adu_rate")
    if not isinstance(raw, dict):
        raise ValueError(f"refused: adu_rate is NOT FOUND in {path.name} (D-1.41)")
    if raw.get("kind") != "uniform":
        raise ValueError(f"adu_rate kind must be uniform, got {raw.get('kind')!r}")
    col = raw.get("u_column")
    if not isinstance(col, int) or isinstance(col, bool) or not 27 <= col <= 47:
        raise ValueError(
            "adu_rate u_column must be a dims column from 27 to 47 (15 is e, 16 to "
            f"26 the shocks, 48 to 63 reserved), got {col!r}"
        )
    per_year = _triple("per_year", raw.get("per_year"))
    n, lot = raw.get("n_lots"), raw.get("per_lot")
    if _not_found(n) != _not_found(lot):
        raise ValueError(
            "adu_rate n_lots and per_lot are set together or both NOT FOUND"
        )
    n_lots: int | None = None
    per_lot: dict[str, float] | None = None
    if not _not_found(n):
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            raise ValueError(f"adu_rate n_lots must be a whole number > 0, got {n!r}")
        n_lots = n
        per_lot = _triple("per_lot", lot)
        for k in _LPH:
            want = per_year[k] / n
            if abs(per_lot[k] - want) > 1e-3 * want:
                raise ValueError(
                    f"adu_rate per_lot {k} {per_lot[k]} is not per_year / n_lots "
                    f"= {want}"
                )
    text = {k: raw.get(k) for k in _ADU_TEXT}
    if not all(isinstance(v, str) and v.strip() for v in text.values()):
        raise ValueError(f"adu_rate needs {', '.join(_ADU_TEXT)} as text")
    if not str(text["label"]).startswith("estimate"):
        raise ValueError("adu_rate label must start with estimate (D-1.41)")
    return AduRate(
        "uniform", col, per_year, n_lots, per_lot, str(text["denominator"]),
        str(text["derived"]), str(text["source"]), str(text["label"]),
    )  # fmt: skip


_N_FOUND = "  n_lots: NOT FOUND\n  per_lot: NOT FOUND\n"


def set_adu_n(
    n_lots: int, run_hash: str, *, path: Path = PROTOCOL, sha_path: Path = SHA_FILE
) -> str:
    """Write adu_rate n_lots (the model's ADU-eligible lots of the counted city, from
    the store run run_hash) and per_lot = per_year / n_lots, once, and re-register the
    sha; return the new sha. Refuse an edited file, a count already set, n_lots <= 0
    and a run hash that is not 64 hex."""
    check(path, sha_path)
    if not isinstance(n_lots, int) or isinstance(n_lots, bool) or n_lots <= 0:
        raise ValueError(f"n_lots must be a whole number > 0, got {n_lots!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", run_hash):
        raise ValueError(f"run_hash must be 64 hex, got {run_hash!r}")
    text = path.read_text(encoding="utf-8")
    if text.count(_N_FOUND) != 1:
        raise ValueError("refused: adu_rate n_lots is already set (registered once)")
    per_year = adu_rate(path, sha_path).per_year
    lot = ", ".join(f"{k}: {per_year[k] / n_lots!r}" for k in _LPH)
    body = (f"  n_lots: {n_lots}\n  n_lots_run: {run_hash}\n"
            f"  per_lot: {{{lot}}}\n")  # fmt: skip
    atomic_write(path, text.replace(_N_FOUND, body).encode("utf-8"))
    new = sha(path)
    atomic_write(sha_path, f"{new}  {path.name}\n".encode())
    adu_rate(path, sha_path)  # the written section reads back
    return new


def adu_rate_per_lot(
    path: Path = PROTOCOL, sha_path: Path = SHA_FILE
) -> dict[str, float]:
    """The per-lot annual ADU rate (low, point, high); refused while the lot count is
    NOT FOUND, so no ADU number is produced before it is registered."""
    a = adu_rate(path, sha_path)
    if a.per_lot is None:
        raise ValueError(
            "refused: adu_rate n_lots is NOT FOUND (computed at the e0 registration "
            "with V11e merged); no per-lot ADU rate, no ADU numbers (D-1.41)"
        )
    return a.per_lot


@dataclass(frozen=True)
class BetaRule:
    """The registered beta rule (STATUS "e0 denominator and beta", team lead
    2026-11-16): the point beta and the labelled sensitivity sweep on [0, beta_cap]."""

    point: float
    sweep_points: int
    note: str


BETA_NOTE = "beta not identified by the study elasticity; sensitivity shown"


def beta_rule(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> BetaRule:
    """Return the registered beta rule; refuse an edited file, a missing section, a
    point other than 0, fewer than 2 sweep points and another note."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("beta_rule")
    if not isinstance(raw, dict):
        raise ValueError(f"refused: beta_rule is NOT FOUND in {path.name}")
    point, n, note = raw.get("point"), raw.get("sweep_points"), raw.get("note")
    if point != 0:
        raise ValueError(f"beta_rule point must be 0 (team lead), got {point!r}")
    if not isinstance(n, int) or isinstance(n, bool) or n < 2:
        raise ValueError(f"beta_rule sweep_points must be a whole number >= 2: {n!r}")
    if note != BETA_NOTE:
        raise ValueError(f"beta_rule note must be {BETA_NOTE!r}")
    return BetaRule(0.0, n, BETA_NOTE)


# The option class rule (lead decision 2026-11-19, delegated by the team lead; the team
# lead may override): the hazard class whose alpha a picked option of each BPS class
# gets.
POOLED_2_4 = "2-4 units pooled"
_HAZARD_CLASS = {"1-unit": ("1-unit",), "2-units": (POOLED_2_4,),
                 "3-4 units": (POOLED_2_4,), "5+ units": ("5+ units",)}  # fmt: skip


def option_class_rule(
    path: Path = PROTOCOL, sha_path: Path = SHA_FILE
) -> dict[str, str]:
    """Return the registered BPS class -> hazard class map (D-1.1: the max-g option's
    class picks the alpha); refuse an edited file, a missing section, a missing class
    and any map other than the registered pooled 2-4 rule."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("option_class_rule")
    if not isinstance(raw, dict) or not isinstance(raw.get("hazard_class"), dict):
        raise ValueError(f"refused: option_class_rule is NOT FOUND in {path.name}")
    got = {str(k): str(v) for k, v in raw["hazard_class"].items()}
    if set(got) != set(_HAZARD_CLASS):
        raise ValueError(
            f"option_class_rule must map every BPS class {sorted(_HAZARD_CLASS)}: "
            f"{sorted(got)}"
        )
    for k, allowed in _HAZARD_CLASS.items():
        if got[k] not in allowed:
            raise ValueError(
                f"option_class_rule {k} must be {allowed[0]!r}: {got[k]!r}"
            )
    return {k: got[k] for k in _HAZARD_CLASS}


SMOOTH_PICK = (
    "smooth best hazard (log-sum-exp over valid options, softmax class shares)"
)
OPTION_RULE_VERSION = "2.0.0"


@dataclass(frozen=True)
class OptionRule:
    version: str
    pick: str
    choice_scale: float
    hazard_class: dict[str, str]


def option_rule(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> OptionRule:
    """Return the registered option rule 2.0.0 (team lead decision 2026-11-19): the
    smooth best-hazard pick, choice scale 1 and the hazard class map; refuse another
    version, pick or scale (and everything option_class_rule refuses)."""
    hc = option_class_rule(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data["option_class_rule"]
    version = str(raw.get("version"))
    if version != OPTION_RULE_VERSION:
        raise ValueError(
            f"option_class_rule version must be {OPTION_RULE_VERSION}: {version!r}"
        )
    if raw.get("pick") != SMOOTH_PICK:
        raise ValueError(f"option_class_rule pick must be {SMOOTH_PICK!r}")
    scale = (raw.get("choice_scale") or {}).get("value")
    if scale != 1.0:
        raise ValueError(f"option_class_rule choice_scale must be 1.0: {scale!r}")
    return OptionRule(version, SMOOTH_PICK, 1.0, hc)


# Step 2 session B (team lead 2026-11-28): the pooled fit of two or more counties.
POOL_RULE_VERSION = "1.1.0"  # 1.1.0: D3 class values, D4 no own sd (2026-12-03)
_POOL_TEXT = ("shock_sd", "shock_shares", "beta_cap", "alpha_shrinkage", "label",
              "class_dispersion", "own_sd_not_found")  # fmt: skip


def pool_rule(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> str:
    """Return the registered pool_rule version (b2p.fit_pool); refuse an edited
    protocol, a missing block, another version or a missing method text."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("pool_rule") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raise ValueError("protocol: no pool_rule is registered")
    version = str(raw.get("version"))
    if version != POOL_RULE_VERSION:
        raise ValueError(f"pool_rule version must be {POOL_RULE_VERSION}: {version!r}")
    for k in _POOL_TEXT:
        if not isinstance(raw.get(k), str) or not raw[k].strip():
            raise ValueError(f"pool_rule: {k} must be a registered text")
    return version


# Step 2 session D (team lead 2026-11-28): the spatial validation of Phase S.
VALIDATION_RULE_VERSION = "1.0.0"
_VALIDATION_TEXT = ("label", "folds", "scoring", "binomial_coverage", "mase")
_MORAN_TEXT = ("residual", "weights", "statistic", "p_value", "seed_rule", "knn_rule",
               "family")  # fmt: skip


@dataclass(frozen=True)
class ValidationRule:
    """The registered validation_rule numbers (b2p.folds, b2p.moran)."""

    version: str
    nominal_coverage: float
    permutations: int
    seed: int
    knn: int
    alpha: float
    min_counties: int


def validation_rule(path: Path = PROTOCOL, sha_path: Path = SHA_FILE) -> ValidationRule:
    """Return the registered validation_rule; refuse an edited protocol, a missing
    block, another version, a missing method text or a number out of range."""
    check(path, sha_path)
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    raw = data.get("validation_rule") if isinstance(data, dict) else None
    if not isinstance(raw, dict) or not isinstance(raw.get("moran"), dict):
        raise ValueError("protocol: no validation_rule is registered")
    version = str(raw.get("version"))
    if version != VALIDATION_RULE_VERSION:
        raise ValueError(
            f"validation_rule version must be {VALIDATION_RULE_VERSION}: {version!r}"
        )
    m = raw["moran"]
    for k, src in [(k, raw) for k in _VALIDATION_TEXT] + [(k, m) for k in _MORAN_TEXT]:
        if not isinstance(src.get(k), str) or not src[k].strip():
            raise ValueError(f"validation_rule: {k} must be a registered text")
    rule = ValidationRule(
        version=version, nominal_coverage=float(raw["nominal_coverage"]),
        permutations=int(m["permutations"]), seed=int(m["seed"]),
        knn=int(m["knn_check"]), alpha=float(m["family_alpha"]),
        min_counties=int(m["min_counties"]),
    )  # fmt: skip
    if not (0 < rule.nominal_coverage < 1 and 0 < rule.alpha < 1
            and rule.permutations >= 99 and rule.knn >= 1
            and rule.min_counties >= 3):  # fmt: skip
        raise ValueError(f"validation_rule: a number is out of range: {rule}")
    return rule


def _num(x: float) -> float | str | None:
    """A class elasticity for YAML: NaN (no units today) is null, -inf (the class
    empties at +10%) is the text "class emptied"."""
    if math.isnan(x):
        return None
    return "class emptied" if x == -math.inf else float(x)


def register_e0(
    floor: Floor,
    *,
    fit_years: Sequence[int],
    atoms: str,
    path: Path = PROTOCOL,
    sha_path: Path = SHA_FILE,
    remeasure: str | None = None,
    superseded: str | None = None,
    on: str | None = None,
) -> str:
    """Write a measured e0 (b2p.fit.floor) for its method id into beta_floor and
    re-register the sha; return the new sha. Refuse an edited file, a method id not
    in methods_default and an e0 already measured (D-1.39: never changed after).
    remeasure (a team-lead reason, 2026-11-22: the parcel data changed) replaces a
    measured row only, with superseded (the label of the old value) and on (the ISO
    date): the old numbers stay under superseded with label, date and reason, and a
    method that left methods_default but has a row may be re-measured."""
    check(path, sha_path)
    text = path.read_text(encoding="utf-8")
    data: dict[str, Any] = dict(parse_yaml(text, path.name))
    if text.count(_SECTION) != 1 or list(data)[-1] != "beta_floor":
        raise ValueError("refused: beta_floor must be the last section of the file")
    rows = dict(data["beta_floor"])
    old = dict(rows.get(floor.method) or {})
    why = (remeasure or "").strip()
    measured = old.get("e0") is not None
    known = floor.method in data["methods_default"].values() or (bool(why) and measured)
    if not known:
        raise ValueError(
            f"refused: {floor.method} is not a methods_default id; e0 is stored per "
            "registered method (A2-M6)"
        )
    if measured and not why:
        raise ValueError(f"refused: e0 of {floor.method} is already measured")
    if why and not measured:
        raise ValueError(f"refused: nothing to re-measure, {floor.method} has no e0")
    label = (superseded or "").strip()
    date = (on or "").strip()
    if why and not (label and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)):
        raise ValueError(
            "refused: a re-measure needs a superseded label and an ISO date "
            "(YYYY-MM-DD)"
        )
    history = list(old.get("superseded") or [])
    if why:
        keep = ("e0", "capacity_bound", "option_switch", "fit_years", "atoms")
        entry: dict[str, Any] = {"label": label, "date": date, "reason": why}
        history.append(entry | {k: old[k] for k in keep if k in old})
    rows[floor.method] = {
        "status": "measured",
        "e0": float(floor.e0),
        "capacity_bound": float(floor.capacity_bound),
        "option_switch": float(floor.option_switch),
        "by_class": {k: _num(v) for k, v in floor.by_class.items()},
        "numerator": floor.numerator,
        "change": float(floor.change),
        "shock_sd": float(floor.shock_sd),
        "u0_five_year_units": float(floor.u0),
        "u1_five_year_units": float(floor.u1),
        "unfit_cells": [[c, k] for c, k in floor.unfit],
        "emptied_classes": list(floor.emptied),
        "fit_years": [int(y) for y in fit_years],
        "atoms": atoms,
    }
    if why:
        rows[floor.method] |= {"remeasure": why, "superseded": history}
    head = text.split(_SECTION)[0]
    body = yaml.safe_dump({"beta_floor": rows}, sort_keys=False, allow_unicode=True,
                          width=100)  # fmt: skip
    atomic_write(path, (head + "\n" + body).encode("utf-8"))
    new = sha(path)
    atomic_write(sha_path, f"{new}  {path.name}\n".encode())
    return new
