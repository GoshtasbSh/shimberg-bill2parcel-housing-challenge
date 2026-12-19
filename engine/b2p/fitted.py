"""This module writes and reads the fitted-parameter handoff file of a county,
validation/fitted/<county fips>-<sha>.json (STATUS "V21 prep answers"): alpha (county x
class) per draw (alpha_draws, D-1.3: alpha solved per draw given beta_d) with a
labelled summary alpha, the e to beta map, the shock sd, NB k, units per building and
rho_y, the method ids with their labels, and the data.lock and code sha it was fitted
on.

Session V20 made it for V21. The file name's sha is the sha256 of the file's bytes, so
V21 puts it in its run hash inputs. A file is registered when it was written under the
registered validation/protocol.yaml and every method it names has a measured e0 there;
the loader refuses a missing, edited or unregistered file, and a planted (test) file
unless asked. The real Alachua file is written only at the e0 registration.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import MISSING, asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from b2p import protocol
from b2p.download import REPO
from b2p.hazard import CLASSES
from b2p.io import atomic_write
from b2p.rules import parse_yaml

FITTED = REPO / "validation" / "fitted"
# 2: an unfit (NaN) value is written as JSON null (strict JSON, lead 2026-11-16)
# 3: the pooled 2-4 unit alpha (protocol option_class_rule, lead decision 2026-11-19)
# 4: the smooth best-hazard alpha (option_class_rule 2.0.0, team lead 2026-11-19)
SCHEMA = 4
# Written with every file, beside the summary label (not a Fitted field).
UNFIT_LABEL = (
    "null alpha: the class cell is unfit in that draw (no alpha matches its fit-year "
    "target); the engine reads it as -inf (b2p.hazard_draws.with_alpha), so the cell "
    "adds 0 units; -inf: a class with a zero target, also 0 units"
)
REPLICATES = 16  # the draws are 16 x points (b2p.hazard_draws, D-4.7)
ALPHA_SUMMARY_LABEL = (
    "summary only: alpha holds one value per class over the draws, for display; the "
    "hazard reads alpha_draws (alpha solved per draw given beta_d, D-1.3, DM4 vote)"
)
# The per-class shock sds are a diagnostic only (lead, STATUS "Shock sd pooled").
SHOCK_BY_CLASS_LABEL = "diagnostic, not used (D-1.23 shares the shock across classes)"
# The beta sweep of a real file (schema agreed with V21, lead GO V20-fit 2026-11-16).
SWEEP_LABEL = (
    "estimate: alpha refitted per draw at each sweep beta; beta not identified by the "
    "study elasticity"
)
# The pooled 2-4 unit hazard class (protocol option_class_rule, lead 2026-11-19).
POOLED_LABEL = (
    "estimate: one alpha for picked 2-unit and 3-4 unit options, fitted per draw at "
    "each sweep beta to their summed BPS target; chosen after the per-class fit "
    "(protocol option_class_rule)"
)
# The smooth best-hazard alpha (option_class_rule 2.0.0, team lead 2026-11-19).
SMOOTH_LABEL = (
    "estimate: 1-unit, pooled 2-4 and 5+ alphas solved jointly per draw at each sweep "
    "beta so the smooth best-hazard class units equal the BPS targets; choice scale 1 "
    "(protocol option_class_rule 2.0.0); the hazard reads these"
)
# The new-plat line (D-1.42; lead, STATUS "V21 ADU and new-plat answers").
NEW_PLAT_LABEL = (
    "new subdivisions and plats, not on existing parcels (D-1.42), estimate"
)
# shock_shares of a one-county fit (lead, STATUS "V21 W1-5 answers"): [0, 0, 1].
SHARES_ONE_COUNTY = (
    "not identified on 1 county (A3); Phase S fits ANOVA, shrunk (D-1.23)"
)
_FIPS = re.compile(r"12\d{3}")
_METHOD = re.compile(r"[a-z0-9_]+@\d+\.\d+\.\d+")
_HEX = re.compile(r"[0-9a-f]+")


@dataclass(frozen=True)
class Fitted:
    """The fitted parameters of one county (field names agreed with V21, STATUS "V21
    W1-5 answers"). alpha_draws maps the county fips -> n rows of one alpha per class
    (CLASSES order), n = 16 x draws_points, the draws of b2p.hazard_draws.build at
    draws_seed in its order (-inf: zero target, NaN: unfit); alpha is a labelled
    summary only (ALPHA_SUMMARY_LABEL). e_to_beta holds the (e, beta) pairs, e
    rising; shock_sd one pooled float shared by every class (D-1.23; STATUS "Shock
    sd pooled"; shock_sd_label says estimate), shock_sd_by_class the per-class values
    as a diagnostic (CLASSES order, NaN: none; SHOCK_BY_CLASS_LABEL); shock_shares
    [s_state, s_rpc, s_county] summing to 1 with shock_shares_label; nb_k and upb map
    class -> value; rho_y holds pooled and by_class; methods maps method id ->
    label."""

    county_fips: str
    alpha: dict[str, dict[str, float]]  # the labelled summary (ALPHA_SUMMARY_LABEL)
    e_to_beta: list[tuple[float, float]]
    shock_sd: float
    nb_k: dict[str, float]
    upb: dict[str, float]
    rho_y: dict[str, Any]
    methods: dict[str, str]
    labels: list[str]
    data_lock_sha: str
    code_sha: str
    alpha_draws: dict[str, list[list[float]]]
    draws_seed: int
    draws_points: int
    shock_shares: list[float]
    shock_shares_label: str
    # The counties the fit pooled over (WP3c FIX4); one county cannot identify the
    # state and RPC shares, so its shares are [0, 0, 1] with SHARES_ONE_COUNTY.
    fit_counties: list[str]
    # The fit-year mean of BPS x (1 - s_exist) per class (CLASSES order): units on
    # new subdivisions and plats, outside the parcel hazard (D-1.42).
    new_plat_units_per_year: list[float]
    new_plat_label: str
    shock_sd_label: str
    shock_sd_by_class: list[float]
    shock_sd_by_class_label: str
    planted: bool = False
    notes: dict[str, str] = field(default_factory=dict)
    # V20-fit (agreed with V21): beta (repr of the float) -> county fips -> n rows of
    # one alpha per class, refitted per draw at each beta of the registered sweep
    # (protocol beta_rule, evenly on [0, beta_cap]); the "0.0" rows equal alpha_draws.
    # Required in a real file; a planted file may omit it.
    alpha_draws_by_beta: dict[str, dict[str, list[list[float]]]] | None = None
    beta_sweep_label: str = ""
    # V20-fit schema 3: beta (the keys of alpha_draws_by_beta) -> county fips -> n
    # values, the alpha of the pooled 2-4 unit hazard class per draw (protocol
    # option_class_rule); it replaces the 2-units and 3-4 units columns for picked
    # options of those classes. Required in a real file; a planted file may omit it.
    alpha_pooled_2_4_by_beta: dict[str, dict[str, list[float]]] | None = None
    pooled_2_4_label: str = ""
    # V20-fit schema 4: beta (the keys of alpha_draws_by_beta) -> county fips -> n
    # rows of one alpha per class (CLASSES order; the 2-units column is the pooled
    # 2-4 class, 3-4 units -inf) solved under the smooth best-hazard rule (protocol
    # option_class_rule 2.0.0). The hazard reads these. Required in a real file.
    alpha_smooth_by_beta: dict[str, dict[str, list[list[float]]]] | None = None
    smooth_label: str = ""

    def alpha_array(self) -> Any:
        """The county's alpha_draws as a float array (n, classes)."""
        import numpy as np

        return np.asarray(self.alpha_draws[self.county_fips], dtype=np.float64)


def _enc(x: Any) -> Any:
    """JSON numbers stay; NaN (unfit, none) becomes null and the infinities the texts
    "inf" and "-inf", so the file is strict JSON (no NaN or Infinity token)."""
    if isinstance(x, float) and not math.isfinite(x):
        return None if math.isnan(x) else ("inf" if x > 0 else "-inf")
    if isinstance(x, dict):
        return {k: _enc(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_enc(v) for v in x]
    return x


def _dec(x: Any) -> Any:
    """The inverse of _enc below the top level: null is NaN, "inf" and "-inf" the
    infinities (a top-level null stays None: an omitted optional field)."""
    if x is None:
        return math.nan
    if x in ("inf", "-inf"):
        return float(x)
    if isinstance(x, dict):
        return {k: _dec(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_dec(v) for v in x]
    return x


def _no_constant(name: str) -> Any:
    raise ValueError(f"refused: a fitted file holds the non-JSON constant {name}")


def _by_class(name: str, d: dict[str, float], least: float | None = None) -> None:
    if sorted(d) != sorted(CLASSES):
        raise ValueError(f"{name}: one value per class {list(CLASSES)}, got {list(d)}")
    for v in d.values():
        if least is not None and not math.isnan(v) and not v >= least:
            raise ValueError(f"{name}: values must be >= {least} or NaN, got {v}")


def _check(f: Fitted) -> None:
    if not _FIPS.fullmatch(f.county_fips):
        raise ValueError(f"county: {f.county_fips!r} is not a Florida county fips")
    if list(f.alpha) != [f.county_fips]:
        raise ValueError(f"alpha: one row for the file's county {f.county_fips}")
    for row in f.alpha.values():
        _by_class("alpha", row)
    pairs = [(float(e), float(b)) for e, b in f.e_to_beta]
    ok = all(math.isfinite(e) and math.isfinite(b) and b >= 0 for e, b in pairs)
    if (
        not pairs
        or not ok
        or any(a[0] >= b[0] for a, b in zip(pairs, pairs[1:], strict=False))
    ):
        raise ValueError("e_to_beta: finite (e, beta >= 0) pairs, e strictly rising")
    sd = f.shock_sd
    if (
        not isinstance(sd, int | float)
        or isinstance(sd, bool)
        or not (math.isfinite(sd) and sd >= 0)
    ):
        raise ValueError(f"shock_sd: one pooled finite value >= 0, got {sd!r}")
    if not isinstance(f.shock_sd_label, str) or "estimate" not in f.shock_sd_label:
        raise ValueError("shock_sd_label: the pooled sd is labelled estimate")
    _per_class("shock_sd_by_class", f.shock_sd_by_class, 0.0)
    if f.shock_sd_by_class_label != SHOCK_BY_CLASS_LABEL:
        raise ValueError(f"shock_sd_by_class_label: must be {SHOCK_BY_CLASS_LABEL!r}")
    _check_shares(f)
    _by_class("nb_k", f.nb_k, 0.0)
    _by_class("upb", f.upb, 0.0)
    _by_class("rho_y by_class", dict(f.rho_y.get("by_class", {})))
    if not f.methods or not all(_METHOD.fullmatch(m) for m in f.methods):
        raise ValueError(f"methods: ids are name@x.y.z, got {list(f.methods)}")
    _check_draws(f)
    _check_sweep(f)
    _check_pooled(f)
    _check_smooth(f)
    for name, value, size in (("data_lock_sha", f.data_lock_sha, 64),
                              ("code_sha", f.code_sha, 40)):  # fmt: skip
        if len(value) != size or not _HEX.fullmatch(value):
            raise ValueError(f"{name}: a {size}-hex sha, got {value!r}")


def _per_class(name: str, v: Any, least: float) -> None:
    if not isinstance(v, list) or len(v) != len(CLASSES):
        raise ValueError(f"{name}: one value per class in {list(CLASSES)} order")
    for x in v:
        if not isinstance(x, int | float) or (not math.isnan(x) and not x >= least):
            raise ValueError(f"{name}: values must be >= {least} or NaN, got {x!r}")


def _check_shares(f: Fitted) -> None:
    sh = f.shock_shares
    ok = (
        isinstance(sh, list)
        and len(sh) == 3
        and all(isinstance(x, int | float) and math.isfinite(x) and x >= 0 for x in sh)
    )
    if not ok or abs(sum(sh) - 1.0) > 1e-12:
        raise ValueError(
            f"shock_shares: [s_state, s_rpc, s_county] >= 0 summing to 1, got {sh!r}"
        )
    if not isinstance(f.shock_shares_label, str) or not f.shock_shares_label.strip():
        raise ValueError("shock_shares_label: the shares need their label")
    fc = f.fit_counties
    ok = (
        isinstance(fc, list) and len(fc) >= 1 and len(set(fc)) == len(fc)
        and all(isinstance(c, str) and _FIPS.fullmatch(c) for c in fc)
        and f.county_fips in fc
    )  # fmt: skip
    if not ok:
        raise ValueError(
            f"fit_counties: distinct county fips including {f.county_fips}, got {fc!r}"
        )
    npu = f.new_plat_units_per_year
    if not (
        isinstance(npu, list) and len(npu) == len(CLASSES)
        and all(isinstance(x, int | float) and not isinstance(x, bool)
                and math.isfinite(x) and x >= 0 for x in npu)
    ):  # fmt: skip
        raise ValueError(
            "new_plat_units_per_year: 4 finite values >= 0 in CLASSES order, got "
            f"{npu!r}"
        )
    if f.new_plat_label != NEW_PLAT_LABEL:
        raise ValueError(f"new_plat_label: must be {NEW_PLAT_LABEL!r}")
    if len(fc) == 1 and (
        [float(x) for x in sh] != [0.0, 0.0, 1.0]
        or f.shock_shares_label != SHARES_ONE_COUNTY
    ):
        raise ValueError(
            "shock_shares: a one county fit cannot identify the state and RPC shares; "
            f"they are [0, 0, 1] labelled {SHARES_ONE_COUNTY!r}"
        )


def _whole(name: str, x: Any) -> int:
    if not isinstance(x, int) or isinstance(x, bool):
        raise ValueError(f"{name}: a whole number, got {x!r}")
    return x


def _check_draws(f: Fitted) -> None:
    import numpy as np

    seed = _whole("draws_seed", f.draws_seed)
    points = _whole("draws_points", f.draws_points)
    if seed < 0:
        raise ValueError(f"draws_seed: must be >= 0, got {seed}")
    if points < 4 or points & (points - 1):
        raise ValueError(f"draws_points: must be 2^k with k >= 2, got {points}")
    if not isinstance(f.alpha_draws, dict) or list(f.alpha_draws) != [f.county_fips]:
        raise ValueError(f"alpha_draws: one entry, the file's county {f.county_fips}")
    want = (REPLICATES * points, len(CLASSES))
    try:
        a = np.asarray(f.alpha_draws[f.county_fips], dtype=np.float64)
    except (TypeError, ValueError):
        raise ValueError("alpha_draws: not a rectangular array of numbers") from None
    if a.shape != want:
        raise ValueError(f"alpha_draws: shape {a.shape}, the draws need {want}")
    if np.isposinf(a).any():
        raise ValueError("alpha_draws: +inf is not an intercept")


def _check_sweep(f: Fitted) -> None:
    import numpy as np

    by = f.alpha_draws_by_beta
    if by is None:
        if not f.planted:
            raise ValueError("alpha_draws_by_beta: required in a real fitted file")
        return
    if f.beta_sweep_label != SWEEP_LABEL:
        raise ValueError(f"beta_sweep_label: must be {SWEEP_LABEL!r}")
    betas = []
    for key in by:
        try:
            b = float(key)
        except ValueError:
            raise ValueError(
                f"alpha_draws_by_beta: key {key!r} is not a float"
            ) from None
        if not (math.isfinite(b) and b >= 0):
            raise ValueError(f"alpha_draws_by_beta: beta {key} must be finite and >= 0")
        betas.append(b)
    steps = zip(betas, betas[1:], strict=False)
    if not betas or betas[0] != 0.0 or any(a >= b for a, b in steps):
        raise ValueError(f"alpha_draws_by_beta: betas from 0 strictly rising: {betas}")
    want = (REPLICATES * f.draws_points, len(CLASSES))
    for key, row in by.items():
        if not isinstance(row, dict) or list(row) != [f.county_fips]:
            raise ValueError(f"alpha_draws_by_beta[{key}]: one county {f.county_fips}")
        a = np.asarray(row[f.county_fips], dtype=np.float64)
        if a.shape != want:
            raise ValueError(f"alpha_draws_by_beta[{key}]: rows {a.shape}, need {want}")
        if np.isposinf(a).any():
            raise ValueError(f"alpha_draws_by_beta[{key}]: +inf is not an intercept")
    zero = np.asarray(by[next(iter(by))][f.county_fips], dtype=np.float64)
    if not np.array_equal(zero, f.alpha_array(), equal_nan=True):
        raise ValueError("alpha_draws_by_beta: the beta 0 rows must equal alpha_draws")


def _check_pooled(f: Fitted) -> None:
    import numpy as np

    by = f.alpha_pooled_2_4_by_beta
    if by is None:
        if not f.planted:
            raise ValueError("alpha_pooled_2_4_by_beta: required in a real fitted file")
        return
    if f.pooled_2_4_label != POOLED_LABEL:
        raise ValueError(f"pooled_2_4_label: must be {POOLED_LABEL!r}")
    if f.alpha_draws_by_beta is None or list(by) != list(f.alpha_draws_by_beta):
        raise ValueError(
            "alpha_pooled_2_4_by_beta: needs the same betas as alpha_draws_by_beta"
        )
    n = REPLICATES * f.draws_points
    for key, row in by.items():
        if not isinstance(row, dict) or list(row) != [f.county_fips]:
            raise ValueError(
                f"alpha_pooled_2_4_by_beta[{key}]: one county {f.county_fips}"
            )
        a = np.asarray(row[f.county_fips], dtype=np.float64)
        if a.shape != (n,):
            raise ValueError(
                f"alpha_pooled_2_4_by_beta[{key}]: {a.shape} values, need {n}"
            )
        if np.isposinf(a).any():
            raise ValueError(
                f"alpha_pooled_2_4_by_beta[{key}]: +inf is not an intercept"
            )


def _check_smooth(f: Fitted) -> None:
    import numpy as np

    by = f.alpha_smooth_by_beta
    if by is None:
        if not f.planted:
            raise ValueError("alpha_smooth_by_beta: required in a real fitted file")
        return
    if f.smooth_label != SMOOTH_LABEL:
        raise ValueError(f"smooth_label: must be {SMOOTH_LABEL!r}")
    if f.alpha_draws_by_beta is None or list(by) != list(f.alpha_draws_by_beta):
        raise ValueError(
            "alpha_smooth_by_beta: needs the same betas as alpha_draws_by_beta"
        )
    want = (REPLICATES * f.draws_points, len(CLASSES))
    for key, row in by.items():
        if not isinstance(row, dict) or list(row) != [f.county_fips]:
            raise ValueError(f"alpha_smooth_by_beta[{key}]: one county {f.county_fips}")
        a = np.asarray(row[f.county_fips], dtype=np.float64)
        if a.shape != want:
            raise ValueError(
                f"alpha_smooth_by_beta[{key}]: rows {a.shape}, need {want}"
            )
        if np.isposinf(a).any():
            raise ValueError(f"alpha_smooth_by_beta[{key}]: +inf is not an intercept")


def _registered(f: Fitted, path: Path, sha_path: Path) -> str:
    """Return the registered protocol sha; raise when the protocol was edited or a
    method of f has no measured e0 in it."""
    sha = protocol.check(path, sha_path)
    if not f.planted and f.alpha_draws_by_beta is not None:
        want = protocol.beta_rule(path, sha_path).sweep_points
        if len(f.alpha_draws_by_beta) != want:
            raise ValueError(
                f"alpha_draws_by_beta: {len(f.alpha_draws_by_beta)} betas, the "
                f"registered beta_rule has {want}"
            )
    data: Any = parse_yaml(path.read_text(encoding="utf-8"), path.name)
    rows: dict[str, Any] = dict(data.get("beta_floor") or {})
    for method in f.methods:
        if (rows.get(method) or {}).get("e0") is None:
            raise ValueError(
                f"refused: unregistered, the e0 of {method} is not measured in "
                f"{path.name}"
            )
    return sha


def _bytes(f: Fitted, protocol_sha: str) -> bytes:
    body = _enc(asdict(f)) | {"schema": SCHEMA, "protocol_sha": protocol_sha,
                              "alpha_summary_label": ALPHA_SUMMARY_LABEL,
                              "alpha_unfit_label": UNFIT_LABEL}  # fmt: skip
    text = json.dumps(body, sort_keys=True, indent=1, allow_nan=False)
    return (text + "\n").encode("utf-8")


def write(
    f: Fitted,
    folder: Path = FITTED,
    protocol_path: Path = protocol.PROTOCOL,
    sha_path: Path = protocol.SHA_FILE,
) -> Path:
    """Write folder/<fips>-<sha>.json (sha256 of the bytes) and return its path.
    Refuse bad content and a method without a measured e0 in the registered
    protocol."""
    _check(f)
    body = _bytes(f, _registered(f, protocol_path, sha_path))
    sha = hashlib.sha256(body).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{f.county_fips}-{sha}.json"
    atomic_write(path, body)
    return path


def load(
    county_fips: str,
    sha: str,
    folder: Path = FITTED,
    protocol_path: Path = protocol.PROTOCOL,
    sha_path: Path = protocol.SHA_FILE,
    *,
    allow_planted: bool = False,
) -> Fitted:
    """Return the fitted parameters of folder/<fips>-<sha>.json. Refuse a missing
    file, bytes whose sha256 is not the name's, a file written under another
    protocol sha or naming a method without a measured e0, and a planted file
    unless allow_planted."""
    path = folder / f"{county_fips}-{sha}.json"
    if not path.is_file():
        raise FileNotFoundError(f"refused: no fitted-parameter file {path}")
    body = path.read_bytes()
    have = hashlib.sha256(body).hexdigest()
    if have != sha:
        raise ValueError(f"refused: {path.name} has sha {have}, not its name's sha")
    raw = json.loads(body, parse_constant=_no_constant)
    if raw.pop("schema", None) != SCHEMA:
        raise ValueError(f"refused: {path.name} is not schema {SCHEMA}")
    written = raw.pop("protocol_sha", None)
    if raw.pop("alpha_summary_label", None) != ALPHA_SUMMARY_LABEL:
        raise ValueError(f"refused: {path.name} lacks the summary alpha label")
    if raw.pop("alpha_unfit_label", None) != UNFIT_LABEL:
        raise ValueError(f"refused: {path.name} lacks the unfit alpha label")
    data: dict[str, Any] = {k: None if v is None else _dec(v) for k, v in raw.items()}
    need = [x.name for x in fields(Fitted) if x.default is MISSING
            and x.default_factory is MISSING]  # fmt: skip
    lacking = [name for name in need if name not in data]
    if lacking:
        raise ValueError(f"refused: {path.name} lacks fields {lacking}")
    known = {x.name for x in fields(Fitted)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"refused: {path.name} has unknown fields {unknown}")
    data["e_to_beta"] = [tuple(p) for p in data["e_to_beta"]]
    for name in _BY_BETA:
        data[name] = _by_rising_beta(data.get(name))
    f = Fitted(**data)
    if f.county_fips != county_fips:
        raise ValueError(f"refused: {path.name} holds county {f.county_fips}")
    sha_now = _registered(f, protocol_path, sha_path)
    if written != sha_now:
        raise ValueError(
            f"refused: unregistered, {path.name} was written under protocol sha "
            f"{written}, the registered sha is {sha_now}"
        )
    if f.planted and not allow_planted:
        raise ValueError(f"refused: {path.name} is a planted (test) file")
    _check(f)
    return f


_BY_BETA = ("alpha_draws_by_beta", "alpha_pooled_2_4_by_beta", "alpha_smooth_by_beta")


def _by_rising_beta(by: Any) -> Any:
    """A per-beta table in rising beta order. The file is written with sorted text
    keys, and the text of a beta under 0.0001 ("7.8e-05") sorts after "0.00015", so
    the order read back is not the rising order written and checked (2026-12-19: the
    Clay County fit stopped the three-county pool on it). Keys that are not numbers
    are left for the checks to refuse."""
    if not isinstance(by, dict):
        return by
    try:
        keys = sorted(by, key=float)
    except (TypeError, ValueError):
        return by
    return {k: by[k] for k in keys}


_SHA_NAME = re.compile(r"[0-9a-f]{64}")


def registered(
    county_fips: str,
    folder: Path = FITTED,
    protocol_path: Path = protocol.PROTOCOL,
    sha_path: Path = protocol.SHA_FILE,
    *,
    allow_planted: bool = False,
) -> list[str]:
    """Return the shas, sorted, of the county's files in folder that load() accepts:
    a missing, edited, unregistered or (without allow_planted) planted file is left
    out. Session V28b (lead F7-7): the set a workbench 2.x run picks its default from
    and checks an override against."""
    out = []
    try:
        proto = tuple(_stat(p) for p in (protocol_path, sha_path))
    except OSError:
        return []
    for path in sorted(folder.glob(f"{county_fips}-*.json")):
        sha = path.stem[len(county_fips) + 1 :]
        if not _SHA_NAME.fullmatch(sha):
            continue
        try:
            key = (str(path), _stat(path), proto, allow_planted)
        except OSError:
            continue
        ok = _REGISTERED.get(key)
        if ok is None:
            try:
                load(county_fips, sha, folder, protocol_path, sha_path,
                     allow_planted=allow_planted)  # fmt: skip
                ok = True
            except (OSError, ValueError):
                ok = False
            if len(_REGISTERED) > 256:
                _REGISTERED.clear()
            _REGISTERED[key] = ok
        if ok:
            out.append(sha)
    return out


# registered(): one load per file state (path, size, mtime, the protocol's), since a
# load reads and checks the whole file (about 40 ms for the 1.25 MB Alachua one).
_REGISTERED: dict[tuple[Any, ...], bool] = {}


def _stat(path: Path) -> tuple[int, int]:
    st = path.stat()
    return (st.st_size, st.st_mtime_ns)


def rebind(
    path: Path,
    folder: Path = FITTED,
    protocol_path: Path = protocol.PROTOCOL,
    sha_path: Path = protocol.SHA_FILE,
    *,
    code_sha: str | None = None,
) -> tuple[Path, list[str]]:
    """Write the fitted record of path again under the registered protocol (after a
    re-registration that changed no fitted value, V20-fit 2026-11-22), optionally
    naming the code sha the fit ran on; return the new path and the top-level keys
    that differ. Refuse bytes that are not the name's sha and any difference other
    than protocol_sha and (when given) code_sha. The old file is removed."""
    body = path.read_bytes()
    want = path.stem.split("-", 1)[1]
    if hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"refused: {path.name} is not its name's sha")
    raw = json.loads(body, parse_constant=_no_constant)
    before = dict(raw)
    for k in ("schema", "protocol_sha", "alpha_summary_label", "alpha_unfit_label"):
        raw.pop(k, None)
    data: dict[str, Any] = {k: None if v is None else _dec(v) for k, v in raw.items()}
    data["e_to_beta"] = [tuple(p) for p in data["e_to_beta"]]
    for name in _BY_BETA:
        data[name] = _by_rising_beta(data.get(name))
    if code_sha is not None:
        data["code_sha"] = code_sha
    new = write(Fitted(**data), folder, protocol_path, sha_path)
    after = json.loads(new.read_bytes(), parse_constant=_no_constant)
    diff = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    allowed = {"protocol_sha"} | ({"code_sha"} if code_sha is not None else set())
    if not set(diff) <= allowed:
        new.unlink()
        raise ValueError(f"refused: a rebind changed {sorted(set(diff) - allowed)}")
    if new != path:
        path.unlink()
    return new, diff
