"""This module is the lever points and grids of a 2.x run (B10, B10b; 06-DESIGN D-4.5,
D-4.12; ARCH-11). Session V25 WP1 and WP3 made it. A point is the run's own from-atoms
simulation (b2p.runs.remade, the code reproduce --from-atoms runs) with one lever at
one registered level, returned as canonical JSON bytes holding the run's Figures at
that point and its ADU rows (D-1.41). The live worker passes the live store's
mapped tables and a job reads the release tables; the bytes are the same either way
(D-4.5), because nothing else differs.

The five levers and their levels are config (assumptions/levers.yaml, each an
`estimate`). A grid is every level of one lever, cached as
<run>/levers/<lever>.json and keyed by the run_hash, the run's data.lock lock_sha
and the levers file sha; an entry with another key is purged and rebuilt. An output
made from a synthetic store carries "synthetic": true; a real one has no such key.
bake saves every registered point of a run under <run>/levers/points/ from one atoms
load (the "levers" job queued after each 2.x run, lead decision 2026-11-22), so a
slider read is a saved-point read.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]

from b2p import figure, io, runs, vocab
from b2p.hazard import Overrides
from b2p.manifests import CountyResult, SeResult, StateResult
from b2p.outcome_draws import outcome_draws_of, outcome_table
from b2p.rules import read_yaml

LEVERS_FILE = Path(__file__).resolve().parents[2] / "assumptions" / "levers.yaml"
LEVER_IDS = ("cost_scale", "fee_multiplier", "rent_scale", "r_dev", "beta_quantile")
GRID_DIR = "levers"
# the saved points a slider reads back (the pre-bake job and the evaluate route)
POINTS_DIR = Path(GRID_DIR) / "points"
# /2 (checker A1): the levers file sha; /3 (lead, D-3.2): every Figure's no-feedback
# line; /4 (V23, FI-26): every difference Figure's chance SEs; so a point saved
# under an older schema is stale (saved_point)
POINT_SCHEMA = "b2p.lever_point/4"
# the levers a run lacks, recorded by bake with the key of the points (checker A3)
REFUSED_FILE = "refused.json"
GRID_SCHEMA = "b2p.lever_grid/1"
# the levers whose only exact points are their registered levels (level_ok)
GRID_ONLY = frozenset({"beta_quantile"})


@dataclass(frozen=True)
class Lever:
    """One named lever: its levels (rising, 3 to 5) and its default among them."""

    id: str
    label: str
    unit: str
    levels: tuple[float, ...]
    default: float
    source: str


def load_levers(path: Path = LEVERS_FILE) -> dict[str, Lever]:
    """Return the levers of path by id; refuse a file that names other levers, a
    lever with fewer than 3 or more than 5 levels, levels that do not rise, a
    non-finite level or a default that is not one of its levels."""
    raw = read_yaml(path).get("levers")
    if not isinstance(raw, dict) or sorted(raw) != sorted(LEVER_IDS):
        raise ValueError(f"{path} must name exactly the levers {', '.join(LEVER_IDS)}")
    out: dict[str, Lever] = {}
    for key in LEVER_IDS:
        item = raw[key]
        levels = tuple(float(x) for x in item["levels"])
        if not 3 <= len(levels) <= 5:
            raise ValueError(f"lever {key}: 3 to 5 levels, not {len(levels)}")
        if not all(math.isfinite(x) for x in levels) or list(levels) != sorted(
            set(levels)
        ):
            raise ValueError(f"lever {key}: levels must be finite and rising")
        default = float(item["default"])
        if default not in levels:
            raise ValueError(f"lever {key}: the default {default} is not a level")
        if key in ("r_dev", "beta_quantile") and not (
            levels[0] >= 0.0 and levels[-1] <= 1.0
        ):
            raise ValueError(f"lever {key}: quantile levels lie in [0, 1]")
        out[key] = Lever(
            id=key,
            label=str(item["label"]),
            unit=str(item["unit"]),
            levels=levels,
            default=default,
            source=str(item["source"]),
        )
    return out


def point_of(
    lever_id: str, level: float, default: float | None = None
) -> runs.LeverPoint:
    """Return the engine point of one lever level (every other lever at the run's own
    value). The default level is the run itself (no change at all), so the default
    point is the run's own bytes: for r_dev and beta that is the run's own draws
    (drawn r and beta, or the registered point beta), not one quantile."""
    if default is not None and float(level) == float(default):
        return runs.LeverPoint()
    if lever_id == "cost_scale":
        return runs.LeverPoint(overrides=Overrides(cost_scale=level))
    if lever_id == "fee_multiplier":
        return runs.LeverPoint(overrides=Overrides(fee_multiplier=level))
    if lever_id == "rent_scale":
        return runs.LeverPoint(overrides=Overrides(rent_scale=level))
    if lever_id == "r_dev":
        return runs.LeverPoint(r_dev_q=level)
    if lever_id == "beta_quantile":
        return runs.LeverPoint(beta_q=level)
    raise ValueError(f"unknown lever {lever_id!r}")


def level_ok(lever: Lever, level: float) -> bool:
    """True when level is an exact point of lever. A lever that moves one continuous
    input (cost, fee, rent scale; the r_dev quantile of each class's range) takes any
    finite level inside its registered range, so a workbench number field gets an
    exact point (D-3.2; D-4.12: "other values need the workbench"); beta_quantile is a
    position on the discrete fitted beta sweep (each beta with its own fitted alpha),
    so only its registered levels are points (V25 walk, 2026-11-23)."""
    x = float(level)
    if not math.isfinite(x):
        return False
    if lever.id in GRID_ONLY:
        return x in lever.levels
    return lever.levels[0] <= x <= lever.levels[-1]


def _checked_level(table: Mapping[str, Lever], lever_id: str, level: float) -> Lever:
    lever = table.get(lever_id)
    if lever is None:
        raise ValueError(f"unknown lever {lever_id!r}: one of {', '.join(LEVER_IDS)}")
    if not level_ok(lever, level):
        what = (
            f"one of its registered levels ({', '.join(str(x) for x in lever.levels)})"
            if lever_id in GRID_ONLY
            else f"from {lever.levels[0]} to {lever.levels[-1]}"
        )
        raise ValueError(f"{level} is not a level of {lever_id}: {what}")
    return lever


def _point_body(
    a: runs.AtomsRun,
    lever_id: str,
    level: float,
    synthetic: bool,
    levers_file: Path = LEVERS_FILE,
) -> dict[str, Any]:
    lever = load_levers(levers_file)[lever_id]
    r = runs.remade(a, point_of(lever_id, float(level) + 0.0, lever.default))
    files = runs._content(r.state, r.county, r.extras)
    # the run's own file round trip, so the default point is the run's Figures
    state = [
        StateResult.model_validate(x)
        for x in json.loads(runs.canonical_bytes(files["state.json"]))
    ]
    county = [
        CountyResult.model_validate(x)
        for x in json.loads(runs.canonical_bytes(files["counties.json"]))
    ]
    draws = outcome_draws_of(outcome_table(r.per_draw))
    # V23: the point's own replicate rows give its chance SEs, as se.json does for a run
    se = [
        SeResult.model_validate(x)
        for x in json.loads(runs.canonical_bytes(files[runs.SE_FILE]))
    ] if runs.SE_FILE in files else None  # fmt: skip
    answers = figure.answers(
        a.m, state, county, draws, figure.meaningful_effect(figure.PROTOCOL), se
    )
    body: dict[str, Any] = {
        "schema": POINT_SCHEMA,
        "run_hash": a.m.run_hash,
        "lock_sha": a.m.lock_sha,
        "levers_sha": _sha(levers_file),
        "lever": lever_id,
        "level": float(level) + 0.0,  # -0.0 is the 0.0 level (one body)
        "answers": _no_feedback(json.loads(answers.model_dump_json())),
        # the ADU class is published apart from the Figures (D-1.41): the point
        # carries its rows too, as the run's adu.json holds them
        "adu": json.loads(runs.canonical_bytes(files[runs.ADU_FILE])),
    }
    if synthetic:
        body["synthetic"] = True
    return body


def _no_feedback(answers: dict[str, Any]) -> dict[str, Any]:
    """Add the no-feedback line (lead decision 2026-11-22, D-3.2, G142) to the
    cannot_say of every Figure of a point: a point moves one input with rents, land
    prices and the permit trend held. The words are the vocab term, so they travel
    with the numbers into saved points, grids and the static export."""
    line = vocab.label("terms", "no_feedback")
    for fig in answers["figures"]:
        if line not in fig["cannot_say"]:
            fig["cannot_say"].append(line)
    return answers


def _dumps(obj: Mapping[str, Any]) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def evaluate_point(
    run: Path,
    lever_id: str,
    level: float,
    *,
    data: Path | None = None,
    tables: Mapping[str, pa.Table] | None = None,
    synthetic: bool = False,
    levers_file: Path = LEVERS_FILE,
    roots: Sequence[Path] = (),
) -> bytes:
    """Return the canonical JSON bytes of run's Figures at one lever level (level_ok)
    (D-4.5: a slider and a job give these bytes). tables are the live store's mapped
    tables (None: the release tables are read and checked). Raise ValueError for an
    unknown lever, a level that is not a point of it (level_ok) or a lever the run
    lacks, and runs.ReproduceError for a run that cannot be read back from its atoms.
    roots are extra input roots the caller vouches for (runs.load_atoms_run)."""
    _checked_level(load_levers(levers_file), lever_id, level)
    a = runs.load_atoms_run(run, data, tables, roots)
    return _dumps(_point_body(a, lever_id, level, synthetic, levers_file))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def grid(
    run: Path,
    lever_id: str,
    *,
    data: Path | None = None,
    synthetic: bool = False,
    levers_file: Path = LEVERS_FILE,
) -> Path:
    """Return <run>/levers/<lever>.json, every level of one lever (in level order),
    each point the bytes evaluate_point gives. A cached entry is read when its
    run_hash, lock_sha, levers file sha and synthetic stamp match the run's; any other
    entry is purged and rebuilt (written whole, atomically)."""
    lever = _checked_level(
        load_levers(levers_file), lever_id, load_levers(levers_file)[lever_id].default
    )
    manifest = json.loads((Path(run) / "manifest.json").read_text(encoding="utf-8"))
    key = {
        "run_hash": manifest.get("run_hash"),
        "lock_sha": manifest.get("lock_sha"),
        "levers_sha": _sha(levers_file),
    }
    path = Path(run) / GRID_DIR / f"{lever_id}.json"
    try:
        have = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = None
    if (
        isinstance(have, dict)
        and all(have.get(k) == v for k, v in key.items())
        and bool(have.get("synthetic", False)) == synthetic
        and [p.get("level") for p in have.get("points", [])] == list(lever.levels)
    ):
        return path
    points = [
        json.loads(
            evaluate_point(
                run, lever_id, level, data=data, synthetic=synthetic,
                levers_file=levers_file,
            )
        )
        for level in lever.levels
    ]  # fmt: skip
    entry: dict[str, Any] = {
        "schema": GRID_SCHEMA,
        **key,
        "lever": lever_id,
        "label": lever.label,
        "unit": lever.unit,
        "source": lever.source,
        "default": lever.default,
        "points": points,
    }
    if synthetic:
        entry["synthetic"] = True
    path.parent.mkdir(exist_ok=True)
    io.atomic_write(path, _dumps(entry))
    return path


def point_file(run: Path, lever_id: str, level: float) -> Path:
    """Return where the point of one lever level is saved under run (the level as the
    repr of a float, e.g. levers/points/fee_multiplier/2.0.json)."""
    return Path(run) / POINTS_DIR / lever_id / f"{float(level) + 0.0!r}.json"


def _key(run: Path, levers_file: Path, synthetic: bool) -> dict[str, Any]:
    """What a saved point or refusal was made from: the run, its data.lock, the
    levers file and the synthetic stamp (checker A1, like a grid's key)."""
    manifest = json.loads((Path(run) / "manifest.json").read_text(encoding="utf-8"))
    return {
        "run_hash": manifest.get("run_hash"),
        "lock_sha": manifest.get("lock_sha"),
        "levers_sha": _sha(levers_file),
        "synthetic": bool(synthetic),
    }


def _fresh(body: Mapping[str, Any], key: Mapping[str, Any]) -> bool:
    return all(
        (bool(body.get(k, False)) if k == "synthetic" else body.get(k)) == v
        for k, v in key.items()
    )


def saved_point(
    run: Path,
    lever_id: str,
    level: float,
    *,
    synthetic: bool = False,
    levers_file: Path = LEVERS_FILE,
    key: Mapping[str, Any] | None = None,
) -> bytes | None:
    """The saved bytes of one point when they were made from this run, its data.lock,
    this levers file and this synthetic stamp; None when the point is missing,
    unreadable or stale (checker A1: a stale point is never served)."""
    want = key if key is not None else _key(run, levers_file, synthetic)
    try:
        body = point_file(run, lever_id, level).read_bytes()
        have = json.loads(body)
        fresh = _fresh(have, want) and have.get("schema") == POINT_SCHEMA
        return body if fresh else None
    except (OSError, ValueError, AttributeError):
        return None


def saved_refusal(
    run: Path,
    lever_id: str,
    *,
    synthetic: bool = False,
    levers_file: Path = LEVERS_FILE,
) -> str | None:
    """The reason the bake recorded for refusing lever_id on this run (a lever the
    run lacks, e.g. r_dev with no developer parking terms), when the record was made
    from this run, its data.lock, this levers file and this synthetic stamp; None
    otherwise. A slider then answers the refusal without a live evaluate."""
    return _refused_of(run, _key(run, levers_file, synthetic)).get(lever_id)


def _refused_of(run: Path, key: Mapping[str, Any]) -> dict[str, str]:
    path = Path(run) / POINTS_DIR / REFUSED_FILE
    try:
        have = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(have, dict) or not _fresh(have, key):
        return {}
    refused = have.get("refused")
    return dict(refused) if isinstance(refused, dict) else {}


def bake(
    run: Path,
    *,
    data: Path | None = None,
    tables: Mapping[str, pa.Table] | None = None,
    synthetic: bool = False,
    lever_ids: Sequence[str] = LEVER_IDS,
    levers_file: Path = LEVERS_FILE,
    roots: Sequence[Path] = (),
) -> dict[str, Any]:
    """Save every registered point of lever_ids under <run>/levers/points/ (each the
    bytes evaluate_point gives, written atomically) and return what was done: made
    and kept point counts, refused levers with the engine's reason (a lever the run
    lacks, e.g. r_dev without developer parking terms) and the wall seconds. A point
    saved from this run, data.lock, levers file and stamp is kept, any other is made
    again (checker A1); a refused lever is recorded with that key and not retried
    (checker A3); the atoms are loaded once, only when a point is missing. roots are
    extra input roots the caller vouches for (runs.load_atoms_run)."""
    table = load_levers(levers_file)
    for lever_id in lever_ids:
        if lever_id not in table:
            raise ValueError(
                f"unknown lever {lever_id!r}: one of {', '.join(LEVER_IDS)}"
            )
    start = time.perf_counter()
    made = kept = 0
    key = _key(run, levers_file, synthetic)
    known = _refused_of(run, key)
    refused: dict[str, str] = {k: v for k, v in known.items() if k in lever_ids}
    a: runs.AtomsRun | None = None
    for lever_id in lever_ids:
        lever = table[lever_id]
        for level in lever.levels:
            if lever_id in refused and level != lever.default:
                continue  # recorded: the run lacks this lever (checker A3)
            if saved_point(run, lever_id, level, key=key) is not None:
                kept += 1
                continue
            if a is None:
                a = runs.load_atoms_run(run, data, tables, roots)
            try:
                body = _dumps(_point_body(a, lever_id, level, synthetic, levers_file))
            except ValueError as exc:
                if not str(exc).startswith("refused:"):
                    raise
                refused[lever_id] = str(exc)
                continue  # the default level (the run itself) is still saved
            path = point_file(run, lever_id, level)
            path.parent.mkdir(parents=True, exist_ok=True)
            io.atomic_write(path, body)
            made += 1
    if {**known, **refused} != known:
        path = Path(run) / POINTS_DIR / REFUSED_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        io.atomic_write(path, _dumps({**key, "refused": {**known, **refused}}))
    return {
        "made": made,
        "kept": kept,
        "refused": refused,
        "wall_s": round(time.perf_counter() - start, 3),
    }
