"""This module runs the deterministic engine: scope through pro forma and the funnel.

It reads the parcels view for some counties once, computes today once, then each
scenario (rules file) under the bill, and writes options.parquet, funnel.json and
run.json into one run folder that appears whole or not at all. Session 04 made it;
Session 05 added the optional assumption set path (ruling R3). Session V02b reads the
counties through the county-first SQL (parcels_view.county_parcels_sql) and lets a
caller take the parcels table the run read (run_deterministic_with_parcels). Session
V03 writes the store's data.lock sha (lock_sha) into run.json, and a draft run.json
(b2p.retention) into the .tmp run folder before any data is read. Session V04 names the
run folder by its run_hash (b2p.runhash), with the store's lock sha read up front.
Session V09 writes each county's residential parcels and, per scenario, the approved
rules and those recorded but not simulated (A2-2) into run.json.
"""

import datetime as dt
import enum
import hashlib
import json
import logging
import math
import os
import shutil
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import __version__, numprint, retention, reuse, states
from b2p.assumptions import AssumptionSet, assumptions_hash, load_assumptions
from b2p.datalock import lock_sha_of
from b2p.download import REPO, data_dir
from b2p.eligibility import (
    OPTIONS,
    STATUSES,
    Eligibility,
    EligibilitySettings,
    Side,
    apply_scope,
    eligibility,
    existing_living_area,
    in_scope,
    missing_names,
    settings_for,
)
from b2p.envelope import LIMITS, EnvelopeSettings, Fit, fit
from b2p.funnel import OptionStages, funnel, funnel_by_option, stages_of
from b2p.io import atomic_write
from b2p.parcels_view import check_rents_view, county_parcels_sql, join_markers
from b2p.proforma import (
    CLIP_FLAGS,
    INSURANCE_SOURCE,
    ProForma,
    ProFormaSettings,
    proforma,
)
from b2p.rules import RulesFile, content_hash, load_rules, rules_hash, runnable_problems
from b2p.runhash import resolve_methods, run_hash, run_identity
from b2p.runnames import DEFAULT_SCENARIOS as DEFAULT_SCENARIOS
from b2p.scenario import (
    ADU_ARMS,
    UTILITY_ARMS,
    AduArm,
    Resolved,
    index_parcels,
    load_baseline,
    pro_forma_params,
    resolve,
)
from b2p.store import COUNTY_FIPS, connect

Array = npt.NDArray[Any]
log = logging.getLogger("b2p.pipeline")

RULES_DIR = REPO / "rules"
ASSUMPTIONS = REPO / "assumptions" / "fl-2026q3.yaml"
BASELINE = REPO / "assumptions" / "baseline-zoning.yaml"
LAYER_BASELINE = ("zoning-rules", "baseline-zoning.yaml")


def baseline_file() -> Path:
    """Return the zoning-rules layer's baseline-zoning.yaml under B2P_LAYERS_DIR when
    one is there (team lead 2026-11-07: the run child already gets that variable, so
    tests hand it a synthetic table this way), else the generated assumptions table.
    Run identity hashes the loaded table content either way."""
    from b2p.registry import layers_dir

    planted = layers_dir().joinpath(*LAYER_BASELINE)
    return planted if planted.is_file() else BASELINE


RUN_OPTIONS: tuple[str, ...] = OPTIONS[1:]  # keep has no numbers, so no rows
PARCEL_COLUMNS: tuple[str, ...] = (
    "co_no",
    "parcel_id",
    "county_fips",
    "place_geoid",
    "use_code",
    "zoning_class",
    "zoning_source",
    "zoning_code",
    "lot_sqft",
    "just_value",
    "living_area",
    "total_millage",
    "transit_dist_m",
    "transit_within_1mi",
    "rent_0br",
    "rent_1br",
    "rent_2br",
    "rent_3br",
    "rent_4br",
    "rent_premium_new_build",  # V12: county new-build premium from rents-acs
    "in_acsc",
    "acsc_name",
    "flood_zone",
    "sfha",
    "sldl",  # Session V07: House and Senate district, the geo cell of the atoms
    "sldu",
)
# Scenarios computed and written at once; numpy and Parquet encoding release the GIL.
SCENARIO_THREADS = 4
# One row group per file, so column statistics could prune nothing: not written.
# Float columns hold mostly distinct values: no dictionary attempt (measured faster).
PARQUET_OPTIONS: dict[str, Any] = {"compression": "zstd", "write_statistics": False}
SETTINGS_NOTE = "provisional default, user to review (S04); change in the UI settings"
# Pro forma lines written for each side; unsuffixed is under the bill, _today today.
_NUMBERS: tuple[str, ...] = (
    "parking_spaces",
    "cost_hard_soft",
    "cost_fees",
    "cost_parking",
    "cost_review",
    "insurance",
    "cost_total",
    "value",
    "residual",
    "threshold",
    "breakeven_cost_multiplier",
    "breakeven_rent_multiplier",
)
# <scenario>/options.parquet: under the bill, with the four today columns the brief
# names; the rest of today is the same for every scenario and is in today.parquet.
COLUMNS: tuple[str, ...] = (
    "co_no",
    "parcel_id",
    "option",
    "in_scope",
    "allowed_today",
    "allowed_under_bill",
    "status_today",
    "status_bill",
    "reason",
    "units_today",
    "units_bill",
    "fit_limit_bill",
    "computed",
    *_NUMBERS,
    "feasible_today",
    "feasible_under_bill",
    "clip_flag_cost",
    "clip_flag_rent",
    "teardown",
    "demolition_not_included",
    "proxy_flag",
    "missing",
    "causing_rules",
)
# today.parquet: every today column, rows in the same order as each options.parquet.
TODAY_COLUMNS: tuple[str, ...] = (
    "co_no",
    "parcel_id",
    "option",
    "allowed_today",
    "status_today",
    "reason_today",
    "units_today",
    "fit_limit_today",
    "computed_today",
    *(f"{name}_today" for name in _NUMBERS),
    "feasible_today",
    "clip_flag_cost_today",
    "clip_flag_rent_today",
    "teardown_today",
    "demolition_not_included_today",
    "proxy_flag",
    "missing_today",
)
_SCENARIO_TODAY = ("allowed_today", "status_today", "units_today", "feasible_today")
_FLOATS = frozenset({*_NUMBERS, *(f"{name}_today" for name in _NUMBERS)})
PARQUET_OPTIONS["use_dictionary"] = sorted({*COLUMNS, *TODAY_COLUMNS} - _FLOATS)


