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
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import pyarrow as pa  # type: ignore[import-untyped]
import pyarrow.compute as pc  # type: ignore[import-untyped]
import pyarrow.parquet as pq  # type: ignore[import-untyped]

from b2p import __version__, layerset, numprint, retention, reuse, setaside, states
from b2p import insurance as insurance_mod
from b2p.assumptions import AssumptionSet, assumptions_hash, load_assumptions
from b2p.datalock import lock_sha_of
from b2p.download import REPO, data_dir
from b2p.eligibility import (
    OPTIONS,
    PREMIUM_COLUMN,
    RENT_COLUMNS,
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
from b2p.envelope import (
    KNOWN_LIMITS,
    LIMITS,
    PARKING_BASIS,
    SETBACK_BASIS,
    EnvelopeSettings,
    Fit,
    cannot_bind,
    fit,
)
from b2p.fees import FeeContext, fee_context, only_counties, read_fee_rows
from b2p.fields import NOT_READ
from b2p.funnel import OptionStages, funnel, funnel_by_option, stages_of
from b2p.hardcost import hard_cost_report, per_parcel, read_hard_cost
from b2p.insurance import InsuranceTerms
from b2p.io import atomic_write
from b2p.options import BPS_CLASSES, BUILD_OPTIONS, spec
from b2p.parcels_view import check_rents_view, county_parcels_sql, join_markers
from b2p.proforma import (
    CARRY_FORMULA,
    CARRY_SOURCE,
    CLIP_FLAGS,
    ETR_NOT_FOUND,
    FOR_SALE_FALLBACK,
    LOAN_CAP_SOURCE,
    LOAN_FORMULA,
    SALE_RATIO_NOT_FOUND,
    VALUATIONS,
    ForSale,
    ProForma,
    ProFormaSettings,
    deed_stamp_rates,
    finance_terms,
    proforma,
)
from b2p.rdev import RDev, of_rules
from b2p.reftables import REFERENCE_ARMS, references_for
from b2p.rules import (
    RulesFile,
    content_hash,
    effective_county_area,
    load_rules,
    rules_hash,
    runnable_problems,
)
from b2p.runhash import resolve_methods, run_hash, run_identity
from b2p.runnames import DEFAULT_SCENARIOS as DEFAULT_SCENARIOS
from b2p.sales import (
    PRICE_BASIS,
    ParcelSales,
    SalesStats,
    read_sales_stats,
    ref_sqft_for,
)
from b2p.sales import per_parcel as sales_per_parcel
from b2p.scenario import (
    ADU_ARMS,
    ADU_STATUSES,
    CITATION,
    RULE_PARCEL_COLUMNS,
    SOURCE_KINDS,
    UNLISTED_PLACE,
    UTILITY_ARMS,
    AduArm,
    Resolved,
    index_parcels,
    load_baseline,
    pick_summary,
    pro_forma_params,
    resolve,
    rule_parcel_columns,
    setting_values,
)
from b2p.setaside import SetAside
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
    "lot_width_ft",  # V11e: the lot's rotated rectangle sides, for the setbacks
    "lot_depth_ft",
    "compat_dist_m",  # V11e WP3 rest: distance to a compatibility neighbour district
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
    # V14b (D-1.17): construction loan, carry and loan closing taxes.
    "loan",
    "carry",
    "loan_taxes",
    # V14b WP2 (D-1.18): the capitalised flood and wind (multiplier 1) insurance the
    # value is net of (value = gross - (flood + w x wind)); insurance is per year.
    "insurance_value_flood",
    "insurance_value_wind",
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
    "fee_complete",
    "fee_missing",
    "causing_rules",
    "total_millage",  # V13 D-1.36: the parcel's millage, so p_profit reads its factor
    "valuation",  # V14a D-1.44, ARCH-10: rent_cap or for_sale per row (an atom key)
    "effective_millage",  # V14a A1-5a row 5: millage x just / market, read by draws
    "loan_cap_binding",  # V14b D-1.17: the loan-to-value cap binds (not loan-to-cost)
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
    "fee_complete_today",
    "fee_missing_today",
    "valuation_today",
    "effective_millage",
    "loan_cap_binding_today",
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
    # V27a WP1b (V19 W3-2): "current" (the headline) or "sensitivity", which reads the
    # cited sensitivity values of the reference tables (b2p.reftables). Hashed into
    # the run identity only when not the headline, so headline run ids keep.
    reference_arm: str = REFERENCE_ARMS[0]
    # V25b (A1-4, lead Q4): the layers this run turns off, each with its declared
    # fallback (b2p.layerset). Hashed only when not empty, so a parent keeps its id.
    layers_off: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.adu_arm not in ADU_ARMS:
            raise ValueError(
                f"unknown ADU arm {self.adu_arm!r}; one of {list(ADU_ARMS)}"
            )
        if self.utility_arm not in UTILITY_ARMS:
            raise ValueError(
                f"unknown utility arm {self.utility_arm!r}; one of {list(UTILITY_ARMS)}"
            )
        if self.reference_arm not in REFERENCE_ARMS:
            raise ValueError(
                f"unknown reference arm {self.reference_arm!r}; "
                f"one of {list(REFERENCE_ARMS)}"
            )
        if self.layers_off:  # the manifests load only for a variant
            object.__setattr__(self, "layers_off", layerset.check(self.layers_off))

    def filled(self, s: AssumptionSet) -> "FilledSettings":
        """Return the settings with every None built from the assumption set."""
        return FilledSettings(
            eligibility=self.eligibility or EligibilitySettings.from_assumptions(s),
            envelope=self.envelope or EnvelopeSettings.from_assumptions(s),
            proforma=self.proforma or ProFormaSettings.from_assumptions(s),
            baseline_overrides=self.baseline_overrides,
            adu_arm=self.adu_arm,
            utility_arm=self.utility_arm,
            reference_arm=self.reference_arm,
            layers_off=self.layers_off,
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
    reference_arm: str = REFERENCE_ARMS[0]
    layers_off: tuple[str, ...] = ()


@dataclass(frozen=True)
class _SideResult:
    elig: dict[str, Eligibility]
    fits: dict[str, Fit]
    units: dict[str, Array]
    pf: dict[str, ProForma]


# Today's side, its columns, its clock and its resolved field arrays (V13: a scenario
# with a fee basis prices its own today from them).
_TodayResult = tuple[_SideResult, dict[str, pa.Array], "_Clock", dict[str, Array]]
# A basis today.parquet write (perf round 4 of V14b): its hashes by file name and
# its fingerprint, a side-worker future.
_BasisWrite = tuple[dict[str, str], "Future[Any]"]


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
    extra: Sequence[str] = (),
) -> tuple[pa.Table, str | None]:
    """Return read_parcels' table and the lock sha of the same store file (None for
    a legacy store), read on one connection (Session V03). before_read, when given,
    is called with that connection just before the parcels are read (V04: the store
    files are listed and stamped there, no second connection). con is an open store
    connection the caller owns and closes (V04 merge gate: one open per run); None
    opens and closes one here. extra names rule parcel columns (V27a,
    scenario.RULE_PARCEL_COLUMNS) read after PARCEL_COLUMNS in the same query; the
    rows and their order are those of the plain read (co_no, parcel_id lead the
    ORDER BY ALL), so dropping the extra columns gives the plain table."""
    bad = [c for c in extra if c not in RULE_PARCEL_COLUMNS]
    if bad or len(set(extra)) != len(extra):
        raise ValueError(f"not a rule parcel column (or listed twice): {list(extra)}")
    columns = ", ".join((*PARCEL_COLUMNS, *extra))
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
            sql = county_parcels_sql(views, numbers, columns)
        else:  # no polygons: the stored view's own error, as before
            # Column names are constants here and county numbers are validated integers.
            sql = (
                f"SELECT {columns} FROM parcels "  # noqa: S608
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
        unknown = sorted(set(rf.scope.options or ()) - set(BUILD_OPTIONS))
        if unknown:
            raise ValueError(f"scenario {rf.id} scope.options: unknown {unknown}")
        if rf.scope.options is not None and of_rules(rf) is not None:
            # V27a-FIX: the draws re-price developer parking for every option from
            # rdev.json (b2p.histograms), so an out-of-scope option would take it.
            raise ValueError(
                f"scenario {rf.id}: scope.options with developer_parking is not "
                "supported (the draws re-price r_dev for every option)"
            )
        if any(other.id == rf.id for other in loaded):
            raise ValueError(f"scenario {rf.id} is listed twice")
        loaded.append(rf)
    return loaded


def out_of_scope_options(rf: RulesFile) -> frozenset[str]:
    """Return the build options a file's rules do not reach (V27a-FIX): every
    option outside its scope.options allow-list; none when it names no list."""
    if rf.scope.options is None:
        return frozenset()
    return frozenset(BUILD_OPTIONS) - set(rf.scope.options)


def _today_like(resolved: Resolved) -> Resolved:
    """A copy whose bill values are today's: an out-of-scope option's bill side."""
    return replace(
        resolved,
        bill=resolved.today,
        bill_not_found=resolved.today_not_found,
        causing_rules={},
    )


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
    hard: Array,
    fee_ctx: FeeContext | None = None,
    deed: Array | None = None,
    r_dev: Mapping[str, float] | None = None,
    sales: "_Sales | None" = None,
    ins: Mapping[str, InsuranceTerms] | None = None,
    set_aside: SetAside | None = None,
    out: frozenset[str] = frozenset(),
) -> _SideResult:
    """out (V27a-FIX): options the scenario's rules do not reach; on the bill side
    they read today's values, with today's eligibility and no set-aside."""
    elig = eligibility(resolved, parcels, side, elig_cfg)
    plain = resolved
    if out and side == "bill":
        plain = _today_like(resolved)
        alt = eligibility(plain, parcels, side, elig_cfg)
        elig = {o: alt[o] if o in out else e for o, e in elig.items()}
    else:
        out = frozenset()
    fields = resolved.today if side == "today" else resolved.bill

    def of(o: str) -> Mapping[str, Array]:
        return plain.bill if o in out else fields

    env = settings.envelope
    # V11e WP1 FIX: a NOT FOUND upper bound that cannot bind is a known 0, not
    # missing (at no height limit the unit size cannot matter, so none is passed);
    # V27a-FIX: an option out of the rules' scope reads today's values.
    elig = {o: cannot_bind(o, e, of(o), parcels, params, env) for o, e in elig.items()}
    clock.tick(f"{prefix}eligibility")
    # WP2c: the surface-parking footprint takes the space count the pro forma charges
    # (max(local minimum, r_dev) under benchmark 4), one number for both.
    fits = {
        o: fit(
            o, of(o), parcels, params, env, living, _unit_sqft(sales, o),
            spaces_per_unit=None if r_dev is None else r_dev[o],
        )
        for o in RUN_OPTIONS
    }  # fmt: skip
    units = {o: np.where(elig[o].eligible, fits[o].units, 0) for o in RUN_OPTIONS}
    clock.tick(f"{prefix}envelope")
    cfg = settings.proforma
    pf = {
        o: proforma(
            o,
            units[o],
            of(o),
            parcels,
            params,
            side,
            cfg,
            living,
            _hard_of(hard, o),
            fee_ctx,
            deed,
            r_dev=None if r_dev is None else r_dev[o],
            insurance=None if ins is None else ins[o],
            set_aside=None if o in out else set_aside,
            **_sale_kw(sales),
        )
        for o in RUN_OPTIONS
    }
    clock.tick(f"{prefix}pro forma")
    return _SideResult(elig=elig, fits=fits, units=units, pf=pf)


def setback_report(fits: Mapping[str, Fit]) -> dict[str, Any]:
    """Count the parcels per SETBACK_BASIS (the same for every unit option) and, per
    unit option, the parcels whose units the setbacks bind (V11e)."""
    unit = [o for o in fits if len(fits[o].setback)]
    if not unit:
        return {}
    basis = np.bincount(fits[unit[0]].setback, minlength=len(SETBACK_BASIS))
    code = LIMITS.index("setback")
    return {
        "parcels": {b: int(basis[i]) for i, b in enumerate(SETBACK_BASIS)},
        "binding": {o: int((fits[o].limit == code).sum()) for o in unit},
        # V11e WP2: surface-parking footprint basis and parcels where it binds.
        "parking": {
            o: {
                b: int(np.count_nonzero(fits[o].parking == i))
                for i, b in enumerate(PARKING_BASIS)
            }
            for o in unit
        },
        "parking_binding": {
            o: int((fits[o].limit == LIMITS.index("parking")).sum()) for o in unit
        },
        # V11e WP3a: "setbacks NOT FOUND, footprint = whole lot (upper bound)".
        "whole_lot": {o: int(np.count_nonzero(f.whole_lot)) for o, f in fits.items()},
    }


def _fee_basis_today(
    today: _SideResult,
    today_fields: Mapping[str, Array],
    bill_fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: "FilledSettings",
    living: Array,
    hard: Array,
    fee_ctx: FeeContext | None,
    deed: Array | None = None,
    r_dev: Mapping[str, float] | None = None,
    sales: "_Sales | None" = None,
    ins: Mapping[str, InsuranceTerms] | None = None,
    out: frozenset[str] = frozenset(),
) -> _SideResult | None:
    """Return the scenario's own today side when its rules set a fee basis
    (fee_per_unit_usd, handbook benchmark 5) or carry developer parking r_dev
    (benchmark 4, V14a D-1.43: parking is max(local minimum, r_dev) on both sides),
    else None (V13, D-1.20).

    Benchmark 5 compares the handbook basis on both sides ($50,000 per unit across
    all major fee categories, cut by 50% under the bill), so its today side takes the
    same basis per parcel; only the pro forma changes (the basis touches no
    eligibility or envelope field), so eligibility, envelope and units are today's."""
    basis = bill_fields[FEE_BASIS]
    has_basis = bool(np.isfinite(basis).any())
    if not has_basis and r_dev is None:
        return None
    fields = {**today_fields, FEE_BASIS: basis} if has_basis else today_fields
    pf = {
        o: proforma(
            o,
            today.units[o],
            fields,
            parcels,
            params,
            "today",
            settings.proforma,
            living,
            _hard_of(hard, o),
            fee_ctx,
            deed,
            r_dev=None if r_dev is None else r_dev[o],
            insurance=None if ins is None else ins[o],
            **_sale_kw(sales),
        )
        for o in RUN_OPTIONS
    }
    # V27a-FIX: an option outside the file's scope.options keeps plain today.
    pf = {o: today.pf[o] if o in out else v for o, v in pf.items()}
    return _SideResult(elig=today.elig, fits=today.fits, units=today.units, pf=pf)


@dataclass(frozen=True)
class _Sales:
    """V14a: the SDF-derived per parcel inputs of a run (b2p.sales), with the
    NOT FOUND fallbacks applied: a parcel without a county x use ratio keeps just
    value (ratio 1), without a county ratio the pre-V14a tax load (just / market 1);
    for_sale keeps NaN, so such a parcel's for-sale option keeps rent cap."""

    sale_ratio: Array
    just_over_market: Array
    for_sale: ForSale
    effective_millage: Array
    found: ParcelSales


def _sales_inputs(
    stats: SalesStats | None, parcels: pa.Table, bps_year: int | None = None
) -> _Sales | None:
    """Return the run's _Sales, or None without SDF data (pre-V14a, bit for bit).

    V11e WP2c: the FI-15 reference sq ft is the county's mean new-build living area
    in the hard cost table's BPS year (b2p.sales.ref_sqft_for); without one, the
    unit sq ft itself (factor 1, the pre-WP2c result)."""
    found = sales_per_parcel(
        stats,
        parcels.column("county_fips").to_pylist(),
        parcels.column("use_code").to_pylist(),
    )
    if found is None:
        return None
    ratio = np.where(np.isfinite(found.sale_ratio), found.sale_ratio, 1.0)
    ref = np.asarray(found.sqft_sf, dtype=np.float64)
    if stats is not None and bps_year is not None and stats.new_build_sqft:
        fips = parcels.column("county_fips").to_pylist()
        ref = ref_sqft_for(stats.new_build_sqft, fips, bps_year, ref)
    jm = np.where(np.isfinite(found.just_over_market), found.just_over_market, 1.0)
    mills = pc.cast(parcels.column("total_millage"), pa.float64()).to_numpy(
        zero_copy_only=False
    )
    return _Sales(
        sale_ratio=ratio,
        just_over_market=jm,
        for_sale=ForSale(found.price_sqft, found.sqft_sf, ref),
        effective_millage=np.asarray(mills, dtype=np.float64) * jm,
        found=found,
    )


def _sale_kw(sales: _Sales | None) -> dict[str, Any]:
    """Return the pro forma keywords of the V14a sale inputs ({} without SDF)."""
    if sales is None:
        return {}
    return {
        "sale_ratio": sales.sale_ratio,
        "for_sale": sales.for_sale,
        "just_over_market": sales.just_over_market,
    }


def _unit_sqft(sales: _Sales | None, option: str) -> Array | None:
    """Return the per parcel sq ft per unit of a for-sale option (unit_sqft_sf,
    D-1.44), or None (unit_sqft_multi) for other options or without SDF data."""
    if sales is None or spec(option).valuation != "for_sale":
        return None
    return sales.for_sale.sqft_sf


def option_switch(
    side: _SideResult,
    before: Mapping[str, ProForma],
    county_fips: Array,
    max_surplus: bool,
) -> list[dict[str, Any]]:
    """Return the FI-31 option-switch rows of one side (D-1.44): per county and
    valuation path of the chosen option after V14a, the parcels with a choice and
    the share whose chosen option differs from the choice with the pre-V14a pro
    forma of the options in before (the for-sale options valued by rent cap)."""
    from b2p.histograms import option_choice  # histograms imports this module

    allowed = np.stack([side.elig[o].eligible for o in RUN_OPTIONS])
    units = np.stack([side.units[o] for o in RUN_OPTIONS])

    def choice(pfs: Mapping[str, ProForma]) -> Array:
        computed = np.stack([pfs[o].computed for o in RUN_OPTIONS])
        surplus = np.stack([pfs[o].residual - pfs[o].threshold for o in RUN_OPTIONS])
        return option_choice(allowed, units, computed, surplus, max_surplus)

    after = choice(side.pf)
    old = choice({**side.pf, **before})
    has = (after >= 0) | (old >= 0)
    val = np.stack([side.pf[o].valuation for o in RUN_OPTIONS])
    path = np.where(
        after >= 0, val[np.maximum(after, 0), np.arange(after.size)], 0
    ).astype(np.int64)
    rows = []
    fips = np.asarray(county_fips, dtype=object)
    for f in sorted({str(x) for x in fips[has]}):
        for code, name in enumerate(VALUATIONS):
            on = has & (fips == f) & (path == code)
            n = int(np.count_nonzero(on))
            moved = int(np.count_nonzero(on & (after != old)))
            rows.append(
                {
                    "county_fips": f,
                    "valuation_path": name,
                    "parcels_with_choice": n,
                    "parcels_switched": moved,
                    "switch_share": (moved / n) if n else None,
                }
            )
    return rows


def _before_v14a(
    side: _SideResult,
    fields: Mapping[str, Array],
    parcels: pa.Table,
    params: Mapping[str, float],
    settings: "FilledSettings",
    living: Array,
    hard: Array,
    fee_ctx: FeeContext | None,
    deed: Array | None,
    sales: _Sales,
    r_dev: Mapping[str, float] | None,
    side_name: str,
    ins: Mapping[str, InsuranceTerms] | None = None,
    set_aside: SetAside | None = None,
    out: frozenset[str] = frozenset(),
    plain: Mapping[str, Array] | None = None,
) -> dict[str, ProForma]:
    """Return the for-sale options' pro forma valued by rent cap (the pre-V14a
    path, same sale ratio and tax load), for the FI-31 switch count. out and plain
    (V27a-FIX): the out-of-scope options read plain (today's) values, no set-aside."""
    kw = _sale_kw(sales) | {"for_sale": None}
    return {
        o: proforma(
            o,
            side.units[o],
            plain if o in out and plain is not None else fields,
            parcels,
            params,
            side_name,
            settings.proforma,
            living,
            _hard_of(hard, o),
            fee_ctx,
            deed,
            r_dev=None if r_dev is None else r_dev[o],
            insurance=None if ins is None else ins[o],
            set_aside=None if o in out and plain is not None else set_aside,
            **kw,
        )  # fmt: skip
        for o in RUN_OPTIONS
        if spec(o).valuation == "for_sale"
    }


def set_aside_of(fields: Mapping[str, Array], county_fips: Array) -> SetAside | None:
    """V19 (D-1.21, TL8): the set-aside cap rents of a bill side whose rules set an
    affordability share on some parcel, else None (the pro forma then runs bit for
    bit as before). The utility allowance is NOT FOUND, so 0 (setaside label)."""
    share = fields.get("affordability_share")
    if share is None:
        return None
    s = np.asarray(share, dtype=np.float64)
    if not (np.isfinite(s) & (s > 0)).any():
        return None
    return setaside.per_parcel(setaside.load_rent_caps(), county_fips)


def _hard_of(hard: Array, option: str) -> Array | None:
    """Return the parcels' BPS hard cost per unit of option's class (V13, D-1.11);
    None for the ADU, which has no BPS class."""
    cls = spec(option).bps_class
    return None if cls is None else hard[:, BPS_CLASSES.index(cls)]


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
    # V20-repro: two patterns the same rules explain (one rule changing two fields)
    # join to one text; each text is kept once, since a dictionary holding a value
    # twice makes pyarrow write uninitialized bytes and b2p reproduce fail.
    per_pattern = []
    for value in values:
        ids = {
            r
            for i, f in enumerate(fields)
            if int(value) >> i & 1
            for r in resolved.causing_rules[f]
        }
        per_pattern.append(", ".join(r for r in order if r in ids))
    remap, texts = _distinct_texts(per_pattern)
    return _codes(remap, inverse, len(texts)), texts


def _missing_column(bits: Array) -> pa.DictionaryArray:
    """Return the missing input names per row as text codes over distinct patterns."""
    values, inverse = np.unique(bits, return_inverse=True)
    # V20-repro: two patterns can name the same inputs (zoning class bits without a
    # NOT FOUND bit name nothing), and a repeated dictionary value makes the bytes vary.
    remap, texts = _distinct_texts(
        [", ".join(missing_names(int(value))) for value in values]
    )
    codes = pa.array(_codes(remap, inverse, len(texts)))
    return pa.DictionaryArray.from_arrays(codes, pa.array(texts, pa.string()))


def _codes(remap: Array, inverse: Array, n_texts: int) -> Array:
    """Return the int32 code per row: inverse itself when no text repeats (remap is
    the identity, so no gather pass; speed only), else remap[inverse] (V20-repro)."""
    flat = inverse.reshape(-1)
    if n_texts == len(remap):
        return flat.astype(np.int32)
    return remap[flat]


def _distinct_texts(per_pattern: list[str]) -> tuple[Array, list[str]]:
    """Return (remap, texts): texts holds each text of per_pattern once, in first-seen
    order, and remap[j] is the index in texts of per_pattern[j] (V20-repro)."""
    texts: list[str] = []
    slot: dict[str, int] = {}
    remap = np.empty(len(per_pattern), dtype=np.int32)
    for j, text in enumerate(per_pattern):
        remap[j] = slot.setdefault(text, len(slot))
        if remap[j] == len(texts):
            texts.append(text)
    return remap, texts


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
    "fee_complete": ("fee_complete_today", "fee_complete"),
    "fee_missing": ("fee_missing_today", "fee_missing"),
    "valuation": ("valuation_today", "valuation"),
    "loan_cap_binding": ("loan_cap_binding_today", "loan_cap_binding"),
    **{name: (f"{name}_today", name) for name in _NUMBERS},
}
_CODED: dict[str, tuple[str, ...]] = {
    "status": STATUSES,
    "fit_limit": LIMITS,
    "clip_flag_cost": CLIP_FLAGS,
    "clip_flag_rent": CLIP_FLAGS,
    "valuation": VALUATIONS,
}


