"""This module writes calibration.json next to a simulation run (b2p calibrate).

The file gathers what makes a run's ranges defensible: the take-up priors and the
studies behind them, the backtest of the today-side permits against the Census permits,
the zoning proxy accuracy per county, the limitations and the compiler accuracy. Every
run number is labeled with the run's geography ("Alachua sample" for an Alachua run).
reproduce ignores the file: it compares the manifest outputs only. Session 06 WP4 made
it; the Session 07 recheck made it read the compiler accuracy from the committed,
hash-checked evaluation (evidence/compiler-accuracy.json) without compiling anything.
V20-overlap reads the run's demand ceiling windows from the store (ceiling_windows),
refusing a store whose ceiling changed since the run, so the backtest leaves those
years out.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from b2p import ceiling
from b2p.assumptions import AssumptionSet, assumptions_hash, load_assumptions
from b2p.backtest import backtest, backtest_window, observed_permits
from b2p.compiler.evaluation import ARTIFACT, FIXTURES, fixture_hashes
from b2p.compiler.extract import PROMPT_VERSION
from b2p.download import REPO, data_dir
from b2p.evidence import EVIDENCE, load_evidence, priors_payload
from b2p.io import atomic_write
from b2p.manifests import CountyResult, InputHash, Level, RunManifest
from b2p.parcels_view import proxy_accuracy
from b2p.runs import canonical_bytes, ceiling_input_of, resolve_input
from b2p.store import COUNTY_FIPS, connect

OUT = "calibration.json"
STATEWIDE = frozenset(COUNTY_FIPS)  # DOR county numbers 11 to 77
NO_VERIFIED_ZONING = "no verified zoning"
NO_JOINS = "no parcel joins in the store; run b2p data build-store"
REGENERATE = "run make compiler-eval (b2p compiler-accuracy) and commit the file"


class CalibrateError(ValueError):
    """The run folder cannot be calibrated; nothing was written."""


def run_label(counties: list[int]) -> str:
    """Return "statewide" for all 67 counties, "Alachua sample" for Alachua alone,
    else "sample (N counties)", so a partial run is never read as the state."""
    chosen = set(counties)
    if chosen >= STATEWIDE:
        return "statewide"
    if chosen == {11}:
        return "Alachua sample"
    return f"sample ({len(chosen)} counties)"


def _file(run_dir: Path, name: str) -> Path:
    """Return run_dir/name; raise CalibrateError when it is missing or a link."""
    path = run_dir / name
    if path.is_symlink():
        raise CalibrateError(f"{path} is a symbolic link; refused")
    if not path.is_file():
        raise CalibrateError(f"{run_dir} has no {name}; is it a b2p run folder?")
    return path


def _manifest(run_dir: Path) -> RunManifest:
    if run_dir.is_symlink():
        raise CalibrateError(f"run folder {run_dir} is a symbolic link; refused")
    if not run_dir.is_dir():
        raise CalibrateError(f"run folder {run_dir} does not exist or is not a folder")
    path = _file(run_dir, "manifest.json")
    try:
        m = RunManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise CalibrateError(f"cannot read the run manifest {path}: {exc}") from exc
    if not m.counties or "counties.json" not in m.outputs:
        raise CalibrateError(f"{path} names no counties or no counties.json hash")
    return m


def _counties(run_dir: Path, m: RunManifest) -> list[CountyResult]:
    """Read counties.json; refuse it when its hash differs from the manifest's."""
    body = _file(run_dir, "counties.json").read_bytes()
    if hashlib.sha256(body).hexdigest() != m.outputs["counties.json"]:
        raise CalibrateError(f"{run_dir}/counties.json changed since run {m.run_id}")
    try:
        return [CountyResult.model_validate(r) for r in json.loads(body)]
    except ValueError as exc:
        raise CalibrateError(f"cannot read {run_dir}/counties.json: {exc}") from exc


def _assumptions(m: RunManifest, root: Path) -> AssumptionSet:
    """Load the run's assumption set; refuse a path outside the repo and data roots
    and a set whose hash differs from the one the run recorded."""
    named = [i for i in m.inputs if i.role == "assumptions"]
    if len(named) != 1:
        raise CalibrateError(f"run {m.run_id} must name exactly one assumption set")
    path = resolve_input(named[0].path, root).resolve()
    if not any(path.is_relative_to(r) for r in (REPO.resolve(), root.resolve())):
        raise CalibrateError(
            f"run {m.run_id}: assumption set {named[0].path} lies outside the repo "
            f"root and the data root; refused"
        )
    try:
        s = load_assumptions(path)
    except (OSError, ValueError) as exc:
        raise CalibrateError(f"cannot read the assumption set {path}: {exc}") from exc
    if assumptions_hash(s) != m.assumptions.hash:
        raise CalibrateError(
            f"the assumption set {named[0].path} changed since run {m.run_id}; "
            "make a new run first"
        )
    return s


def _today(m: RunManifest, rows: list[CountyResult]) -> dict[str, Level | None]:
    """Return the today-side level per county FIPS of the run's first scenario (the
    today side does not depend on the bill); None for a county with no estimate."""
    by_fips = {r.county_fips: r.today for r in rows if r.scenario == m.scenarios[0]}
    return {COUNTY_FIPS[n]: by_fips.get(COUNTY_FIPS[n]) for n in m.counties}