@dataclass(frozen=True)
class RunSettings:
    """Every value the UI settings panel may change for a run.

    None takes the settings from the run's assumption set (fl-2026q3.yaml), where
    every provisional default lives. baseline_overrides maps a zoning class to
    baseline keys and values (marked user set). The pro forma rent bedrooms, when
    set, also apply to eligibility.
    """

    eligibility: EligibilitySettings | None = None
    envelope: EnvelopeSettings | None = None
    proforma: ProFormaSettings | None = None
    baseline_overrides: Mapping[str, Mapping[str, bool | float | None]] = field(
        default_factory=dict
    )
    # V12 (D-1.40, FI-18): the value ADUs take today where the jurisdiction's ordinance
    # is unknown; a run setting (part of the hashed run identity), never a draws
    # dimension. "not_allowed" is the first arm.
    adu_arm: AduArm = ADU_ARMS[0]
    # V12 (team lead 2026-11-07, decision 2): values the code states with and without
    # public water/sewer; "served" (the headline) or "unserved". Hashed, not drawn.
    utility_arm: str = UTILITY_ARMS[0]

    def __post_init__(self) -> None:
        if self.adu_arm not in ADU_ARMS:
            raise ValueError(
                f"unknown ADU arm {self.adu_arm!r}; one of {list(ADU_ARMS)}"
            )
        if self.utility_arm not in UTILITY_ARMS:
            raise ValueError(
                f"unknown utility arm {self.utility_arm!r}; one of {list(UTILITY_ARMS)}"
            )

    def filled(self, s: AssumptionSet) -> "FilledSettings":
        """Return the settings with every None built from the assumption set."""
        return FilledSettings(
            eligibility=self.eligibility or EligibilitySettings.from_assumptions(s),
            envelope=self.envelope or EnvelopeSettings.from_assumptions(s),
            proforma=self.proforma or ProFormaSettings.from_assumptions(s),
            baseline_overrides=self.baseline_overrides,
            adu_arm=self.adu_arm,
            utility_arm=self.utility_arm,
        )


@dataclass(frozen=True)
class FilledSettings:
    """RunSettings with every value present, as one run uses them."""

    eligibility: EligibilitySettings
    envelope: EnvelopeSettings
    proforma: ProFormaSettings
    baseline_overrides: Mapping[str, Mapping[str, bool | float | None]]
    adu_arm: AduArm = ADU_ARMS[0]
    utility_arm: str = UTILITY_ARMS[0]


@dataclass(frozen=True)
class _SideResult:
    elig: dict[str, Eligibility]
    fits: dict[str, Fit]
    units: dict[str, Array]
    pf: dict[str, ProForma]


_TodayResult = tuple[_SideResult, dict[str, pa.Array], "_Clock"]


class _Clock:
    """Collects step timings in seconds and logs each one."""

    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self._start = time.perf_counter()

    def tick(self, step: str) -> None:
        now = time.perf_counter()
        self.timings[step] = round(now - self._start, 6)
        log.info("%s: %.3f s", step, now - self._start)
        self._start = now


def checked_counties(counties: Sequence[int]) -> list[int]:
    numbers = sorted({int(c) for c in counties})
    if not numbers or not all(n in COUNTY_FIPS for n in numbers):
        lo, hi = states.active().county_numbers
        raise ValueError(f"DOR county numbers run from {lo} to {hi}: {list(counties)}")
    return numbers


def read_parcels(data: Path | None, counties: Sequence[int]) -> pa.Table:
    """Return the parcels view rows of the counties, in a fixed order, as one chunk.

    Raise ValueError when a county has no parcels, FileNotFoundError without a store.
    """
    return read_parcels_and_lock(data, counties)[0]


def read_parcels_and_lock(
    data: Path | None,
    counties: Sequence[int],
    before_read: Callable[[Any], None] | None = None,
    con: Any = None,
) -> tuple[pa.Table, str | None]:
    """Return read_parcels' table and the lock sha of the same store file (None for
    a legacy store), read on one connection (Session V03). before_read, when given,
    is called with that connection just before the parcels are read (V04: the store
    files are listed and stamped there, no second connection). con is an open store
    connection the caller owns and closes (V04 merge gate: one open per run); None
    opens and closes one here."""
    numbers = checked_counties(counties)
    own = con is None
    if own:
        con = connect(data)
    try:
        lock_sha = lock_sha_of(con)
        views = {
            str(r[0])
            for r in con.sql(
                "SELECT view_name FROM duckdb_views() WHERE NOT internal"
            ).fetchall()
        }
        if "parcel_polygons" in views and "parcels" in views:
            # Session V02b: the county filter sits below every whole-store window and
            # aggregate, so the read costs these counties' rows, not the store's.
            views |= join_markers(con)  # V12: NULL zoning_code on an old store
            if "rents" in views:
                check_rents_view(
                    con
                )  # V12: a HUD-era store refuses, never a Binder error
            sql = county_parcels_sql(views, numbers, ", ".join(PARCEL_COLUMNS))
        else:  # no polygons: the stored view's own error, as before
            # Column names are constants here and county numbers are validated integers.
            sql = (
                f"SELECT {', '.join(PARCEL_COLUMNS)} FROM parcels "  # noqa: S608
                f"WHERE co_no IN ({', '.join(str(n) for n in numbers)}) ORDER BY ALL"
            )
        if before_read is not None:
            before_read(con)
        table = con.sql(sql).to_arrow_table().combine_chunks()
    finally:
        if own:
            con.close()
    present = set(table.column("co_no").to_pylist()) if table.num_rows else set()
    empty = [n for n in numbers if n not in present]
    if empty:
        raise ValueError(f"no parcels for county {empty} in the store")
    return table, lock_sha