# V13 D-1.36: every Alachua number changes once with the cap fix; run.json and the
# simulation manifest log the method (and the simulation the old method's count).
CAP_FIX: dict[str, str] = {
    "version": "V13-D-1.36",
    "method": "per_atom_millage_factor",
    "formula": (
        "value multiplier = premium ratio x (cap0 + m) / (cap + m), m = "
        "total_millage / 1000, read per atom at its exact millage"
    ),
    "old_method": "cap0_over_cap",
    "old_formula": (
        "value multiplier = premium ratio x cap0 / cap (exact only at m = 0)"
    ),
    "source": (
        "FL DOR Real Property Appraisal Guidelines (2002) s.15.11 p.56, "
        "https://floridarevenue.com/property/Documents/FLrpg.pdf (A1-5a row 5)"
    ),
}


def sales_report(stats: SalesStats | None) -> dict[str, Any]:
    """Return run.json's sales block (V14a): for-sale value and tax load inputs."""
    base: dict[str, Any] = {
        "for_sale_formula": (
            "value = units x unit_sqft_sf x price per sq ft of recent 1-unit builds "
            "(D-1.44); hard cost per sq ft = BPS 1-unit value per unit / "
            "unit_sqft_sf (FI-15)"
        ),
        "price_basis": PRICE_BASIS,
        "etr_formula": (
            "value = NOI / (cap + millage / 1000 x just / market) (A1-5a row 5, FL "
            "DOR Real Property Appraisal Guidelines s.15.11 p.56)"
        ),
    }
    if stats is None:
        return base | {
            "status": "NOT FOUND (no sdf-dor data in the store)",
            "for_sale_fallback": FOR_SALE_FALLBACK,
            "etr": ETR_NOT_FOUND,
        }
    return base | {"status": "sdf-dor", **stats.report()}