def ceiling_windows(
    con: Any, fips: list[str], recorded: InputHash | None
) -> dict[str, tuple[int, int]]:
    """Return the run's demand ceiling window per county (years the D-1.14 floor read),
    read from the store as the run read it. recorded is the run's ceilings input; None
    (a run that recorded none) gives no window. Raise CalibrateError when the store's
    ceilings no longer hash to it: the windows could differ from the run's."""
    if recorded is None:
        return {}
    found = ceiling.bases(con, fips)
    if ceiling_input_of(found).sha256 != recorded.sha256:
        raise CalibrateError(
            "the store's demand ceiling changed since the run, so its ceiling window "
            "is not known; make a new run first"
        )
    return {f: b.window for f, b in found.items() if b.window is not None}


def _backtest(
    m: RunManifest, s: AssumptionSet, rows: list[CountyResult], root: Path, label: str
) -> dict[str, Any]:
    first, last = backtest_window(s)
    modeled = _today(m, rows)
    import duckdb

    con = connect(root)
    try:
        found = con.execute(
            "SELECT (SELECT count(*) FROM duckdb_tables() WHERE table_name = "
            "'permits') + (SELECT count(*) FROM duckdb_views() WHERE view_name = "
            "'permits')"
        ).fetchone()
        has_permits = bool(found and found[0])
        observed = (
            observed_permits(con, sorted(modeled), first, last) if has_permits else {}
        )
        recorded = next((i for i in m.inputs if i.role == "ceilings"), None)
        windows = ceiling_windows(con, sorted(modeled), recorded)
    except duckdb.Error as exc:
        raise CalibrateError(f"cannot read the permits in the store: {exc}") from exc
    finally:
        con.close()
    result = backtest(
        modeled, m.horizon_years, observed, first, last, label, m.outcome_metric,
        windows,
    )  # fmt: skip
    result["scenario"] = m.scenarios[0]
    result["permits_layer"] = "present" if has_permits else "missing from the store"
    return result


def _proxy(m: RunManifest, root: Path, label: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for co_no in m.counties:
        try:
            got = proxy_accuracy(root, co_no)
        except ValueError:
            rows.append({"co_no": co_no, "reason": NO_JOINS})
            continue
        if got["compared"] == 0:
            rows.append({"co_no": co_no, "reason": NO_VERIFIED_ZONING})
        else:
            rows.append(got)
    return {"counties": rows, "label": label}


def read_compiler_accuracy(
    path: Path, fixtures: Path
) -> tuple[dict[str, Any] | None, str]:
    """Return the committed compiler evaluation and its note, or None and the reason
    when the file is missing, unreadable or stale (its gold, recordings, sources or
    prompt version differ from this checkout), so a stale file never shows numbers."""
    if path.is_symlink() or not path.is_file():
        return None, f"no compiler evaluation at {path.name}; {REGENERATE}"
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        recorded, prompt = body["hashes"], body["prompt_version"]
        provider = body["provider"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return None, f"cannot read {path.name} ({type(exc).__name__}); {REGENERATE}"
    try:
        current = fixture_hashes(fixtures)
    except (OSError, ValueError) as exc:
        why = type(exc).__name__
        return None, f"compiler gold fixtures not found or unreadable ({why})"
    changed = sorted(
        k
        for k in current
        if not isinstance(recorded, dict) or recorded.get(k) != current[k]
    )
    if changed:
        return None, (
            f"{path.name} is stale: the {', '.join(changed)} changed since it was "
            f"written; {REGENERATE}"
        )
    if prompt != PROMPT_VERSION:
        return None, (
            f"{path.name} is stale: prompt {prompt} is not the current prompt "
            f"{PROMPT_VERSION}; {REGENERATE}"
        )
    named = "" if f"prompt {prompt}" in str(provider) else f", prompt {prompt}"
    return body, (
        f"{provider}{named}, replayed offline (no live endpoint call); read from "
        f"{path.name}, whose "
        "gold, recordings and sources hashes match this checkout. It scores the "
        "compiler on its gold fixtures and does not depend on the run."
    )


def _write(run_dir: Path, body: bytes) -> Path:
    """Write body to run_dir/OUT whole (b2p.io.atomic_write)."""
    final = run_dir / OUT
    atomic_write(final, body)
    return final


def calibrate(
    run_dir: Path,
    data: Path | None = None,
    evidence: Path = EVIDENCE,
    *,
    compiler_eval: Path = ARTIFACT,
    fixtures: Path = FIXTURES,
) -> Path:
    """Write run_dir/calibration.json and return its path.

    Raise CalibrateError (nothing written) for a folder that is missing, a link, or
    lacks manifest.json or counties.json, for results or assumptions changed since the
    run, and for an unreadable store or evidence library.
    """
    m = _manifest(run_dir)
    rows = _counties(run_dir, m)
    root = (data or data_dir()).resolve()
    s = _assumptions(m, root)
    try:
        lib = load_evidence(evidence)
        priors = priors_payload(lib, s)
    except (OSError, ValueError) as exc:
        raise CalibrateError(f"cannot read the evidence library: {exc}") from exc
    label = run_label(m.counties)
    try:
        back = _backtest(m, s, rows, root, label)
        proxy = _proxy(m, root, label)
    except FileNotFoundError as exc:
        raise CalibrateError(str(exc)) from exc
    except ValueError as exc:
        raise CalibrateError(f"run {m.run_id}: {exc}") from exc
    compiler, compiler_note = read_compiler_accuracy(compiler_eval, fixtures)
    content = {
        "run_id": m.run_id,
        "label": label,
        "evidence_version": lib.version,
        "priors": priors,
        "backtest": back,
        "proxy_accuracy": proxy,
        "compiler_accuracy": compiler,
        "compiler_accuracy_note": compiler_note,
        "limitations": [x.model_dump(mode="json") for x in lib.limitations],
        "studies": [
            {"id": x.id, "title": x.title, "tag": x.tag, "url": str(x.url)}
            for x in lib.studies
        ],
    }
    return _write(run_dir, canonical_bytes(content))