def rules_path(name: str) -> Path:
    path = (
        Path(name) if name.endswith((".yaml", ".yml")) else RULES_DIR / f"{name}.yaml"
    )
    if not path.is_file():
        raise ValueError(f"no rules file for scenario {name!r} (looked at {path})")
    return path


def load_scenarios(names: Sequence[str]) -> list[RulesFile]:
    if not names:
        raise ValueError("no scenario to run")
    loaded: list[RulesFile] = []
    for name in names:
        rf = load_rules(rules_path(name))
        problems = runnable_problems(rf)
        if problems:
            raise ValueError(f"scenario {rf.id} is not runnable: {'; '.join(problems)}")
        if any(other.id == rf.id for other in loaded):
            raise ValueError(f"scenario {rf.id} is listed twice")
        loaded.append(rf)
    return loaded


def _run_side(
    resolved: Resolved,
    parcels: pa.Table,
    side: Side,
    params: Mapping[str, float],
    settings: FilledSettings,
    elig_cfg: EligibilitySettings,
    living: Array,
    clock: _Clock,
    prefix: str,
) -> _SideResult:
    elig = eligibility(resolved, parcels, side, elig_cfg)
    clock.tick(f"{prefix}eligibility")
    fields = resolved.today if side == "today" else resolved.bill
    env = settings.envelope
    fits = {o: fit(o, fields, parcels, params, env, living) for o in RUN_OPTIONS}
    units = {o: np.where(elig[o].eligible, fits[o].units, 0) for o in RUN_OPTIONS}
    clock.tick(f"{prefix}envelope")
    cfg = settings.proforma
    pf = {
        o: proforma(o, units[o], fields, parcels, params, side, cfg, living)
        for o in RUN_OPTIONS
    }
    clock.tick(f"{prefix}pro forma")
    return _SideResult(elig=elig, fits=fits, units=units, pf=pf)


def _differs(a: Array, b: Array) -> Array:
    if a.dtype == bool:
        return np.asarray(a != b)
    return np.asarray(~((a == b) | (np.isnan(a) & np.isnan(b))))


def _parcel_rules(resolved: Resolved, n: int) -> tuple[Array, list[str]]:
    """Return per parcel a code into texts: the ids of the rules that changed one of
    its field values ("" for none), one text per distinct pattern."""
    fields = [f for f in resolved.causing_rules if f in resolved.bill]
    bits = np.zeros(n, dtype=np.uint64)
    for i, name in enumerate(fields):
        hit = _differs(resolved.bill[name], resolved.today[name])
        bits |= hit.astype(np.uint64) << np.uint64(i)
    order: list[str] = []
    for name in fields:
        order += [r for r in resolved.causing_rules[name] if r not in order]
    values, inverse = np.unique(bits, return_inverse=True)
    texts: list[str] = []
    for value in values:
        ids = {
            r
            for i, f in enumerate(fields)
            if int(value) >> i & 1
            for r in resolved.causing_rules[f]
        }
        texts.append(", ".join(r for r in order if r in ids))
    return inverse.reshape(-1).astype(np.int32), texts


def _missing_column(bits: Array) -> pa.DictionaryArray:
    """Return the missing input names per row as text codes over distinct patterns."""
    values, inverse = np.unique(bits, return_inverse=True)
    texts = [", ".join(missing_names(int(value))) for value in values]
    codes = pa.array(inverse.reshape(-1).astype(np.int32))
    return pa.DictionaryArray.from_arrays(codes, pa.array(texts, pa.string()))


def _coded(values: Array, names: tuple[str, ...]) -> pa.DictionaryArray:
    """Return a dictionary array over names from text values or integer codes."""
    if values.dtype.kind in "iu":
        codes = values.astype(np.int32)
    else:
        codes = np.full(len(values), -1, dtype=np.int32)
        for i, name in enumerate(names):
            codes[values == name] = i
        if (codes < 0).any():
            raise ValueError(f"value outside {names}")
    return pa.DictionaryArray.from_arrays(pa.array(codes), pa.array(names, pa.string()))


# Column name per side: (today name, bill name) for values read from one side only.
_SIDE_NAMES: dict[str, tuple[str, str]] = {
    "allowed": ("allowed_today", "allowed_under_bill"),
    "status": ("status_today", "status_bill"),
    "reason": ("reason_today", "reason"),
    "units": ("units_today", "units_bill"),
    "fit_limit": ("fit_limit_today", "fit_limit_bill"),
    "computed": ("computed_today", "computed"),
    "feasible": ("feasible_today", "feasible_under_bill"),
    "clip_flag_cost": ("clip_flag_cost_today", "clip_flag_cost"),
    "clip_flag_rent": ("clip_flag_rent_today", "clip_flag_rent"),
    "missing": ("missing_today", "missing"),
    **{name: (f"{name}_today", name) for name in _NUMBERS},
}
_CODED: dict[str, tuple[str, ...]] = {
    "status": STATUSES,
    "fit_limit": LIMITS,
    "clip_flag_cost": CLIP_FLAGS,
    "clip_flag_rent": CLIP_FLAGS,
}