def cap_fix_det() -> dict[str, Any]:
    """Return run.json's cap_fix block. The deterministic run reads the cap rate at its
    default, where (cap0 + m) / (cap0 + m) = cap0 / cap0 = 1, so every number of this
    run is the same under the old and the new method; the drawn numbers, old and new
    per group, are in the simulation manifest's cap_fix block (b2p.runs)."""
    return {
        **CAP_FIX,
        "deterministic_factor_old": 1.0,
        "deterministic_factor_new": 1.0,
        "deterministic_numbers_changed": False,
        "drawn_numbers": (
            "simulation manifest cap_fix: new_median_feasible_units and "
            "old_median_feasible_units per county/scenario/side"
        ),
    }


def financing_report(params: Mapping[str, float]) -> dict[str, Any]:
    """Return run.json's financing block (V14b, D-1.17, D-1.19, A1-5a row 11): the
    formulas and sources, the run's loan terms and, per option, its construction
    months, carry factor alpha = 0.5 x (months + 2) / 12 and loan-to-value cap. The
    histogram build reads it to price each atom's carry per draw."""
    pack = states.active()
    taxes = pack.loan_taxes
    tau = pack.loan_tax_rate()
    per = {o: finance_terms(o, params, tau) for o in RUN_OPTIONS}
    return {
        "version": "V14b-D-1.17",
        "loan_formula": LOAN_FORMULA,
        "carry_formula": CARRY_FORMULA,
        "carry_source": CARRY_SOURCE,
        "loan_cap_source": LOAN_CAP_SOURCE,
        "residual_formula": (
            "residual = value - (1 + builder_margin) x cost_total - carry - "
            "loan_taxes (D-1.19: the margin multiplies hard incl. soft, fees, "
            "parking and review; carry and loan taxes are added after it)"
        ),
        "builder_margin": float(params["builder_margin"]),
        "interest_rate": float(params["interest_rate"]),
        "loan_to_cost": float(params["loan_to_cost"]),
        # V14b WP2: a pack without loan_taxes writes null (NaN is not valid JSON).
        "loan_tax_rate": tau if math.isfinite(tau) else None,
        "loan_tax_status": "found" if math.isfinite(tau) else LOAN_TAX_NOT_FOUND,
        "wind_insurance_multiplier": float(params["wind_insurance_multiplier"]),
        "loan_tax_sources": (
            []
            if taxes is None
            else [taxes.mortgage_stamp_source, taxes.intangible_tax_source]
        ),
        "rate_correlation": "independent draw until V21 (copula with the cap rate)",
        # V11e WP2d: options valued for sale take their own soft share and margin in
        # the deterministic pro forma; the draws (and builder_margin above, which the
        # histogram build reads) still carry the rent-path keys.
        "for_sale_stack": {
            "options": [o for o in RUN_OPTIONS if spec(o).valuation == "for_sale"],
            "soft_cost_share_for_sale": float(params["soft_cost_share_for_sale"]),
            "builder_margin_for_sale": float(params["builder_margin_for_sale"]),
            "simulation": FOR_SALE_STACK_NOTE,
        },
        "options": {
            o: {"alpha": f.alpha, "loan_to_value_cap": f.cap} for o, f in per.items()
        },
    }


