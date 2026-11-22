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
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa  # type: ignore[import-untyped]

from b2p import figure, io, runs
from b2p.hazard import Overrides
from b2p.manifests import CountyResult, StateResult
from b2p.outcome_draws import outcome_draws_of, outcome_table
from b2p.rules import read_yaml

LEVERS_FILE = Path(__file__).resolve().parents[2] / "assumptions" / "levers.yaml"
LEVER_IDS = ("cost_scale", "fee_multiplier", "rent_scale", "r_dev", "beta_quantile")
GRID_DIR = "levers"
POINT_SCHEMA = "b2p.lever_point/1"
GRID_SCHEMA = "b2p.lever_grid/1"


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


def _checked_level(table: Mapping[str, Lever], lever_id: str, level: float) -> Lever:
    lever = table.get(lever_id)
    if lever is None:
        raise ValueError(f"unknown lever {lever_id!r}: one of {', '.join(LEVER_IDS)}")
    if float(level) not in lever.levels:
        raise ValueError(
            f"{level} is not a registered level of {lever_id} "
            f"({', '.join(str(x) for x in lever.levels)})"
        )
    return lever


def _point_body(
    a: runs.AtomsRun,
    lever_id: str,
    level: float,
    synthetic: bool,
    levers_file: Path = LEVERS_FILE,
) -> dict[str, Any]:
    lever = load_levers(levers_file)[lever_id]
    r = runs.remade(a, point_of(lever_id, float(level), lever.default))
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
    answers = figure.answers(
        a.m, state, county, draws, figure.meaningful_effect(figure.PROTOCOL)
    )
    body: dict[str, Any] = {
        "schema": POINT_SCHEMA,
        "run_hash": a.m.run_hash,
        "lock_sha": a.m.lock_sha,
        "lever": lever_id,
        "level": float(level),
        "answers": json.loads(answers.model_dump_json()),
        # the ADU class is published apart from the Figures (D-1.41): the point
        # carries its rows too, as the run's adu.json holds them
        "adu": json.loads(runs.canonical_bytes(files[runs.ADU_FILE])),
    }
    if synthetic:
        body["synthetic"] = True
    return body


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
) -> bytes:
    """Return the canonical JSON bytes of run's Figures at one registered lever level
    (D-4.5: a slider and a job give these bytes). tables are the live store's mapped
    tables (None: the release tables are read and checked). Raise ValueError for an
    unknown lever, an unregistered level or a lever the run lacks, and
    runs.ReproduceError for a run that cannot be read back from its atoms."""
    _checked_level(load_levers(levers_file), lever_id, level)
    a = runs.load_atoms_run(run, data, tables)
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