def _side_columns(side: _SideResult, bill: bool) -> dict[str, pa.Array]:
    """Return the columns read from one side, option after option, in parcel order."""
    parts: dict[str, list[Array]] = {key: [] for key in _SIDE_NAMES}
    for o in RUN_OPTIONS:
        e, pf = side.elig[o], side.pf[o]
        parts["allowed"].append(e.eligible)
        parts["status"].append(e.status)
        parts["reason"].append(e.reason)
        parts["units"].append(side.units[o].astype(np.int64))
        parts["fit_limit"].append(side.fits[o].limit)
        parts["computed"].append(pf.computed)
        parts["feasible"].append(pf.feasible)
        parts["clip_flag_cost"].append(pf.clip_flag_cost)
        parts["clip_flag_rent"].append(pf.clip_flag_rent)
        parts["missing"].append(e.missing_bits)
        for name in _NUMBERS:
            parts[name].append(np.asarray(getattr(pf, name), dtype=np.float64))
    out: dict[str, pa.Array] = {}
    for key, chunks in parts.items():
        joined = np.concatenate(chunks)
        if key in _CODED:
            array = _coded(joined, _CODED[key])
        elif key == "missing":
            array = _missing_column(joined)
        elif key == "reason":
            # Few distinct texts: a dictionary column encodes and writes fastest.
            array = pc.dictionary_encode(pa.array(joined, pa.string()))
        elif joined.dtype == object:
            array = pa.array(joined, pa.string())
        else:
            array = pa.array(joined)
        out[_SIDE_NAMES[key][int(bill)]] = array
    return out


def _keys(parcels: pa.Table) -> dict[str, pa.Array]:
    """Return co_no, parcel_id and option, option after option, in parcel order."""
    n, k = parcels.num_rows, len(RUN_OPTIONS)
    # Each parcel id appears once per option: a dictionary over the distinct parcel
    # ids. Two counties can share an id, and a dictionary holding the same value twice
    # makes the Parquet writer's bytes vary from run to run, so it is encoded first.
    ids = pc.dictionary_encode(parcels.column("parcel_id").chunk(0))
    codes = np.tile(ids.indices.to_numpy(zero_copy_only=False), k)
    return {
        "co_no": pa.concat_arrays([parcels.column("co_no").chunk(0)] * k),
        "parcel_id": pa.DictionaryArray.from_arrays(pa.array(codes), ids.dictionary),
        "option": _coded(np.repeat(np.arange(k, dtype=np.int32), n), RUN_OPTIONS),
    }


def _flags(side: _SideResult, name: str) -> pa.Array:
    return pa.array(np.concatenate([getattr(side.pf[o], name) for o in RUN_OPTIONS]))


def _today_table(
    keys: Mapping[str, pa.Array],
    today: _SideResult,
    today_columns: Mapping[str, pa.Array],
) -> pa.Table:
    """Return today's rows for today.parquet, in the order of every options.parquet."""
    arrays: dict[str, pa.Array] = {
        **keys,
        **today_columns,
        "teardown_today": _flags(today, "teardown"),
        "demolition_not_included_today": _flags(today, "demolition_not_included"),
        "proxy_flag": pa.array(
            np.concatenate([today.elig[o].proxy_flag for o in RUN_OPTIONS])
        ),
    }
    return pa.table({name: arrays[name] for name in TODAY_COLUMNS})


def _rules_column(
    changed: Array, rules: tuple[Array, list[str]], k: int
) -> pa.DictionaryArray:
    """Return the causing rules per row: the parcel's rules where the option changed."""
    codes, texts = rules
    # Reuse the "" that _parcel_rules gives parcels with no changed field: a
    # dictionary holding "" twice makes pyarrow write 4 uninitialized bytes into the
    # dictionary page, so the file bytes vary and b2p reproduce can fail.
    if "" in texts:
        empty = texts.index("")
    else:
        texts, empty = [*texts, ""], len(texts)
    codes = np.where(changed, np.tile(codes, k), empty).astype(np.int32)
    return pa.DictionaryArray.from_arrays(pa.array(codes), pa.array(texts, pa.string()))


def _options_table(
    keys: Mapping[str, pa.Array],
    scope: Array,
    today: _SideResult,
    today_columns: Mapping[str, pa.Array],
    bill: _SideResult,
    rules: tuple[Array, list[str]],
) -> pa.Table:
    """Return one row per parcel and option (option after option, parcel order).

    today_columns are _side_columns(today, False), built once for every scenario.
    """
    k = len(RUN_OPTIONS)
    changed = []
    for o in RUN_OPTIONS:
        pt, pb = today.pf[o], bill.pf[o]
        changed.append(
            (today.elig[o].status != bill.elig[o].status)
            | (today.units[o] != bill.units[o])
            | (pt.feasible != pb.feasible)
            | (pt.cost_total != pb.cost_total)
            | (pt.value != pb.value)
        )
    arrays: dict[str, pa.Array] = {
        **keys,
        "in_scope": pa.array(np.tile(scope, k)),
        "teardown": _flags(bill, "teardown"),
        "demolition_not_included": _flags(bill, "demolition_not_included"),
        "proxy_flag": pa.array(
            np.concatenate([bill.elig[o].proxy_flag for o in RUN_OPTIONS])
        ),
        "causing_rules": _rules_column(np.concatenate(changed), rules, k),
        **{name: today_columns[name] for name in _SCENARIO_TODAY},
        **_side_columns(bill, True),
    }
    return pa.table({name: arrays[name] for name in COLUMNS})