FOR_SALE_STACK_NOTE = (
    "for-sale stack not in draws yet (V21 WP2): the draws and the r_dev path price "
    "every option at 1 + builder_margin and the rent-path soft share"
)


LOAN_TAX_NOT_FOUND = (
    "NOT FOUND: the state pack has no loan_taxes; financed options are not computed"
)


def insurance_report(
    ins: "insurance_mod.InsuranceInputs",
    params: Mapping[str, float],
    terms: Mapping[str, InsuranceTerms] | None,
    fips: Sequence[str] = (),
) -> dict[str, Any]:
    """Return run.json's insurance block (V14b WP2, D-1.18): sources, formulas, the
    NFIP aggregates per county and group, and per option whether its insurance uses
    a PROXY (proxy: wind used, or NFIP for apartments) on any parcel of the run.
    Step 2 C: not_found names, per county of fips, each NOT FOUND part (only when a
    county has one, so a run with every part found keeps its block)."""
    block = ins.report(float(params["wind_insurance_multiplier"]))
    block["proxy"] = {
        o: bool(terms is not None and np.any(terms[o].proxy)) for o in RUN_OPTIONS
    }
    missing = insurance_mod.not_found_parts(ins, fips)
    if missing:
        block["not_found"] = missing
    return block


def acquisition_report(stats: SalesStats | None = None) -> dict[str, Any]:
    """Return run.json's acquisition block (V13 D-1.16): the floor's terms, the deed
    stamp rate and its source from the state pack, and the sale ratio: NOT FOUND
    without SDF data, else (V14a) the shrunk county x use ratios of b2p.sales."""
    stamp = states.active().deed_stamp_tax
    if stats is None:
        ratio: Any = "NOT FOUND"
        note = SALE_RATIO_NOT_FOUND
    else:
        ratio = stats.ratio.rows()
        note = (
            "median qualified sale / just value per county x DOR use code (DOR SDF, "
            "codes 01 and 02, sales before the roll's January 1 assessment date: "
            "sale_yr < ASMNT_YR, see sales.ratio_window), shrunk on logs to RPC "
            "then state (A1-5a row 12a); a parcel whose cell is NOT FOUND keeps "
            "just value (ratio 1)"
        )
    return {
        "formula": (
            "floor = acquisition + acquisition x deed stamp rate + demolition; "
            "acquisition = just value x sale/just ratio"
        ),
        "sale_just_ratio": ratio,
        "sale_just_ratio_note": note,
        "deed_stamp_rate_per_100_usd": (
            None if stamp is None else stamp.rate_per_100_usd
        ),
        "deed_stamp_source": None if stamp is None else stamp.source,
        "deed_stamp_not_found_counties": (
            []
            if stamp is None
            else [r.fips for r in stamp.county_rows if r.status == "not_found"]
        ),
    }


# The rules field that sets a flat fee basis per unit (handbook benchmark 5, V13).
FEE_BASIS = "fee_per_unit_usd"
# The side columns a fee basis can change (V13 benchmark 5 own today): the rest of
# that today (eligibility, envelope, units, value, hard cost, parking) is today's.
_FEE_COLUMNS: frozenset[str] = frozenset(
    {
        "feasible",
        "clip_flag_cost",
        "clip_flag_rent",
        "fee_complete",
        "fee_missing",
        "cost_fees",
        "cost_review",
        "cost_total",
        "residual",
        "breakeven_cost_multiplier",
        "breakeven_rent_multiplier",
        # V14b: the loan follows cost_total, so a fee basis moves it too.
        "loan",
        "carry",
        "loan_taxes",
        "loan_cap_binding",
    }
)


def _side_part(side: _SideResult, o: str, key: str) -> Array:
    """Return one option's array of the side column key."""
    e, pf = side.elig[o], side.pf[o]
    if key == "allowed":
        return np.asarray(e.eligible)
    if key in ("status", "reason"):
        return np.asarray(getattr(e, key))
    if key == "units":
        return side.units[o].astype(np.int64)
    if key == "fit_limit":
        return np.asarray(side.fits[o].limit)
    if key == "missing":
        return np.asarray(e.missing_bits)
    if key in _NUMBERS:
        return np.asarray(getattr(pf, key), dtype=np.float64)
    return np.asarray(getattr(pf, key))


def _side_columns(
    side: _SideResult, bill: bool, only: frozenset[str] | None = None
) -> dict[str, pa.Array]:
    """Return the columns read from one side, option after option, in parcel order;
    only, when given, limits them to those keys of _SIDE_NAMES."""
    keys = [k for k in _SIDE_NAMES if (only is None or k in only)]
    out: dict[str, pa.Array] = {}
    if "fee_missing" in keys:
        out[_SIDE_NAMES["fee_missing"][int(bill)]] = _fee_missing(side)
    for key in keys:
        if key == "fee_missing":
            continue
        joined = np.concatenate([_side_part(side, o, key) for o in RUN_OPTIONS])
        if key in _CODED:
            array = _coded(joined, _CODED[key])
        elif key == "missing":
            array = _missing_column(joined)
        elif key == "reason":
            # Few distinct texts: a dictionary column encodes and writes fastest.
            array = pc.dictionary_encode(pa.array(joined, pa.string()))
        elif joined.dtype == object:
            array = pa.array(joined, pa.string())
        elif key == "insurance":
            array = pa.array(joined, mask=_insurance_unfound(side))
        else:
            array = pa.array(joined)
        out[_SIDE_NAMES[key][int(bill)]] = array
    return out


def _insurance_unfound(side: _SideResult) -> Array | None:
    """Return the null mask of the annual insurance column (V20-overlap, lead
    2026-11-22): True where the parcel's insurance is NOT FOUND, so the file holds
    null there, never a partial sum. None (no nulls) when no option carries the found
    flags (insurance not modeled, or terms made before V20-overlap) or every flag is
    True (the common case: no mask pass, speed only)."""
    found = [side.pf[o].insurance_found for o in RUN_OPTIONS]
    if all(f.size == 0 or bool(f.all()) for f in found):
        return None
    parts = [
        ~np.asarray(f, dtype=bool)
        if f.size
        else np.zeros(side.pf[o].insurance.size, bool)
        for o, f in zip(RUN_OPTIONS, found, strict=True)
    ]
    return np.concatenate(parts)


def _fee_missing(side: _SideResult) -> pa.DictionaryArray:
    """Return the missing fee parts per row (V13, D-1.20; '' when complete) as one
    dictionary of distinct texts over every option (no text twice: a repeated
    dictionary value would make the file bytes vary, see _rules_column)."""
    texts: dict[str, int] = {}
    codes = []
    for o in RUN_OPTIONS:
        pf = side.pf[o]
        local = np.array(
            [texts.setdefault(s, len(texts)) for s in pf.fee_missing_texts],
            dtype=np.int32,
        )
        codes.append(local[pf.fee_missing])
    return pa.DictionaryArray.from_arrays(
        pa.array(np.concatenate(codes)), pa.array(list(texts), pa.string())
    )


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
    eff_millage: pa.Array | None = None,
) -> pa.Table:
    """Return today's rows for today.parquet, in the order of every options.parquet;
    eff_millage (V14a) is the parcels' effective millage (None: NULL)."""
    k = len(RUN_OPTIONS)
    n = len(keys["co_no"]) // k
    mills = pa.nulls(n, pa.float64()) if eff_millage is None else eff_millage
    arrays: dict[str, pa.Array] = {
        "effective_millage": pa.concat_arrays([pc.cast(mills, pa.float64())] * k),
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
    millage: pa.Array,
    eff_millage: pa.Array | None = None,
) -> pa.Table:
    """Return one row per parcel and option (option after option, parcel order).

    today_columns are _side_columns(today, False), built once for every scenario;
    millage is the parcels' total_millage (V13 D-1.36), repeated per option.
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
        "total_millage": pa.concat_arrays([millage] * k),
        "effective_millage": pa.concat_arrays(
            [millage if eff_millage is None else eff_millage] * k
        ),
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


def _write_rdev(
    folder: Path,
    rd: RDev,
    rf: RulesFile,
    bill: _SideResult,
    today: _SideResult,
    params: Mapping[str, float],
    settings: ProFormaSettings,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Write <scenario>/rdev.parquet (the local spaces per unit before the r_dev
    floor, bill and today, option after option) and rdev.json (the ranges, label and
    run constants the draws re-price with); return their SHA-256 and their ARCH-5
    numeric fingerprints by file name (V14a D-1.43)."""
    block = rf.assumptions.developer_parking  # type: ignore[union-attr]
    table = pa.table(
        {
            "parking_min_per_unit": np.concatenate(
                [bill.pf[o].parking_min_used for o in RUN_OPTIONS]
            ),
            "parking_min_per_unit_today": np.concatenate(
                [today.pf[o].parking_min_used for o in RUN_OPTIONS]
            ),
        }
    )
    pq.write_table(table, folder / "rdev.parquet", **PARQUET_OPTIONS)
    kind = {o: "structured" if settings.structured_parking[o] else "surface"
            for o in RUN_OPTIONS}  # fmt: skip
    meta = {
        "label": block.label,
        "source": block.source,
        "citation": block.citation,
        "unit": block.unit,
        "draw": block.draw,
        "classes": list(block.classes),
        "low": list(rd.low),
        "high": list(rd.high),
        "deterministic_quantile": rd.q0,
        "figure_text": list(block.figure_text),
        "options": list(RUN_OPTIONS),
        "cost_per_space": [
            float(params[f"parking_cost_{kind[o]}_per_space"]) for o in RUN_OPTIONS
        ],
        "k": 1.0 + float(params["builder_margin"]),
        "multiplier_min": float(params["breakeven_multiplier_min"]),
        "multiplier_max": float(params["breakeven_multiplier_max"]),
    }
    atomic_write(folder / "rdev.json", json.dumps(meta, indent=2) + "\n")
    hashes = {n: _sha256(folder / n) for n in ("rdev.parquet", "rdev.json")}
    prints = {
        "rdev.parquet": numprint.table_print(table),
        "rdev.json": numprint.json_print(meta),
    }
    return hashes, prints