def _stages(side: _SideResult) -> dict[str, OptionStages]:
    return {
        o: stages_of(side.elig[o], side.units[o], side.pf[o].feasible)
        for o in RUN_OPTIONS
    }


def _funnel_json(scope: Array, today: _SideResult, bill: _SideResult) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, side in (("bill", bill), ("today", today)):
        stages = _stages(side)
        out[name] = {
            "all": [s.model_dump() for s in funnel(stages, scope)],
            "by_option": {
                o: [s.model_dump() for s in f]
                for o, f in funnel_by_option(stages, scope).items()
            },
        }
    return out


def _write_funnel(path: Path, content: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(content, indent=2) + "\n")


def _write_scenario(
    folder: Path, table: pa.Table, content: dict[str, Any]
) -> dict[str, str]:
    """Write one scenario's files and return their SHA-256 by file name."""
    pq.write_table(table, folder / "options.parquet", **PARQUET_OPTIONS)
    _write_funnel(folder / "funnel.json", content)
    names = ("options.parquet", "funnel.json")
    return {name: _sha256(folder / name) for name in names}


def _feasible_ties(
    ties: numprint.Ties,
    scenario: str,
    side: str,
    side_result: _SideResult,
    co_no: Array,
    parcel_id: pa.Array,
) -> None:
    """Add the parcels of each option whose feasible flag is within the near-tie
    window of residual = threshold (V04 ARCH-5)."""
    for o in RUN_OPTIONS:
        pf = side_result.pf[o]
        m = numprint.feasible_margins(
            pf.residual, pf.threshold, pf.value, ties.window, mask=pf.computed
        )
        numprint.add_feasible_ties(ties, scenario, side, co_no, parcel_id, o, m)


def _store_print(snap: Mapping[str, Any], root: Path) -> tuple[str | None, str | None]:
    """Return (store fingerprint, stamp) of the files listed before the read, or
    (None, None) when they could not be listed or a write landed meanwhile. A digest
    an earlier run hashed under the same stamp is taken from data/.store-digest."""
    files, before = snap.get("files"), snap.get("stamp")
    if not files or before is None:
        return None, None
    digest = reuse.cached_digest(root, before)
    fresh = digest is None
    if fresh:
        digest = reuse.files_digest(files, threads=2)
    if digest is None or reuse.store_stamp(files) != before:
        return None, None
    if fresh:
        reuse.remember_digest(root, before, digest)
    return digest, before


def _write_today(folder: Path, table: pa.Table) -> dict[str, str]:
    """Write today.parquet and return its SHA-256 by file name."""
    pq.write_table(table, folder / "today.parquet", **PARQUET_OPTIONS)
    return {"today.parquet": _sha256(folder / "today.parquet")}


def _residential(
    side: _SideResult, co_no: Array, numbers: Sequence[int]
) -> dict[str, int]:
    """Return {county number as text: residential parcels} (V09): parcels whose use
    code is a base of any housing option (base_use_codes_* of the assumption set). The
    base depends on the use code and living area only, never on a rule, so today's
    eligibility gives it for every scenario. One bincount, O(parcels)."""
    base = np.zeros(len(co_no), dtype=bool)
    for o in RUN_OPTIONS:
        base |= np.asarray(side.elig[o].base, dtype=bool)
    counts = np.bincount(co_no[base], minlength=max(numbers, default=0) + 1)
    return {str(n): int(counts[n]) for n in numbers}


def _rules_simulated(rf: RulesFile, resolved: Resolved) -> dict[str, Any]:
    """Return the approved rule ids and those recorded but not simulated (A2-2).

    A rule is not simulated when its field is not a field the engine reads (outside
    the registry, Resolved.unknown_fields, or a registry field resolve() has no
    array for) or when it has no value (a lookup table rule, Resolved.lookup_rules).
    """
    approved = [r for r in rf.rules if r.status in ("approved", "edited")]
    lookups = set(resolved.lookup_rules)
    unknown = set(resolved.unknown_fields)
    recorded = [
        {"id": r.id, "field": r.field, "clause": r.citation.clause}
        for r in approved
        if r.id in lookups or r.field in unknown or r.field not in resolved.bill
    ]
    return {"approved": [r.id for r in approved], "not_simulated": recorded}


def _scenario_info(rf: RulesFile, resolved: Resolved) -> dict[str, Any]:
    return {
        "id": rf.id,
        "version": rf.version,
        "hash": rules_hash(rf),
        "title": rf.title,
        "scope": rf.scope.model_dump(mode="json"),
        "unknown_fields": resolved.unknown_fields,
        "lookup_rules": resolved.lookup_rules,
        "unknown_classes": resolved.unknown_classes,
        "rules_simulated": _rules_simulated(rf, resolved),
        # A1-2 (Session V09): who wrote the rules and the provider host and model
        # id a compiled draft came from; never a key.
        "provider": {
            "authoring": rf.source.authoring,
            "host": rf.source.provider_host,
            "model": rf.source.provider_model,
        },
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _column_bytes(column: pa.ChunkedArray) -> list[Any]:
    """Return the logical content of a column as canonical bytes.

    Only values count: bytes under null slots, buffer padding, slice offsets and
    chunk boundaries (which DuckDB leaves uninitialised or varying) never do.
    """
    arr = column.combine_chunks() if column.num_chunks != 1 else column.chunk(0)
    kind = arr.type
    valid = np.packbits(pc.is_valid(arr).to_numpy(zero_copy_only=False))
    parts: list[Any] = [str(kind).encode(), len(arr).to_bytes(8, "little"), valid]
    if pa.types.is_boolean(kind):
        filled = pc.fill_null(arr, False).to_numpy(zero_copy_only=False)
        parts.append(np.packbits(filled))
    elif pa.types.is_integer(kind) or pa.types.is_floating(kind):
        filled = pc.fill_null(arr, pa.scalar(0, kind))
        parts.append(np.ascontiguousarray(filled.to_numpy(zero_copy_only=False)))
    elif pa.types.is_string(kind) or pa.types.is_large_string(kind):
        filled = pc.fill_null(arr, "")
        lengths = pc.binary_length(filled).to_numpy(zero_copy_only=False)
        offsets = np.frombuffer(
            filled.buffers()[1],
            dtype=np.int64 if pa.types.is_large_string(kind) else np.int32,
            count=len(filled) + 1,
            offset=filled.offset * (8 if pa.types.is_large_string(kind) else 4),
        )
        data = filled.buffers()[2]
        body = b"" if data is None else data[offsets[0] : offsets[-1]]
        parts += [lengths.astype("<i8"), body]
    else:  # a type the parcels view does not have: slow but canonical
        parts.append(repr(arr.to_pylist()).encode())
    return parts


def table_hash(table: pa.Table) -> str:
    """SHA-256 of the table's column names, types and values, never of its buffers."""
    digest = hashlib.sha256()
    for name, column in zip(table.column_names, table.columns, strict=True):
        for part in [name.encode(), *_column_bytes(column)]:
            view = memoryview(part)  # hashed in place, no copy
            digest.update(view.nbytes.to_bytes(8, "little"))
            digest.update(view)
    return digest.hexdigest()


def _git_dir(repo: Path) -> Path | None:
    dot = repo / ".git"
    if dot.is_file():  # a worktree: "gitdir: <path>"
        text = dot.read_text(encoding="utf-8").strip()
        return (repo / text.removeprefix("gitdir:").strip()).resolve()
    return dot if dot.is_dir() else None


def git_commit(repo: Path = REPO) -> str | None:
    """Return the checked-out commit, read from the .git files; None when unknown.

    No git process: forking after pyarrow and DuckDB started threads can crash the
    child on macOS, and reading two small files is faster.
    """
    try:
        git = _git_dir(repo)
        if git is None:
            return None
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head or None
        ref = head.removeprefix("ref:").strip()
        common = git
        if (git / "commondir").is_file():
            shared = (git / "commondir").read_text(encoding="utf-8").strip()
            common = (git / shared).resolve()
        for folder in (git, common):
            if (folder / ref).is_file():
                return (folder / ref).read_text(encoding="utf-8").strip() or None
        packed = common / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                sha, _, name = line.partition(" ")
                if name == ref:
                    return sha
    except OSError:
        return None
    return None


def _plain(value: Any) -> Any:
    """Return value as JSON-safe data: mappings to dicts, inf and NaN to text."""
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def _settings_json(settings: FilledSettings) -> dict[str, Any]:
    return {
        "note": SETTINGS_NOTE,
        "eligibility": _plain(asdict(settings.eligibility)),
        "envelope": _plain(asdict(settings.envelope)),
        "proforma": _plain(asdict(settings.proforma)),
        "baseline_overrides": _plain(settings.baseline_overrides),
        "adu_arm": settings.adu_arm,
        "utility_arm": settings.utility_arm,
    }


def shown_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO))
    except ValueError:
        return str(path)


class _Lock(enum.Enum):
    UNREAD = 0  # the store's lock sha was not read by the caller


REBUILT = (
    "the store was rebuilt from another data generation during the run; run it again"
)


def run_deterministic(
    counties: list[int],
    scenarios: list[str],
    out: Path,
    data: Path | None = None,
    settings: RunSettings | None = None,
    assumptions: Path | None = None,
) -> Path:
    """Run every scenario on the counties' parcels and return the new run folder."""
    return run_deterministic_with_parcels(
        counties, scenarios, out, data, settings, assumptions
    )[0]