def _write_today(folder: Path, table: pa.Table) -> dict[str, str]:
    """Write today.parquet and return its SHA-256 by file name."""
    pq.write_table(table, folder / "today.parquet", **PARQUET_OPTIONS)
    return {"today.parquet": _sha256(folder / "today.parquet")}


def residential_parcels(
    parcels: pa.Table, co_no: Array, numbers: Sequence[int], codes: tuple[str, ...]
) -> dict[str, int]:
    """Return {county number as text: residential parcels} (V09, V29 AR9): parcels
    whose DOR use code is in codes, the assumption set's residential_use_codes (every
    code under the FDOR NAL User's Guide "Residential" heading). It is the denominator
    of the per-1,000 map rate. A null use code is not residential. One set lookup and
    one bincount, O(parcels)."""
    hit = pc.is_in(parcels.column("use_code"), value_set=pa.array(codes, pa.string()))
    keep = np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)
    counts = np.bincount(co_no[keep], minlength=max(numbers, default=0) + 1)
    return {str(n): int(counts[n]) for n in numbers}


def adu_baseline(
    resolved: Resolved, parcels: pa.Table, codes: tuple[str, ...]
) -> dict[str, dict[str, Any]]:
    """Return per county FIPS the D-1.40 counts (V25 row 10): the eligible lots
    (parcels whose DOR use code is in codes, the set's base_use_codes_adu) and, for
    the today ADU statuses "not allowed" and "unknown", their lots and the names of
    the jurisdictions they lie in (ParcelIndex.name: the baseline row's name, else
    the unlisted county or place). O(parcels) plus one name per distinct code."""
    src = resolved.sources
    if resolved.adu_status is None or src is None:
        return {}
    hit = pc.is_in(parcels.column("use_code"), value_set=pa.array(codes, pa.string()))
    eligible = np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)
    coded = pc.dictionary_encode(parcels.column("county_fips")).combine_chunks()
    county = np.asarray(coded.indices.to_numpy(zero_copy_only=False))
    status = np.asarray(resolved.adu_status)
    jur = np.asarray(src.index.jurisdiction)
    place = src.index.place_geoid
    at_all = np.flatnonzero(eligible)  # every count below reads eligible lots only
    c_at, s_at = county[at_all], status[at_all]
    out: dict[str, dict[str, Any]] = {}
    for k, f in enumerate(coded.dictionary.to_pylist()):
        mine = c_at == k
        row: dict[str, Any] = {
            "use_codes": list(codes),
            "eligible_lots": int(mine.sum()),
        }
        for word, key in (("not allowed", "not_allowed"), ("unknown", "unknown")):
            at = at_all[mine & (s_at == ADU_STATUSES.index(word))]
            names: set[str] = set()
            _, first = np.unique(jur[at], return_index=True)
            names.update(src.index.name(src.names, int(at[i])) for i in first)
            if place is not None:  # every unlisted place is its own jurisdiction
                unlisted = at[jur[at] == UNLISTED_PLACE]
                if unlisted.size:
                    geoids = pc.take(place, pa.array(unlisted)).to_pylist()
                    _, keep = np.unique(np.asarray(geoids, dtype=object).astype(str),
                                        return_index=True)  # fmt: skip
                    names.update(
                        src.index.name(src.names, int(unlisted[i])) for i in keep
                    )
            row[key] = {"lots": int(at.size), "jurisdictions": sorted(names)}
        out[str(f)] = row
    return dict(sorted(out.items()))


# D-3.18 z: the zoning dimensions of today read from the jurisdiction's own code.
COVERAGE_ZONING_FIELDS: tuple[str, ...] = (
    "max_units_by_right",
    "min_lot_per_unit_sqft",
    "lot_coverage_max",
    "height_max_stories",
)
# D-3.18 f: the option whose impact fees stand for the parcel's jurisdiction (every
# jurisdiction levies on the 1-unit housing type; fees.resolve, D-1.20).
COVERAGE_FEE_OPTION = "single_family_detached"


def coverage_counts(
    zoning: Sequence[Array],
    parking: Array,
    fee_complete: Array,
    co_no: Array,
    residential: Array,
    numbers: Sequence[int],
) -> dict[str, dict[str, Any]]:
    """Return per county number (text) its residential parcels and how many of them
    have every zoning dimension (z), the parking minimum (p) from a citation of the
    jurisdiction's own code (SOURCE_KINDS citation, not PROXY or NOT FOUND) and a
    complete impact fee (f, no missing part, D-1.20) (V26-sobol, worklist row 2,
    D-3.18). One bincount per share, O(parcels)."""
    res = np.asarray(residential, dtype=bool)
    z = res.copy()
    for k in zoning:
        z &= np.asarray(k) == CITATION
    p = res & (np.asarray(parking) == CITATION)
    f = res & np.asarray(fee_complete, dtype=bool)
    size = max(max(numbers, default=0), int(co_no.max(initial=0))) + 1
    counts = {
        name: np.bincount(co_no[m], minlength=size)
        for name, m in (("residential", res), ("z", z), ("f", f), ("p", p))
    }
    out: dict[str, dict[str, Any]] = {
        str(n): {name: int(c[n]) for name, c in counts.items()} for n in numbers
    }
    # Lead 2026-11-23: z and p auditable from the outputs. Per county, the residential
    # parcels by zoning kind pattern (one SOURCE_KINDS name per zoning field, in
    # COVERAGE_ZONING_FIELDS order, joined by "|") and by parking kind; z is the
    # all-citation pattern and p the parking citations. One np.unique each.
    width = len(SOURCE_KINDS)
    code = np.zeros(int(res.sum()), dtype=np.int64)
    for k in zoning:
        code = code * width + np.asarray(k, dtype=np.int64)[res]
    county = co_no[res].astype(np.int64)
    park = np.asarray(parking, dtype=np.int64)[res]
    for n in numbers:
        out[str(n)]["zoning_fields"] = list(COVERAGE_ZONING_FIELDS)
        out[str(n)]["zoning_patterns"] = {}
        out[str(n)]["parking_kinds"] = {}
    for key, values in (("zoning_patterns", code), ("parking_kinds", park)):
        if not values.size:
            continue
        pairs, hits = np.unique(np.stack([county, values]), axis=1, return_counts=True)
        for (co, v), h in zip(pairs.T.tolist(), hits.tolist(), strict=True):
            if str(co) not in out:
                continue
            if key == "zoning_patterns":
                names, rest = [], int(v)
                for _ in zoning:
                    names.append(SOURCE_KINDS[rest % width])
                    rest //= width
                label = "|".join(reversed(names))
            else:
                label = SOURCE_KINDS[int(v)]
            out[str(co)][key][label] = int(h)
    for n in numbers:  # sorted keys, so run.json bytes do not depend on unique order
        for key in ("zoning_patterns", "parking_kinds"):
            out[str(n)][key] = dict(sorted(out[str(n)][key].items()))
    return out


def residential_mask(parcels: pa.Table, codes: tuple[str, ...]) -> Array:
    """The parcels whose DOR use code is in codes (residential_parcels' rule)."""
    hit = pc.is_in(parcels.column("use_code"), value_set=pa.array(codes, pa.string()))
    return np.asarray(pc.fill_null(hit, False).to_numpy(zero_copy_only=False), bool)