def run_deterministic_with_parcels(
    counties: list[int],
    scenarios: list[str],
    out: Path,
    data: Path | None = None,
    settings: RunSettings | None = None,
    assumptions: Path | None = None,
    draft: bool = True,
    store_lock: str | None | _Lock = _Lock.UNREAD,
    nonce: str | None = None,
    con: Any = None,
) -> tuple[Path, pa.Table]:
    """Run as run_deterministic; also return the parcels table the run read once.

    A caller that needs the same rows (the histograms) passes the table on instead of
    reading the store again (Session V02b).

    Writes <out>/<run_id>/<scenario>/options.parquet and funnel.json, and run.json.
    assumptions is the assumption set file (default ASSUMPTIONS, fl-2026q3.yaml).
    Raise ValueError for an unknown or unrunnable scenario, or a county without data.
    The run folder is built in <out>/.tmp-<run_id>-<nonce>, whose run.json is the run's
    draft
    (b2p.retention) until the final run.json replaces it; draft=False skips the draft
    for a run nested inside another run's .tmp folder (a simulation's chunks).
    The folder name is the run_hash (V04); store_lock is the store's lock sha when the
    caller already read it (else it is read here, before naming the run). A store
    whose lock sha differs when the parcels are read is refused.
    V04 FA2': an existing <out>/<run_id> is verified (b2p.reuse) and returned with
    the parcels read for the check; the run builds in .tmp-<run_id>-<nonce> (nonce
    default: a fresh uuid4 hex) and never replaces a folder when it publishes.
    con is an open store connection the caller owns (a simulation passes its own);
    None opens one here for the lock sha and the parcels and closes it after the read
    (V04 merge gate: each extra store open cost about 6 ms).
    """
    started = dt.datetime.now(dt.UTC)
    clock = _Clock()
    total = time.perf_counter()
    nonce = reuse.check_nonce(nonce)
    numbers = checked_counties(counties)
    loaded = load_scenarios(scenarios)
    assumptions_path = ASSUMPTIONS if assumptions is None else assumptions
    assumption_set = load_assumptions(assumptions_path)
    params = pro_forma_params(assumption_set)
    cfg = (settings or RunSettings()).filled(assumption_set)
    baseline_path = baseline_file()
    baseline = load_baseline(baseline_path)
    if cfg.baseline_overrides:
        baseline = baseline.with_overrides(cfg.baseline_overrides)
    clock.tick("load inputs")
    root = (data or data_dir()).resolve()
    inputs = {
        "counties": numbers,
        "assumptions": assumptions_hash(assumption_set),
        "baseline": content_hash(baseline.model_dump(mode="json")),
        "scenarios": [rules_hash(rf) for rf in loaded],
        "settings": _settings_json(cfg),
    }
    methods = resolve_methods(assumption_set)
    # One store connection names the run (lock sha) and reads the parcels; it is
    # closed after the read unless the caller owns it (V04 merge gate).
    shared = con
    con = connect(root) if shared is None else shared
    try:
        lock_up = lock_sha_of(con) if store_lock is _Lock.UNREAD else store_lock
        identity = run_identity(inputs, lock_up, methods)
        run_id = run_hash(identity)
        final = out / run_id
        if os.path.lexists(final):  # V04 FA2': the same inputs are the same run
            parcels, lock_sha = read_parcels_and_lock(root, numbers, con=con)
            if lock_sha != lock_up:
                raise ValueError(REBUILT)
            now: dict[tuple[str, str | None], str] = {
                ("parcels", None): table_hash(parcels)
            }
            reuse.verify_run_folder(final, run_id, root, store=now)
            log.info("run %s reused: %s", run_id, final)
            return final, parcels
        out.mkdir(parents=True, exist_ok=True)
        scratch = reuse.scratch_path(out, run_id, nonce)
        # Raises if another run holds this name; then nothing is removed. With draft,
        # the mkdir and the draft (one small file pinning the data generation while
        # the run reads it) are made under the generation lock held shared (review
        # round 5, BUG-1); a nested chunk run (draft=False) lives inside another run's
        # .tmp folder, which no gc lists, so it takes no lock.
        start_sha = retention.start_run(scratch, root, draft=draft, run_id=run_id)
        try:
            # V04: the store files are listed and stamped just before the read; their
            # content is hashed later in the main thread's wait and kept only if the
            # stamp is the same after the hash (no write in between), else a later reuse
            # check reads the store itself (b2p.reuse.verify_run_folder).
            snap: dict[str, Any] = {}

            def stamp(con: Any) -> None:
                files = reuse.store_files(con, root)
                snap["files"] = files
                snap["stamp"] = None if files is None else reuse.store_stamp(files)

            parcels, lock_sha = read_parcels_and_lock(root, numbers, stamp, con=con)
            if draft:
                retention.note_store_lock(scratch, start_sha, lock_sha, run_id=run_id)
            if lock_sha != lock_up:
                raise ValueError(REBUILT)
        except BaseException:
            shutil.rmtree(scratch, ignore_errors=True)
            raise
    finally:
        if shared is None:
            con.close()
    clock.tick("read parcels")

    def elig_settings(rf: RulesFile | None) -> EligibilitySettings:
        made = settings_for(rf, params, cfg.eligibility)
        if cfg.proforma.rent_bedrooms:
            rooms = {**(made.rent_bedrooms or {}), **cfg.proforma.rent_bedrooms}
            made = replace(made, rent_bedrooms=rooms)
        return made

    def today_side() -> _TodayResult:
        """Compute today once, in a worker thread beside the scenarios' bill sides."""
        own = _Clock()
        resolved_today = resolve(
            None, baseline, parcels, cfg.adu_arm, index, cfg.utility_arm
        )
        own.tick("today: resolve")
        side = _run_side(
            resolved_today,
            parcels,
            "today",
            params,
            cfg,
            base_cfg,
            living,
            own,
            "today: ",
        )
        columns = _side_columns(side, False)
        # V04 near ties off the critical path: the side worker (review round 1).
        side_jobs.append(
            aside.submit(
                _feasible_ties, ties, "today", "today", side, co_no, parcel_ids
            )
        )
        own.tick("today: columns")
        return side, columns, own

    outputs: dict[str, dict[str, str]] = {}
    scenario_info: list[dict[str, Any]] = []
    prints: dict[str, Any] = {}  # a scenario table's print is a Future until joined
    ties = numprint.Ties()
    co_no = np.asarray(parcels.column("co_no").to_numpy(), dtype=np.int64)
    parcel_ids = parcels.column("parcel_id").combine_chunks()
    # V04 ARCH-5 bookkeeping (feasible near ties, table fingerprints) runs on one side
    # worker beside the scenario threads, so it never lengthens a scenario's path;
    # every job is joined before run.json is written (review round 1 speed-up).
    aside = ThreadPoolExecutor(max_workers=1, thread_name_prefix="b2p-numprint")
    side_jobs: list[Future[Any]] = []

    def one_scenario(
        rf: RulesFile,
        today_job: "Future[tuple[_SideResult, dict[str, pa.Array], _Clock]]",
    ) -> tuple[dict[str, Any], dict[str, str], dict[str, Any], _Clock]:
        """Compute and write one scenario in a worker thread with its own clock; the
        options table's fingerprint comes back as a side-worker future."""
        own = _Clock()
        p = f"{rf.id}: "
        resolved = resolve(rf, baseline, parcels, cfg.adu_arm, index, cfg.utility_arm)
        scope = in_scope(rf, parcels)
        resolved = apply_scope(resolved, scope)
        own.tick(f"{p}resolve and scope")
        rf_cfg = elig_settings(rf)
        bill = _run_side(resolved, parcels, "bill", params, cfg, rf_cfg, living, own, p)
        side_jobs.append(
            aside.submit(_feasible_ties, ties, rf.id, "bill", bill, co_no, parcel_ids)
        )
        rules = _parcel_rules(resolved, parcels.num_rows)
        today, today_columns, _ = today_job.result()
        own.tick(f"{p}wait for today")
        table = _options_table(keys, scope, today, today_columns, bill, rules)
        content = {"scenario": rf.id, **_funnel_json(scope, today, bill)}
        own.tick(f"{p}funnel and table")
        table_fp = aside.submit(numprint.table_print, table)  # beside the write
        folder = scratch / rf.id
        folder.mkdir()
        hashes = _write_scenario(folder, table, content)
        own.tick(f"{p}write")
        fp = {
            f"{rf.id}/options.parquet": table_fp,
            f"{rf.id}/funnel.json": numprint.json_print(content),
        }
        own.tick(f"{p}fingerprint")
        return _scenario_info(rf, resolved), hashes, fp, own

    try:
        # Today depends only on the baseline (no rule, no exemption), so it runs once.
        base_cfg = elig_settings(None)
        living = existing_living_area(parcels, base_cfg)
        # V12: each parcel's jurisdiction and class, once for today and every scenario.
        index = index_parcels(baseline, parcels)
        keys = _keys(parcels)
        # Today and the scenarios run in threads: numpy, Arrow compute and Parquet
        # encoding release the GIL. Today is submitted first, so it never waits on a
        # scenario that waits on it.
        with aside, ThreadPoolExecutor(max_workers=SCENARIO_THREADS + 1) as pool:
            today_job = pool.submit(today_side)
            jobs = [pool.submit(one_scenario, rf, today_job) for rf in loaded]
            # The main thread would only wait here: hash the parcels meanwhile.
            parcels_hash = table_hash(parcels)
            store_print, store_stamp = _store_print(snap, root)
            today, today_columns, own_today = today_job.result()
            today_table = _today_table(keys, today, today_columns)
            outputs["today"] = _write_today(scratch, today_table)
            prints["today.parquet"] = numprint.table_print(today_table)
            clock.timings.update(own_today.timings)
            clock.timings["today"] = round(sum(own_today.timings.values()), 6)
            clock.tick("today: table and write (main thread)")
            for rf, job in zip(loaded, jobs, strict=True):
                info, outputs[rf.id], fp, own = job.result()
                prints.update(fp)
                scenario_info.append(info)
                clock.timings.update(own.timings)
            for job in side_jobs:  # every near tie is in before ties.records()
                job.result()
            for name, value in prints.items():
                if isinstance(value, Future):
                    prints[name] = value.result()
        clock.tick("scenarios (threads, wall)")
        clock.timings["total"] = round(time.perf_counter() - total, 6)
        manifest = {
            "run_id": run_id,
            "run_hash": run_id,
            "tree_hash": identity["tree_hash"],
            "methods": identity["methods"],
            "kind": "deterministic",
            "engine_version": __version__,
            "git_commit": git_commit(),
            "started_utc": started.isoformat(),
            "counties": numbers,
            "county_fips": [COUNTY_FIPS[n] for n in numbers],
            "assumptions": {
                "id": assumption_set.id,
                "version": assumption_set.version,
                "hash": inputs["assumptions"],
                "path": shown_path(assumptions_path),
            },
            "baseline": {
                "id": baseline.id,
                "version": baseline.version,
                "hash": inputs["baseline"],
                "path": shown_path(baseline_path),
            },
            "scenarios": scenario_info,
            "residential_parcels": _residential(today, co_no, numbers),
            "parcels": {
                "rows": parcels.num_rows,
                "hash": parcels_hash,
                "store": str(root / "b2p.duckdb"),
            },
            "lock_sha": lock_sha,
            "options": list(RUN_OPTIONS),
            "rent_columns": {o: today.pf[o].rent_column for o in RUN_OPTIONS},
            "insurance_source": INSURANCE_SOURCE,
            "columns_note": (
                "unsuffixed numbers are under the bill, _today is today; "
                "today.parquet holds every today column, row for row with each "
                "<scenario>/options.parquet"
            ),
            "settings": inputs["settings"],
            "outputs": outputs,
            # V04 ARCH-5: numeric fingerprint, near ties (feasible step) and the
            # store digest the reuse check compares first (None: store changed
            # during the read, or a view reads files this cannot list).
            "fingerprint": numprint.fingerprint(prints),
            "near_ties": ties.records(),
            "near_ties_window_rel": ties.window,
            "store_fingerprint": store_print,
            "store_stamp": store_stamp,
            "timings_s": clock.timings,
        }
        (scratch / "run.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        # The final run.json replaced the draft. The rename runs under the generation
        # lock held shared (BUG-1), except for a nested chunk run (draft=False). An
        # identical run that published first is verified and returned (V04 FA2').
        reuse.publish_or_reuse(
            scratch,
            final,
            run_id,
            root,
            lock_data=root if draft else None,
            drop_draft=False,
            store={("parcels", None): parcels_hash},
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    log.info("run %s written to %s", run_id, final)
    return final, parcels