def _rules_simulated(rf: RulesFile, resolved: Resolved) -> dict[str, Any]:
    """Return the approved rule ids and those recorded but not simulated (A2-2), and
    by_right when an approved rule switches parcels to by-right approval (V30).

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
        if r.id in lookups
        or r.field in unknown
        or r.field not in resolved.bill
        or r.field in NOT_READ  # V25: registered, read by no number
    ]
    out: dict[str, Any] = {
        "approved": [r.id for r in approved],
        "not_simulated": recorded,
    }
    # V30 (A2 block): an approved rule switching parcels to by-right or administrative
    # approval; the key is left out otherwise, so other runs keep their run.json bytes.
    if any(r.field == "approval_by_right" and r.value is True for r in approved):
        out["by_right"] = True
    # V25 (lead decision 2026-11-22): the affordability term, which no number reads;
    # the Figures say it is not valued. Left out when no rule sets it.
    terms = [
        float(r.value) for r in approved
        if r.field == "affordability_term_years"
        and isinstance(r.value, int | float) and not isinstance(r.value, bool)
    ]  # fmt: skip
    if terms:
        out["term_years"] = max(terms)
    # V25 row 8 (A1-6): a county or city bill's scope, for the Figures' scope line;
    # left out for a statewide bill, so its run.json keeps its bytes.
    if rf.scope.applies_to != "state":
        out["scope"] = {
            "applies_to": rf.scope.applies_to,
            "jurisdictions": list(rf.scope.jurisdictions),
            **(
                {"county_area": effective_county_area(rf)}
                if rf.scope.applies_to == "county"
                else {}
            ),
        }
    # V26-sobol (lead decision B 2026-11-23, D-1.27): the rules a parcel column the
    # data lacks blocks; left out when none, so other runs keep their run.json bytes.
    if resolved.missing_columns:
        out["missing_columns"] = dict(sorted(resolved.missing_columns.items()))
    return out


def _set_aside_rent(
    set_aside: SetAside,
    share: Array,
    parcels: pa.Table,
    county_fips: Array,
    rooms: int,
) -> dict[str, dict[str, int]]:
    """V25 (lead decision 2026-11-22, D-3.10): per county, the parcels with a
    set-aside share, those of them with a finite cap rent and market rent (measured;
    a NaN either side is NOT FOUND, never counted as not below), and those measured
    whose cap rent (rooms bedrooms, over 1 + the new-build premium, as the pro forma
    compares it) is below market rent; elsewhere among the measured min(market, cap)
    is market and the set-aside lowers no rent."""
    s = np.asarray(share, dtype=np.float64)
    on = np.isfinite(s) & (s > 0)
    market = np.asarray(
        pc.cast(parcels.column(RENT_COLUMNS[rooms]), pa.float64()).to_numpy(
            zero_copy_only=False
        ), dtype=np.float64,
    )  # fmt: skip
    premium = np.asarray(
        pc.cast(parcels.column(PREMIUM_COLUMN), pa.float64()).to_numpy(
            zero_copy_only=False
        ), dtype=np.float64,
    )  # fmt: skip
    with np.errstate(invalid="ignore", divide="ignore"):
        cap = set_aside.for_bedrooms(rooms) / (1.0 + premium)
        measured = on & np.isfinite(cap) & np.isfinite(market)
        below = measured & (cap < market)
    fips = np.asarray(county_fips, dtype=object)
    out: dict[str, dict[str, int]] = {}
    for f in sorted({str(x) for x in fips[on]}):
        here = on & (fips == f)
        out[f] = {
            "parcels": int(here.sum()),
            "measured": int((measured & here).sum()),
            "cap_below_market": int((below & here).sum()),
        }
    return out


def _rule_flags(resolved: Resolved) -> dict[str, Any]:
    """V19: the resolve flags of a scenario for run.json (D-1.26 reference NOT FOUND
    flags, parcel columns a rule needed, named rule conflicts); {} when there are none,
    so a run without them keeps its run.json bytes."""
    flags = {
        "reference_not_found": resolved.reference_flags,
        "missing_columns": resolved.missing_columns,
        "rule_conflicts": resolved.rule_conflicts,
    }
    flags = {k: v for k, v in flags.items() if v}
    return {"rule_flags": flags} if flags else {}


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
        **_rule_flags(resolved),
        **_developer_parking(rf),
        # A1-2 (Session V09): who wrote the rules and the provider host and model
        # id a compiled draft came from; never a key.
        "provider": {
            "authoring": rf.source.authoring,
            "host": rf.source.provider_host,
            "model": rf.source.provider_model,
        },
    }


def _developer_parking(rf: RulesFile) -> dict[str, Any]:
    """Return the scenario's developer parking block for run.json (V14a, D-1.43),
    or nothing when it has none (so other scenarios' entries are unchanged)."""
    if of_rules(rf) is None:
        return {}
    block = rf.assumptions.developer_parking  # type: ignore[union-attr]
    return {"developer_parking": block.model_dump(mode="json")}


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


def git_dirty(repo: Path = REPO) -> bool | None:
    """Return True when the checkout differs from its commit (a changed tracked file,
    or an untracked file outside docs/, which never feeds a run), False when clean,
    None when unknown (V21 WP2: a checker proves an evidence run came from committed
    code; metadata only, never part of run_hash).

    git runs by posix_spawn (absolute executable, close_fds=False, no cwd), never by
    fork, which can crash on macOS once pyarrow and DuckDB have started threads.
    """
    if _git_dir(repo) is None:
        return None
    exe = shutil.which("git")
    if exe is None:
        return None
    import subprocess

    from b2p.io import spawn

    try:
        out = spawn(
            [exe, "-C", str(repo), "status", "--porcelain=v1", "-z",
             "--untracked-files=all"],
            check=True, timeout=60,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    for entry in out.split(b"\0"):
        if not entry:
            continue
        if entry.startswith(b"?? ") and entry[3:].startswith(b"docs/"):
            continue
        return True
    return False


def git_dirty_soon(repo: Path = REPO) -> Future[bool | None]:
    """Start git_dirty on a worker thread and return its future: a run asks at its
    start and reads the answer for its manifest, so the git call (about 50 ms in a
    Dropbox checkout) never adds to the run's wall time (V21 WP2, performance).
    The worker ends once the call returns (shutdown without wait): a thread left
    alive made a later fork of the process crash on macOS (found by V23)."""
    jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="b2p-git")
    try:
        return jobs.submit(git_dirty, repo)
    finally:
        jobs.shutdown(wait=False)


def _plain(value: Any) -> Any:
    """Return value as JSON-safe data: mappings to dicts, inf and NaN to text."""
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def _envelope_json(envelope: EnvelopeSettings) -> dict[str, Any]:
    """The envelope settings of the run identity; capacity_scale 1.0 (every real
    run) is left out, so V20's field keeps every earlier run hash (STATUS "V20 WP2
    design (a)")."""
    out = asdict(envelope)
    if out["capacity_scale"] == 1.0:
        del out["capacity_scale"]
    return out


def _settings_json(settings: FilledSettings) -> dict[str, Any]:
    out = {
        "note": SETTINGS_NOTE,
        "eligibility": _plain(asdict(settings.eligibility)),
        "envelope": _plain(_envelope_json(settings.envelope)),
        "proforma": _plain(asdict(settings.proforma)),
        "baseline_overrides": _plain(settings.baseline_overrides),
        "adu_arm": settings.adu_arm,
        "utility_arm": settings.utility_arm,
    }
    if settings.reference_arm != REFERENCE_ARMS[0]:  # V27a: headline bytes keep
        out["reference_arm"] = settings.reference_arm
    if settings.layers_off:  # V25b: a parent's bytes keep (lead Q4)
        out["layers_off"] = list(settings.layers_off)
    return out


def _proxy_classes(con: Any, parcels: pa.Table) -> pa.Array:
    """Return the zoning-proxy class of every parcel row of parcels, matched by
    (co_no, parcel_id) in parcel_joins (V25b, zoning-verified off): NULL where the
    joins hold no row or no proxy class, as the store build writes."""
    keys = sorted({int(n) for n in parcels.column("co_no").to_pylist()})
    rows = con.execute(
        "SELECT co_no, parcel_id, zoning_proxy_class FROM parcel_joins "
        "WHERE co_no IN (SELECT unnest(?))",
        [keys],
    ).fetchall()
    found = {(int(c), str(i)): z for c, i, z in rows}
    ids = parcels.column("parcel_id").to_pylist()
    cos = parcels.column("co_no").to_pylist()
    return pa.array(
        [found.get((int(c), str(i))) for c, i in zip(cos, ids, strict=True)],
        pa.string(),
    )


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


def sorted_tree(x: Any) -> Any:
    """Return x with every mapping (nested in mappings and lists) in sorted key order
    (V21 WP1 FIX round 2): run.json dicts that scenario threads fill would otherwise
    follow the threads' finish order, and run.json bytes would change from run to
    run."""
    if isinstance(x, dict):
        return {k: sorted_tree(x[k]) for k in sorted(x)}
    if isinstance(x, list):
        return [sorted_tree(v) for v in x]
    return x


def run_deterministic(
    counties: list[int],
    scenarios: list[str],
    out: Path,
    data: Path | None = None,
    settings: RunSettings | None = None,
    assumptions: Path | None = None,
    timings: dict[str, float] | None = None,
) -> Path:
    """Run every scenario on the counties' parcels and return the new run folder;
    timings, when given, receives the step timings in run order (the CLI prints
    them so; run.json keeps them sorted, V21 WP2)."""
    return run_deterministic_with_parcels(
        counties, scenarios, out, data, settings, assumptions, timings=timings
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
    timings: dict[str, float] | None = None,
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
    dirty = git_dirty_soon()  # V21 WP2: off the critical path
    total = time.perf_counter()
    nonce = reuse.check_nonce(nonce)
    numbers = checked_counties(counties)
    loaded = load_scenarios(scenarios)
    # V27a (D-1.27): the distance columns the scenarios' parking rules read, read in
    # the one parcels query and handed to those scenarios' resolve only.
    extra = tuple(sorted({c for rf in loaded for c in rule_parcel_columns(rf)}))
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
        # Gate round 1 of V14b: the active state pack's bytes (loan taxes, deed
        # stamps) name the run, so an edit never reuses a stale run.
        "state_pack": [states.active_id(), states.active_sha256()],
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
        hidden = layerset.hidden_views(cfg.layers_off)
        proxy: pa.Array | None = None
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

            parcels, lock_sha = read_parcels_and_lock(
                root, numbers, stamp, con=con, extra=extra
            )
            # V13 D-1.11: the county x class BPS hard cost, once per run (the layer
            # rows of every county, a few thousand; the fallback levels pool them).
            hard_table = read_hard_cost(con, states.active().county_region)
            # V13 D-1.20: the impact-fee rows of the run's counties, once per run.
            # Step 2 C (D-1.20): the whole state layer, for the not_found fallback
            # (a state median needs found rows of two counties or more); the run's
            # counties are filtered from it (one read).
            fee_state = read_fee_rows(con, list(COUNTY_FIPS.values()))
            fee_rows = only_counties(fee_state, [COUNTY_FIPS[n] for n in numbers])
            if "impact_fees" in hidden:  # V25b: the fees layer is off in this variant
                fee_rows = fee_state = None
            # V14a D-1.16, D-1.44: the SDF sale numbers, once per run (None: no SDF).
            sale_stats = read_sales_stats(
                con, states.active().county_region, COUNTY_FIPS
            )
            # V14b WP2 (D-1.18): NFIP flood and OIR wind insurance, once per run.
            ins_inputs = insurance_mod.read_insurance(
                con, [COUNTY_FIPS[n] for n in numbers], hidden=hidden
            )
            # V25b: zoning-verified off reads each parcel's proxy class, by key
            proxy = (
                _proxy_classes(con, parcels)
                if layerset.ZONING in cfg.layers_off
                else None
            )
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
    wide = parcels
    if extra:  # every other reader, and the parcels hash, see the plain columns
        parcels = parcels.drop_columns(list(extra))
    # V25b (A1-4): the run hashes and returns the table as read; it computes on the
    # table without its turned-off layers (b2p.layerset, each layer's fallback).
    raw = parcels
    if cfg.layers_off:
        parcels = layerset.apply(parcels, cfg.layers_off, proxy)
        wide = layerset.apply(wide, cfg.layers_off, proxy)
    clock.tick("read parcels")
    hard, _ = per_parcel(
        hard_table, parcels.column("county_fips").to_numpy(zero_copy_only=False)
    )
    # each parcel's fee area, once per run
    fee_ctx = fee_context(parcels, fee_rows, state_rows=fee_state)
    deed = deed_stamp_rates(parcels)  # V13 D-1.16: the state pack rate, once per run
    sales = _sales_inputs(  # V14a: None without SDF data
        sale_stats, parcels, None if hard_table is None else hard_table.year
    )
    millage = pc.cast(parcels.column("total_millage"), pa.float64()).combine_chunks()
    eff_millage = millage if sales is None else pa.array(sales.effective_millage)
    county_fips = np.asarray(parcels.column("county_fips").to_pylist(), dtype=object)
    # V14b WP2: per option the insurance per unit per parcel (None: not modeled).
    ins = insurance_mod.per_parcel(ins_inputs, county_fips, RUN_OPTIONS)
    switches: dict[str, Any] = {}  # FI-31: scenario -> side -> rows
    setback_counts: dict[str, Any] = {}  # V11e: filled by the today side
    adu_counts: dict[str, Any] = {}  # V25 row 10 (D-1.40): filled by the today side

    max_surplus = bool(
        {a.key: a.value for a in assumption_set.assumptions}.get(
            "option_choice_max_surplus", True
        )
    )

    def elig_settings(rf: RulesFile | None) -> EligibilitySettings:
        made = settings_for(rf, params, cfg.eligibility)
        if cfg.proforma.rent_bedrooms:
            rooms = {**(made.rent_bedrooms or {}), **cfg.proforma.rent_bedrooms}
            made = replace(made, rent_bedrooms=rooms)
        return made

    def today_side() -> _TodayResult:
        """Compute today once, in a worker thread beside the scenarios' bill sides;
        today_core gets the side and its fields as soon as they exist."""
        try:
            return _today_side()
        except BaseException as e:
            if not today_core.done():  # a fee basis thread must never wait forever
                today_core.set_exception(e)
            raise

    coverage: dict[str, dict[str, Any]] = {}
    resid_codes = cast(
        tuple[str, ...], setting_values(assumption_set)["residential_use_codes"]
    )

    def _today_side() -> _TodayResult:
        own = _Clock()
        resolved_today = resolve(
            None, baseline, parcels, cfg.adu_arm, index, cfg.utility_arm
        )
        own.tick("today: resolve")
        adu_codes = setting_values(assumption_set)["base_use_codes_adu"]
        adu_counts.update(
            adu_baseline(resolved_today, parcels, cast(tuple[str, ...], adu_codes))
        )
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
            hard,
            fee_ctx,
            deed,
            sales=sales,
            ins=ins,
        )
        today_core.set_result((side, resolved_today.today))
        src = resolved_today.sources
        if src is not None:  # V26-sobol (D-3.18): the coverage counts of today
            coverage.update(
                coverage_counts(
                    [src.kind(k) for k in COVERAGE_ZONING_FIELDS],
                    src.kind("parking_min_per_unit"),
                    side.pf[COVERAGE_FEE_OPTION].fee_complete,
                    np.asarray(parcels.column("co_no").to_numpy(), dtype=np.int64),
                    residential_mask(parcels, resid_codes),
                    numbers,
                )
            )
        setback_counts.update(setback_report(side.fits))
        if sales is not None:  # FI-31: today's option switch from the for-sale path
            before = _before_v14a(
                side, resolved_today.today, parcels, params, cfg, living, hard,
                fee_ctx, deed, sales, None, "today", ins,
            )  # fmt: skip
            switches.setdefault("today", {})["today"] = option_switch(
                side, before, county_fips, max_surplus
            )
        columns = _side_columns(side, False)
        # V04 near ties off the critical path: the side worker (review round 1).
        side_jobs.append(
            aside.submit(
                _feasible_ties, ties, "today", "today", side, co_no, parcel_ids
            )
        )
        own.tick("today: columns")
        return side, columns, own, resolved_today.today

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
    # Today's side and fields, set by today_side before it builds its columns.
    today_core: Future[tuple[_SideResult, Any]] = Future()
    # A fee basis scenario's own today.parquet is written here (review round 2).
    writer = ThreadPoolExecutor(max_workers=2, thread_name_prefix="b2p-basis-write")
    # Today's table and file hashes, set by the main thread once today.parquet is
    # written (perf round 4 of V14b): a basis today equal to it is copied, not encoded.
    today_file: Future[tuple[pa.Table, dict[str, str]]] = Future()

    def write_basis_today(folder: Path, table: pa.Table) -> dict[str, str]:
        """Write a scenario's own today.parquet; a table equal to today's (schema,
        metadata and values) is today.parquet's bytes, so those are copied instead of
        encoded again (speed only; the file and its hash are the same)."""
        base, hashes = today_file.result()
        if table.equals(base, check_metadata=True):
            shutil.copyfile(scratch / "today.parquet", folder / "today.parquet")
            return dict(hashes)
        return _write_today(folder, table)

    side_jobs: list[Future[Any]] = []
    basis_scenarios: list[str] = []  # V13: scenarios with their own today.parquet

    def basis_side(
        rf: RulesFile, today_job: "Future[_TodayResult]"
    ) -> tuple[_SideResult, dict[str, pa.Array], "Future[_BasisWrite]"] | None:
        """V13 D-1.20 benchmark 5: price the scenario's own today at its fee basis and
        write <scenario>/today.parquet, in its own thread as soon as today is done
        (beside the scenario's bill side); None when no parcel takes a basis."""
        resolved = resolve(
            rf, baseline, wide if rule_parcel_columns(rf) else parcels, cfg.adu_arm,
            index, cfg.utility_arm,
            references=references_for(rf, arm=cfg.reference_arm),
        )  # fmt: skip
        resolved = apply_scope(resolved, in_scope(rf, parcels))
        # Today's side is enough to price; its columns are joined only at the end, so
        # they build beside this pro forma (review round 2 of V14b, speed only).
        today, today_fields = today_core.result()
        rd = of_rules(rf)
        side = _fee_basis_today(
            today, today_fields, resolved.bill, parcels, params, cfg, living, hard,
            fee_ctx, deed, None if rd is None else rd.option_values(), sales, ins,
            out_of_scope_options(rf),
        )  # fmt: skip
        if side is None:
            return None
        # V14a: r_dev changes parking, so every pro forma column of today is its own.
        only = None if rd is not None else _FEE_COLUMNS
        own = _side_columns(side, False, only)
        side_jobs.append(
            aside.submit(_feasible_ties, ties, rf.id, "today", side, co_no, parcel_ids)
        )
        folder = scratch / rf.id
        folder.mkdir(exist_ok=True)
        # The join with today's columns, the table and its write run in the writer
        # (review round 2, perf round 4 of V14b): this pool thread is free as soon as
        # the scenario's own today side exists, and only the scenario's hashes wait.
        return side, own, writer.submit(basis_table, folder, today_job, side, own)

    def basis_table(
        folder: Path,
        today_job: "Future[_TodayResult]",
        side: _SideResult,
        own: dict[str, pa.Array],
    ) -> "_BasisWrite":
        """Return the hashes of a scenario's own today.parquet, written here, and its
        fingerprint as a side-worker future."""
        columns = {**today_job.result()[1], **own}
        own_table = _today_table(keys, side, columns, eff_millage)
        printed = aside.submit(numprint.table_print, own_table)
        return write_basis_today(folder, own_table), printed

    def one_scenario(
        rf: RulesFile,
        today_job: "Future[_TodayResult]",
        basis_job: "Future[Any] | None" = None,
    ) -> tuple[dict[str, Any], dict[str, str], dict[str, Any], _Clock]:
        """Compute and write one scenario in a worker thread with its own clock; the
        options table's fingerprint comes back as a side-worker future."""
        own = _Clock()
        p = f"{rf.id}: "
        rd = of_rules(rf)  # V14a D-1.43: benchmark 4's developer parking, else None
        out_opts = out_of_scope_options(rf)  # V27a-FIX: options the rules miss
        resolved = resolve(
            rf, baseline, wide if rule_parcel_columns(rf) else parcels, cfg.adu_arm,
            index, cfg.utility_arm,
            references=references_for(rf, arm=cfg.reference_arm),
        )  # fmt: skip
        scope = in_scope(rf, parcels)
        resolved = apply_scope(resolved, scope)
        own.tick(f"{p}resolve and scope")
        rf_cfg = elig_settings(rf)
        set_aside = set_aside_of(resolved.bill, county_fips)  # V19 D-1.21: or None
        if set_aside is not None:  # 2026-12-03: counties with no cap row are named
            share = np.asarray(resolved.bill["affordability_share"], dtype=np.float64)
            lost = np.isnan(set_aside.cap[:, 0]) & np.isfinite(share) & (share > 0)
            if lost.any():
                fips = sorted({str(f) for f in np.asarray(county_fips)[lost]})
                resolved.reference_flags[setaside.FLAG_KEY] = [
                    f"{f}: {setaside.NOT_MODELLED_TEXT}" for f in fips
                ]
        bill = _run_side(
            resolved,
            parcels,
            "bill",
            params,
            cfg,
            rf_cfg,
            living,
            own,
            p,
            hard,
            fee_ctx,
            deed,
            None if rd is None else rd.option_values(),
            sales,
            ins,
            set_aside,
            out_opts,
        )
        if sales is not None:  # FI-31: the bill side's option switch
            before = _before_v14a(
                bill, resolved.bill, parcels, params, cfg, living, hard, fee_ctx,
                deed, sales, None if rd is None else rd.option_values(), "bill", ins,
                set_aside, out_opts, resolved.today,
            )  # fmt: skip
            switches.setdefault(rf.id, {})["bill"] = option_switch(
                bill, before, county_fips, max_surplus
            )
        side_jobs.append(
            aside.submit(_feasible_ties, ties, rf.id, "bill", bill, co_no, parcel_ids)
        )
        rules = _parcel_rules(resolved, parcels.num_rows)
        today, today_columns, _, _ = today_job.result()
        own.tick(f"{p}wait for today")
        # V13 D-1.20 benchmark 5: a fee basis prices this scenario's own today.
        basis = None if basis_job is None else basis_job.result()
        if basis is not None:
            today, own_columns, basis_write = basis
            today_columns = {**today_columns, **own_columns}
            if any(r.field == FEE_BASIS for r in rf.rules):
                basis_scenarios.append(rf.id)
            own.tick(f"{p}wait for today with the fee basis")
        table = _options_table(
            keys, scope, today, today_columns, bill, rules, millage, eff_millage
        )
        content = {"scenario": rf.id, **_funnel_json(scope, today, bill)}
        own.tick(f"{p}funnel and table")
        table_fp = aside.submit(numprint.table_print, table)  # beside the write
        folder = scratch / rf.id
        folder.mkdir(exist_ok=basis is not None)
        hashes = _write_scenario(folder, table, content)
        fp = {
            f"{rf.id}/options.parquet": table_fp,
            f"{rf.id}/funnel.json": numprint.json_print(content),
        }
        if basis is not None:  # the scenario's own today.parquet (benchmarks 4, 5)
            made, basis_fp = basis_write.result()
            hashes.update(made)
            fp[f"{rf.id}/today.parquet"] = basis_fp
        if rd is not None:  # V14a: the r_dev terms the draws re-price with
            made, printed = _write_rdev(
                folder, rd, rf, bill, today, params, cfg.proforma
            )
            hashes.update(made)
            fp.update({f"{rf.id}/{name}": v for name, v in printed.items()})
        own.tick(f"{p}write")
        own.tick(f"{p}fingerprint")
        info = _scenario_info(rf, resolved)
        if set_aside is not None:  # V25: does the cap rent lower rent, per county
            info["set_aside_rent"] = _set_aside_rent(
                set_aside, resolved.bill["affordability_share"], parcels, county_fips,
                int(params["bedrooms_multi"]),
            )  # fmt: skip
        return info, hashes, fp, own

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
        # V13: a scenario whose rules set a fee basis (benchmark 5) prices its own
        # today in one more thread, started now so it runs as soon as today is done.
        based = [
            rf
            for rf in loaded
            if any(r.field == FEE_BASIS for r in rf.rules) or of_rules(rf) is not None
        ]
        workers = SCENARIO_THREADS + 1 + len(based)
        with aside, writer, ThreadPoolExecutor(max_workers=workers) as pool:
            today_job = pool.submit(today_side)
            basis_jobs = {rf.id: pool.submit(basis_side, rf, today_job) for rf in based}
            jobs = [
                pool.submit(one_scenario, rf, today_job, basis_jobs.get(rf.id))
                for rf in loaded
            ]
            try:
                # The main thread would only wait here: hash the parcels meanwhile.
                parcels_hash = table_hash(raw)
                store_print, store_stamp = _store_print(snap, root)
                today, today_columns, own_today, _ = today_job.result()
                today_table = _today_table(keys, today, today_columns, eff_millage)
                outputs["today"] = _write_today(scratch, today_table)
                today_file.set_result((today_table, outputs["today"]))
            finally:
                if not today_file.done():  # a basis writer must never wait forever
                    today_file.set_exception(RuntimeError("today.parquet not written"))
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
        if timings is not None:  # V21 WP2: run order for the CLI print
            timings.update(clock.timings)
        manifest = {
            "run_id": run_id,
            "run_hash": run_id,
            "tree_hash": identity["tree_hash"],
            "methods": identity["methods"],
            "kind": "deterministic",
            "engine_version": __version__,
            "git_commit": git_commit(),
            "git_dirty": dirty.result(),  # V21 WP2: metadata, not in run_hash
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
            "residential_parcels": residential_parcels(
                parcels,
                co_no,
                numbers,
                cast(
                    tuple[str, ...],
                    setting_values(assumption_set)["residential_use_codes"],
                ),
            ),
            # V26-sobol (worklist row 2, D-3.18): z, f, p counts per county.
            "coverage_counts": coverage,
            "parcels": {
                "rows": parcels.num_rows,
                "hash": parcels_hash,
                "store": str(root / "b2p.duckdb"),
            },
            "lock_sha": lock_sha,
            "options": list(RUN_OPTIONS),
            "rent_columns": {o: today.pf[o].rent_column for o in RUN_OPTIONS},
            # V14b WP2 (D-1.18): what insurance this run uses, and its terms.
            "insurance_source": insurance_mod.insurance_source(ins_inputs),
            "insurance": insurance_report(
                ins_inputs,
                pro_forma_params(assumption_set),
                ins,
                [COUNTY_FIPS[n] for n in numbers],
            ),  # fmt: skip
            # V13 D-1.11: BPS hard cost per unit per county and class of this run.
            "hard_cost": hard_cost_report(
                hard_table, [COUNTY_FIPS[n] for n in numbers]
            ),
            # V13 D-1.16: the acquisition floor of every unit option.
            "acquisition": acquisition_report(sale_stats),
            # V14a D-1.44, A1-5a rows 5 and 12a: the SDF numbers of this run.
            "sales": sales_report(sale_stats),
            # V14a FI-31: option-switch share per scenario (benchmark), side, county
            # and valuation path of the chosen option; {} without SDF data.
            "option_switch": sorted_tree(switches),  # V21: threads fill it
            # V13 D-1.36: how the drawn cap rate moves value (the simulation reads it).
            "cap_fix": cap_fix_det(),
            # V14b D-1.17: the construction loan terms (the simulation reads them).
            "financing": financing_report(pro_forma_params(assumption_set)),
            # V13 D-1.20: fees per option and parcel from the impact-fees layer.
            "fees": {
                "source": "impact-fees layer rows of the run's counties (b2p.fees)",
                "rows": 0 if fee_rows is None else len(fee_rows.status),
                "missing_fallback": (
                    "none: a missing part is flagged (fee_complete, fee_missing); "
                    "the D-1.20 state same-purpose median is NOT FOUND (no state "
                    "rows)"
                ),
                "own_today": sorted(basis_scenarios),
            },
            # V11d (lead decision 2026-11-15): what the unit envelope leaves out.
            "envelope_known_limits": list(KNOWN_LIMITS),
            # V11e: why each parcel's footprint did or did not take the setback bound
            # today, and per unit option the parcels where the setbacks bind.
            "envelope_setbacks": dict(setback_counts),
            # V25 row 10 (D-1.40): per county the eligible lots by today's ADU status
            "adu_baseline": dict(adu_counts),
            # V11d WP4 part 2: parcels whose today values come from the D-1.40 class
            # pick (not their own district or code row) are PROXY, per cell.
            "baseline_sources": {
                "note": (
                    "PROXY: a parcel whose zone code is not one of the picked "
                    "district's codes and has no code row of its own takes the "
                    "class pick's values, labelled PROXY (D-1.40)"
                ),
                "cells": pick_summary(baseline, index),
            },
            "columns_note": (
                "unsuffixed numbers are under the bill, _today is today; "
                "today.parquet holds every today column, row for row with each "
                "<scenario>/options.parquet; a scenario with a fee basis "
                "(benchmark 5) also writes <scenario>/today.parquet, its today "
                "priced at that basis"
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
            "timings_s": sorted_tree(clock.timings),  # V21: threads fill it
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
    return final, raw
