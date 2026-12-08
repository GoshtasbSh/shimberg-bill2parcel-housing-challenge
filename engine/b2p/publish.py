"""Write the static judged site (WD-4, ARCH-19, 06-DESIGN D-2.3): each project's
published_run_id only, plus the published-bills list. While k is null in
assumptions/publish.yaml every publish is refused before anything is read or
written. Session V27 (WP1b core) made it; WP1c adds the run payload: each published
run goes out as runs/<run_id>/run.json, the run part of the export (methods map,
Figures, Variants run ledger) built from the job's own Figures, so the site serves
byte for byte what the job computed, with the run's fit notes (V21: classes that add
0 units in some draws) beside them; a 2.x run without its beta sweep is refused (V21
lead condition 2) and a 2.x run's sweep goes out as beta_sweep.json, the run's bytes,
sha checked (lead decision 2026-11-22), and a run whose manifest lists its place
unit (V30 A2-10) ships it as places_unit.json the same way, since the public page has
no API loader. `make publish` calls the b2p publish CLI. Session V23 (deploy) stamps
each run's data kind (data_kind_of) and refuses a synthetic run unless
allow_synthetic is set, so a synthetic run never goes out looking real."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import secrets
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from b2p.grid_export import (
    CONFIG_PATH,
    RUN_BYTES_MAX,
    ExportRefused,
    dumps,
    load_config,
    run_bundle,
)
from b2p.io import atomic_write, move_dir_new, swap_dir
from b2p.personal import StoreSets, personal_data, store_hit, store_values

# Site layout (lead decision Q5, one constant set shared with V28's static adapter).
BILLS_FILE = "bills.json"
MANIFEST_FILE = "publish.json"
RUNS_DIR = "runs"
SOURCE_FILE = "source.json"
RUN_FILE = "run.json"
# V30's b2p.places.PLACE_UNIT_FILE (a test pins the two equal).
PLACES_UNIT_FILE = "places_unit.json"
SITE_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_LOCK_SHA = re.compile(r"[0-9a-f]{64}")
DATA_KINDS = ("real", "synthetic")


def data_kind_of(lock_sha: object) -> str:
    """Return "real" only for a run whose store was built from a data.lock (its
    manifest names the lock sha), else "synthetic": the synthetic sample store, a test
    store and a legacy store have no lock, so none can be shown as real."""
    return (
        "real"
        if isinstance(lock_sha, str) and _LOCK_SHA.fullmatch(lock_sha)
        else "synthetic"
    )


# Files one published run adds under runs/<run_id>/, as {relative name: bytes}; the
# default is run_payload (WP1c). Lever grids join it when they exist (V25 WP3).
RunFiles = Callable[[str, Path, int | None], Mapping[str, bytes]]


@dataclass(frozen=True)
class Published:
    """One project's published run, read from its project.json."""

    project_id: str
    title: str
    label: str
    run_id: str
    folder: Path


@dataclass(frozen=True)
class PublishResult:
    """What a publish wrote: the site folder, k (None while unset: no 1 km grid) and
    the run ids in project-id order."""

    out: Path
    k: int | None
    run_ids: tuple[str, ...]


def _checked_id(value: object, what: str, where: Path) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value) or value in {".", ".."}:
        raise ExportRefused(f"refused: bad {what} {value!r} in {where}")
    return value


def select_published(workspace: Path) -> list[Published]:
    """Return every project with a published_run_id, in project-id order. Refuse a bad
    id or a published run whose folder is missing (never publish half a site)."""
    root = workspace / "projects"
    if not root.is_dir():
        raise ExportRefused(f"refused: no projects folder in {workspace}")
    out: list[Published] = []
    for path in sorted(root.glob("*/project.json")):
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            raise ExportRefused(f"refused: unreadable {path}: {err}") from None
        if not isinstance(data, dict):
            raise ExportRefused(f"refused: {path} is not a JSON object")
        run_id = data.get("published_run_id")
        if run_id is None:
            continue
        pid = _checked_id(data.get("id"), "project id", path)
        if pid != path.parent.name:
            raise ExportRefused(f"refused: project id {pid!r} is not its folder name")
        rid = _checked_id(run_id, "run id", path)
        folder = path.parent / "runs" / rid
        if not folder.is_dir():
            raise ExportRefused(
                f"refused: project {pid!r} publishes run {rid!r}, but its folder is "
                "missing"
            )
        out.append(
            Published(
                pid, str(data.get("title", "")), str(data.get("label", "")), rid, folder
            )
        )
    return out


def _leaf(base: Path, name: str, what: str, run: str) -> bytes:
    """Read base/name once, refusing a leaf that is a link or resolves outside base
    (lead checker H1). Only the leaf is checked, so a linked run or sweep folder (the
    publish bench links them) still publishes. OSError passes to the caller."""
    p = base / name
    if p.is_symlink() or not p.resolve().is_relative_to(base.resolve()):
        raise ExportRefused(
            f"refused: the {what} of run {run!r} is a link or leaves its folder"
        )
    return p.read_bytes()


# WP1c (D-4.12, V25 WP3 part 6 file contract): the slider points of the judged site.
LEVERS_INDEX = "levers.json"
CLAUSES_INDEX = "clauses.json"
AMEND_DIR = "amendments"  # api/b2p_api/amend.AMEND_DIR (V25 file contract)
AMEND_RECORD = "amendment.json"  # written last: a level without it is unfinished
AMEND_FIGURE = "figure.json"
AMEND_SCHEMA = "b2p.amendment/1"
POINTS_NOTE = "exact pre-computed points; other values need the workbench"


def _json_of(base: Path, name: str, what: str, run: str) -> tuple[bytes, Any]:
    body = _leaf(base, name, what, run)
    try:
        return body, json.loads(body)
    except ValueError:
        raise ExportRefused(
            f"refused: the {what} {base.name}/{name} of run {run!r} is not JSON"
        ) from None


# api/b2p_api/app.SAMPLE_LABEL: a project made on the synthetic sample store carries
# this label (store.create_project), so its run's points must carry synthetic: true.
SAMPLE_LABEL = "synthetic sample (illustrative)"
# the app's id rule for lever and clause ids (app/src/data/points.ts SLUG)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _synthetic_of(folder: Path) -> bool:
    """Whether the run's project was made on the synthetic sample store (its
    project.json label, <project>/runs/<run>); False when it cannot be read."""
    try:
        meta = json.loads((folder.parents[1] / "project.json").read_bytes())
    except (OSError, ValueError, IndexError):
        return False
    return isinstance(meta, dict) and meta.get("label") == SAMPLE_LABEL


def _nameable(level: float) -> bool:
    """Whether the app can name the level's file exactly (points.ts pyFloat: repr
    without an exponent, so 0 or 1e-4 <= |level| < 1e16, finite, not -0.0)."""
    if not math.isfinite(level) or math.copysign(1.0, level) < 0 and level == 0:
        return False
    return level == 0 or 1e-4 <= abs(level) < 1e16


def _point_key(folder: Path, levers_bytes: bytes, synthetic: bool) -> dict[str, Any]:
    """levers.saved_point's key of the run's points (the fields levers._key reads:
    run_hash and lock_sha of the manifest, the levers file sha, the store stamp);
    engine/tests/test_publish_levers.py pins it equal to levers._key."""
    manifest = json.loads((folder / "manifest.json").read_bytes())
    return {
        "run_hash": manifest.get("run_hash"),
        "lock_sha": manifest.get("lock_sha"),
        "levers_sha": hashlib.sha256(levers_bytes).hexdigest(),
        "synthetic": bool(synthetic),
    }


def _lever_files(folder: Path, run_hash: str, synthetic: bool) -> dict[str, bytes]:
    """The run's baked lever points (V25 levers.bake, <run>/levers/points/<lever>/
    <level>.json), each unchanged, plus levers.json: per lever its registered levels
    that go out, in levers.yaml order, and its default. A point goes out only when
    levers.saved_point accepts it (made from this run, its data.lock, this levers file
    and the run's synthetic stamp, checker A1); a stale one is left out, and out of the
    index. A folder or file that is not a registered lever or level of this run, a
    link, or a point whose body names another run, lever or level is refused. The
    refusal record (refused.json) and .tmp- files of an atomic write are skipped."""
    from b2p import levers  # lazy: keeps the CLI start light

    root = folder / levers.POINTS_DIR
    if not root.is_dir():
        return {}
    run = folder.name
    levers_file = levers.LEVERS_FILE  # read at call time (tests patch it)
    levers_bytes = levers_file.read_bytes()
    table = levers.load_levers(levers_file)
    # built once for every point: 10 points 5.9 ms with saved_point's own manifest
    # read and levers sha per point, 3.9 ms with this (bench, V27)
    key = _point_key(folder, levers_bytes, synthetic)
    out: dict[str, bytes] = {}
    index = []
    for lever_dir in sorted(root.iterdir()):
        if lever_dir.name == levers.REFUSED_FILE or lever_dir.name.startswith(".tmp-"):
            continue
        lever = table.get(lever_dir.name)
        if lever is None or lever_dir.is_symlink() or not lever_dir.is_dir():
            raise ExportRefused(
                f"refused: the lever point folder {lever_dir.name!r} of run {run!r} "
                "is not a registered lever"
            )
        names = {f"{float(level)!r}.json": float(level) for level in lever.levels}
        have: set[float] = set()
        for p in sorted(lever_dir.iterdir()):
            if p.name.startswith(".tmp-"):
                continue  # an atomic write in progress or left by a crash
            if p.name not in names or (p.is_dir() and not p.is_symlink()):
                raise ExportRefused(
                    f"refused: the lever point {lever_dir.name}/{p.name} of run "
                    f"{run!r} is not a registered level"
                )
            body, point = _json_of(lever_dir, p.name, "lever point", run)
            answers = point.get("answers") if isinstance(point, dict) else None
            if not (
                isinstance(point, dict)
                and point.get("schema") == levers.POINT_SCHEMA
                and point.get("run_hash") == run_hash
                and point.get("lever") == lever_dir.name
                and point.get("level") == names[p.name]
                and isinstance(answers, dict)
                and answers.get("run_hash") == run_hash
            ):
                raise ExportRefused(
                    f"refused: the lever point {lever_dir.name}/{p.name} is not a "
                    f"point of run {run!r}"
                )
            saved = levers.saved_point(folder, lever_dir.name, names[p.name], key=key)
            if saved is None:
                continue  # stale: another levers file, data.lock or store stamp
            if saved != body:
                raise ExportRefused(
                    f"refused: the lever point {lever_dir.name}/{p.name} of run "
                    f"{run!r} changed while it was read"
                )
            out[f"{levers.GRID_DIR}/{lever_dir.name}/{p.name}"] = _point_out(
                body, point
            )
            have.add(names[p.name])
        if have:
            index.append(
                {
                    "lever": lever_dir.name,
                    "levels": [float(x) for x in lever.levels if float(x) in have],
                    "default": lever.default,
                }
            )
    if out:
        out[LEVERS_INDEX] = dumps(
            {"run_hash": run_hash, "note": POINTS_NOTE, "levers": index}
        )
    return out


def _point_out(body: bytes, point: dict[str, Any]) -> bytes:
    """The bytes of a lever point that go out: unchanged for a run of one county; for
    a run of several counties its state Figures only. The site reads only a point's
    state difference Figure (app/src/workbench/levers.ts pointOf), and with every
    county's Figures a 67-county run's points alone came to about 24 MB, near the 25 MB
    run cap (ARCH-19; estimate from the Clay run, 2026-12-08). The run file keeps
    every county's Figures."""
    answers = point["answers"]
    figures = answers.get("figures")
    if not isinstance(figures, list):
        return body
    counties = {f.get("county_fips") for f in figures
                if isinstance(f, dict) and f.get("level") == "county"}  # fmt: skip
    if len(counties) <= 1:
        return body
    kept = [
        f for f in figures if not (isinstance(f, dict) and f.get("level") == "county")
    ]
    return dumps(point | {"answers": answers | {"figures": kept}})


def _clause_files(
    folder: Path, run_hash: str, lock_sha: str | None, synthetic: bool
) -> dict[str, bytes]:
    """The run's finished clause levels (V25 amend: <run>/amendments/<rule>/<level>/
    with amendment.json written last), each figure.json unchanged as
    clauses/<rule>/<level>.json, plus clauses.json: per clause its field, the bill's
    own value, the finished levels and the affected counties. A level folder without
    amendment.json is unfinished and skipped, and so is a level made on another
    data.lock or store stamp (stale) or one the app cannot name exactly (_nameable);
    a rule id that is not the app's slug, a level of another run, a record of another
    schema, a figure that does not match its record or is not an amended Figure is
    refused."""
    from b2p.clauses import AmendedFigure  # lazy: keeps the CLI start light

    root = folder / AMEND_DIR
    if not root.is_dir():
        return {}
    run = folder.name
    out: dict[str, bytes] = {}
    index: dict[str, dict[str, Any]] = {}
    for record_path in sorted(root.glob(f"*/*/{AMEND_RECORD}")):
        level_dir = record_path.parent
        rule = level_dir.parent.name
        if not _SLUG.fullmatch(rule):
            raise ExportRefused(f"refused: bad clause rule id {rule!r} in {level_dir}")
        what = "clause level"
        _, rec = _json_of(level_dir, AMEND_RECORD, what, run)
        body, _ = _json_of(level_dir, AMEND_FIGURE, what, run)
        try:
            fig = AmendedFigure.model_validate_json(body)
        except ValueError:
            raise ExportRefused(
                f"refused: the clause level {rule}/{level_dir.name} of run {run!r} "
                "has no amended Figure"
            ) from None
        ok = (
            isinstance(rec, dict)
            and rec.get("schema") == AMEND_SCHEMA
            and rec.get("base_run_hash") == run_hash == fig.base_run_hash
            and rec.get("rule_id") == rule == fig.rule_id
            and isinstance(rec.get("level"), (int, float))
            and float(rec["level"]) == fig.level
            and f"{fig.level!r}" == level_dir.name
        )
        if not ok:
            raise ExportRefused(
                f"refused: the clause level {rule}/{level_dir.name} is not a level "
                f"of run {run!r}"
            )
        if not _nameable(fig.level):
            continue  # the app could not name its file (points.ts pyFloat)
        if not (
            fig.lock_sha == lock_sha == rec.get("lock_sha")
            and fig.synthetic is synthetic
            and rec.get("synthetic") is synthetic
        ):
            continue  # stale: made on another data.lock or store
        out[f"clauses/{rule}/{level_dir.name}.json"] = body
        entry = index.setdefault(
            rule,
            {"rule_id": rule, "field": fig.field, "default": fig.default,
             "levels": [], "affected": list(fig.affected)},
        )  # fmt: skip
        entry["levels"].append(fig.level)
    if out:
        rows = [{**e, "levels": sorted(e["levels"])} for _, e in sorted(index.items())]
        out[CLAUSES_INDEX] = dumps({"run_hash": run_hash, "clauses": rows})
    return out


def run_payload(project_id: str, folder: Path, k: int | None) -> Mapping[str, bytes]:
    """Return one published run's files: source.json and run.json, the run bundle
    (grid_export.run_bundle) of the job's Figures read by answers_from_run, dumped
    unchanged, plus the manifest's fit_notes (an empty list when every class fits),
    and for a 2.x run its beta_sweep.json, the sweep's bytes read once and checked
    against sweep.json's sha, and the place unit when the manifest's outputs list it,
    read once and checked against that sha. A 2.x run without its whole beta sweep or
    without a listed place unit
    (runs.require_sweep), a damaged run folder, a payload over RUN_BYTES_MAX or a real
    run made on a dirty tree (D-1.34) is refused."""
    del k  # the Figures carry no cell counts; the lever grids that do use it later
    from b2p.figure import answers_from_run  # lazy: keeps the CLI start light
    from b2p.manifests import load_run_manifest
    from b2p.runs import (
        BETA_SWEEP_FILE,
        SWEEP_MANIFEST,
        is_2x_run,
        require_sweep,
        sweep_folder,
    )

    try:
        answers = answers_from_run(folder)
        manifest = load_run_manifest(folder / "manifest.json")
        notes = list(manifest.fit_notes)
    except (OSError, ValueError) as err:
        raise ExportRefused(
            f"refused: run {folder.name!r} of project {project_id!r} is unreadable: "
            f"{type(err).__name__}"
        ) from None
    if data_kind_of(manifest.lock_sha) == "real" and manifest.git_dirty is True:
        # D-1.34 (V20-complete): no published number from uncommitted code. Unknown
        # (None: no git, or a run made before V21 WP2) is not proof of a dirty tree.
        raise ExportRefused(
            f"refused: run {folder.name!r} of project {project_id!r} was made on a "
            "dirty tree (uncommitted changes); commit them and run it again"
        )
    try:  # after the read, so a damaged manifest is refused as unreadable above
        require_sweep(folder)
    except ValueError as err:
        raise ExportRefused(str(err)) from None
    sweep: bytes | None = None
    v2 = is_2x_run(folder)
    if v2:
        # Read the body once and check it against sweep.json here too, so the bytes
        # published are the bytes whose sha was checked (no gap after require_sweep).
        where = sweep_folder(folder)
        try:
            meta = json.loads((where / SWEEP_MANIFEST).read_bytes())
            sweep = _leaf(where, BETA_SWEEP_FILE, "beta sweep", folder.name)
        except ExportRefused:  # a ValueError too: keep the link refusal's own words
            raise
        except (OSError, ValueError) as err:
            raise ExportRefused(
                f"refused: the beta sweep of run {folder.name!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        if meta.get("beta_sweep_sha256") != hashlib.sha256(sweep).hexdigest():
            raise ExportRefused(
                f"refused: the beta sweep of run {folder.name!r} does not match its "
                "sha; run `b2p run sweep` again"
            )
    unit: bytes | None = None
    unit_sha = manifest.outputs.get(PLACES_UNIT_FILE)
    if v2 and unit_sha is None:  # V30: every 2.x run writes and hashes its place unit
        raise ExportRefused(
            f"refused: 2.x run {folder.name!r} lists no place unit "
            f"({PLACES_UNIT_FILE}) in its manifest; run it again on this engine"
        )
    if unit_sha is not None:  # only a file the manifest vouches for goes out
        try:
            unit = _leaf(folder, PLACES_UNIT_FILE, "place unit", folder.name)
        except OSError as err:
            raise ExportRefused(
                f"refused: the place unit of run {folder.name!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        if hashlib.sha256(unit).hexdigest() != unit_sha:
            raise ExportRefused(
                f"refused: the place unit of run {folder.name!r} does not match the "
                "sha in its manifest"
            )
    figures = [f.model_dump(mode="json") for f in answers.figures]
    bundle = run_bundle(answers.run_hash, answers.methods, figures, [], [])
    bundle["fit_notes"] = notes  # V21: shown beside the headline, never dropped
    # The static site's shell and run units (V27 static adapter): the Figure schema
    # version, the county place list and the run's identity, all from the run itself.
    bundle["schema_version"] = answers.schema_version
    bundle["places"] = _county_places(figures, folder.name)
    kind = data_kind_of(manifest.lock_sha)
    bundle["run"] = {
        "run_hash": answers.run_hash,
        "run_id": manifest.run_id,
        "lock_sha": manifest.lock_sha,
        "data_kind": kind,
        "seed": manifest.seed,
        "engine_version": manifest.engine_version,
        "analyses": list(manifest.analyses),  # V26-analyses: the Reproduce page list
    }
    files = {
        SOURCE_FILE: dumps({"project_id": project_id, "data_kind": kind}),
        RUN_FILE: dumps(bundle),
    }
    if sweep is not None:
        files[BETA_SWEEP_FILE] = sweep
    if unit is not None:
        files[PLACES_UNIT_FILE] = unit
    synthetic = _synthetic_of(folder)
    files.update(_lever_files(folder, answers.run_hash, synthetic))
    files.update(_clause_files(folder, answers.run_hash, manifest.lock_sha, synthetic))
    files.update(_rules_files(manifest, answers.run_hash))
    size = sum(len(b) for b in files.values())
    if size > RUN_BYTES_MAX:
        raise ExportRefused(
            f"refused: run {folder.name!r} is {size} bytes, over the {RUN_BYTES_MAX} "
            "bytes per run cap (ARCH-19, 25 MB)"
        )
    return files


RULES_FILE = "rules.json"
LEDGER_FILE = "ledger.json"


def _rules_files(manifest: Any, run: str) -> dict[str, bytes]:
    """The run's rules and clause-ledger units (V27 item c, D-4.12): rules.json holds
    every rule of each rules file the manifest lists (role rules, in its order), read
    once and checked against the sha the run recorded, each with its rules_file id and
    scenario key; ledger.json the rows of each file's <stem>-clause-ledger.csv beside
    it (b2p.compiler.ledger), with its rules_file id, when one exists. A changed,
    missing or linked rules file, a linked ledger, a ledger whose header is not the
    ledger columns or a row naming a rule the file lacks is refused. No rules input:
    no files; no ledger beside any rules file, or any ledger without the sha the run
    recorded (manifest ledgers, V27 lead decision): no ledger.json."""
    import csv
    import io

    from b2p.compiler.ledger import COLUMNS, ledger_paths
    from b2p.download import data_dir
    from b2p.rules import RulesFile, parse_yaml
    from b2p.runs import resolve_input

    rules: list[dict[str, Any]] = []
    entries: list[dict[str, str]] = []
    inputs = [i for i in manifest.inputs if i.role == "rules"]
    if not inputs:
        return {}
    # V27 (lead decision 2026-11-22): a ledger ships only with the sha the run
    # recorded (manifest ledgers); one the run did not record, or with another sha,
    # leaves ledger.json out (the page says "not computed"), never unverified rows.
    recorded = manifest.ledgers or {}
    verified = True
    data = data_dir()
    for i in inputs:
        path = resolve_input(i.path, data)
        try:
            body = _leaf(path.parent, path.name, "rules file", run)
            if hashlib.sha256(body).hexdigest() != i.sha256:
                raise ExportRefused(
                    f"refused: the rules file {i.path!r} of run {run!r} changed since "
                    "the run (its sha differs from the manifest's)"
                )
            rf = RulesFile.model_validate(parse_yaml(body.decode("utf-8"), path.name))
        except ExportRefused:
            raise
        except (OSError, ValueError) as err:
            raise ExportRefused(
                f"refused: the rules file {i.path!r} of run {run!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        rules += [
            {**r.model_dump(mode="json"), "rules_file": rf.id, "scenario": str(i.key)}
            for r in rf.rules
        ]
        ledger, _ = ledger_paths(path)
        want = recorded.get(i.path)
        if not ledger.exists() and not ledger.is_symlink():
            verified = verified and want is None  # recorded but gone since the run
            continue
        try:
            raw = _leaf(ledger.parent, ledger.name, "clause ledger", run)
            if want is None or hashlib.sha256(raw).hexdigest() != want:
                verified = False  # written or edited after the run: never shipped
                continue
            text = raw.decode()
        except ExportRefused:
            raise
        except (OSError, ValueError) as err:
            raise ExportRefused(
                f"refused: the clause ledger of {i.path!r} is unreadable: "
                f"{type(err).__name__}"
            ) from None
        reader = csv.DictReader(io.StringIO(text))
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ExportRefused(
                f"refused: the clause ledger of {i.path!r} does not have the ledger "
                "columns (b2p.compiler.ledger)"
            )
        ids = {r.id for r in rf.rules}
        for row in reader:
            unknown = sorted(set(row["rule_ids"].split()) - ids)
            if unknown:
                raise ExportRefused(
                    f"refused: the clause ledger of {i.path!r} names rules its rules "
                    f"file lacks: {', '.join(unknown)}"
                )
            entries.append({**row, "rules_file": rf.id})
    files = {RULES_FILE: dumps({"run_hash": run, "rules": rules})}
    if entries and verified:
        files[LEDGER_FILE] = dumps({"run_hash": run, "entries": entries})
    return files


CLI_LABEL = "published with b2p publish-run"


def _slug_id(title: str) -> str:
    """<slug>-<6 hex> from the title's ASCII letters and digits (the API's project id
    rule, api/b2p_api/store.new_project_id), or p-<6 hex>."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    return f"{slug or 'p'}-{secrets.token_hex(3)}"


def add_published_run(
    workspace: Path,
    run: Path,
    project_id: str | None = None,
    title: str | None = None,
    label: str | None = None,
) -> tuple[str, str]:
    """Add a finished run folder (a CLI run or another workspace's) to a workspace
    project and mark it the project's published run, the way the API's publish route
    does; return (project id, run id). The run is checked as publish checks it (Figures
    readable, a 2.x run's sweep present and sha checked, listed files whole) before
    anything is written; it and its sweep folder are copied in, and project.json is
    replaced in one step. An archived run, a missing title for a new project or a
    different run already under the same id is refused. Every field the API owns is
    kept as it is."""
    from b2p.runs import SWEEP_MANIFEST, sweep_folder  # lazy: keeps the CLI start light

    if not run.is_dir():
        raise ExportRefused(f"refused: {run} is not a run folder")
    rid = _checked_id(run.name, "run id", run)
    run_payload(project_id or "check", run, 2)  # every publish check, nothing written
    root = workspace / "projects"
    if project_id is not None:
        pid = _checked_id(project_id, "project id", root)
        path = root / pid / "project.json"
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError) as err:
            raise ExportRefused(f"refused: unreadable {path}: {err}") from None
        if not isinstance(data, dict) or data.get("id") != pid:
            raise ExportRefused(f"refused: {path} is not project {pid!r}")
        if rid in data.get("archived_run_ids", []):
            raise ExportRefused(f"refused: run {rid!r} is archived in {pid!r}")
    else:
        if not title or not title.strip():
            raise ExportRefused("refused: a new project needs --title")
        pid = _slug_id(title)
        data = {
            "id": pid,
            "title": title.strip(),
            "created_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "label": label or CLI_LABEL,
            "published_run_id": None,
            "archived_run_ids": [],
        }
    runs_dir = root / pid / "runs"
    # (source, destination, the file that names its contents)
    copies = [(run, runs_dir / rid, "manifest.json")]
    if sweep_folder(run).is_dir():
        copies.append(
            (sweep_folder(run), runs_dir / sweep_folder(run).name, SWEEP_MANIFEST)
        )
    for src, dst, ident in copies:
        if dst.exists():
            same = (dst / ident).is_file() and (dst / ident).read_bytes() == (
                src / ident
            ).read_bytes()
            if not same:
                raise ExportRefused(f"refused: {dst} holds another run")
    runs_dir.mkdir(parents=True, exist_ok=True)
    for src, dst, _ in copies:
        if not dst.exists():
            tmp = dst.parent / f".{dst.name}.tmp-{secrets.token_hex(6)}"
            try:
                shutil.copytree(src, tmp, symlinks=False)
                move_dir_new(tmp, dst)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    data["published_run_id"] = rid
    atomic_write(root / pid / "project.json", json.dumps(data, indent=2) + "\n")
    return pid, rid


def _county_places(figures: list[dict[str, Any]], run: str) -> list[dict[str, str]]:
    """The run's counties as place-search entries, in FIPS order, named from the active
    state pack (states/fl.yaml: Census cb_2025 NAME, plus "County"). A county the pack
    does not list is refused, never shown under its code."""
    from b2p import states  # lazy: keeps the CLI start light

    names = {c.fips: c.name for c in states.active().counties}
    out = []
    for fips in sorted(
        {str(f["county_fips"]) for f in figures if f.get("level") == "county"}
    ):
        if fips not in names:
            raise ExportRefused(
                f"refused: run {run!r} has county {fips}, which the state pack "
                "does not list"
            )
        out.append({"kind": "county", "fips": fips, "name": f"{names[fips]} County"})
    return out


# publish.json's grid field while k is unset (lead decision 2026-11-22, item 3)
GRID_NOT_PUBLISHED = "not published: small-cell limit not set"


def _no_personal_data(
    name: str,
    data: bytes,
    where: str,
    store: StoreSets | None = None,
) -> None:
    found = personal_data(data)
    if found is None and store is not None:
        found = store_hit(data, store)
    if found is not None:
        raise ExportRefused(
            f"refused: {name} of {where} holds personal data ({found}); the site "
            "carries no names, addresses, parcel ids or contact details (D-2.3)"
        )


def _site(
    chosen: list[Published],
    k: int | None,
    shas: Mapping[str, Mapping[str, str]],
    kinds: Mapping[str, str],
) -> tuple[bytes, bytes]:
    bills = {
        "bills": [
            {
                "project_id": p.project_id,
                "title": p.title,
                "label": p.label,
                "run_id": p.run_id,
            }
            for p in chosen
        ]
    }
    manifest: dict[str, Any] = {
        "site_version": SITE_VERSION,
        "k": k,
        # lead decision 2026-11-22: k unset publishes every page but the 1 km grid
        **({"grid": GRID_NOT_PUBLISHED} if k is None else {}),
        "runs": [
            {
                "project_id": p.project_id,
                "run_id": p.run_id,
                "data_kind": kinds[p.run_id],
                "files": dict(shas[p.run_id]),
            }
            for p in chosen
        ],
    }
    return dumps(bills), dumps(manifest)


def _kind(files: Mapping[str, bytes]) -> str:
    """The data kind a run's source.json states; "synthetic" when it states none."""
    try:
        kind = json.loads(files[SOURCE_FILE]).get("data_kind")
    except (KeyError, ValueError, AttributeError):
        return "synthetic"
    return kind if kind in DATA_KINDS else "synthetic"


def _no_nesting(workspace: Path, out: Path) -> None:
    """Refuse an out folder that is, holds or sits inside the workspace: the swap
    replaces out whole, so it must never reach the projects it reads."""
    w, o = workspace.resolve(), out.resolve()
    if w == o or w.is_relative_to(o) or o.is_relative_to(w):
        raise ExportRefused(
            f"refused: the out folder {out} and the workspace {workspace} nest"
        )


def _replaceable(out: Path) -> bool:
    """True when out is absent, empty, or a site this module wrote."""
    if not out.exists():
        return True
    if not out.is_dir() or out.is_symlink():
        return False
    return (out / MANIFEST_FILE).is_file() or not any(out.iterdir())


def publish_site(
    workspace: Path,
    out: Path,
    config: Path = CONFIG_PATH,
    run_files: RunFiles | None = None,
    *,
    allow_synthetic: bool = False,
) -> PublishResult:
    """Write the site to out and return what was written. The order is the refusal
    contract: k first (below 2 refuses before the workspace is read; null publishes
    the site without the 1 km grid, publish.json saying so, lead decision 2026-11-22:
    ARCH-19's small-cell rule governs grid cells only, and any grid export still
    calls required_k), then the selection, then a full build in a sibling temp
    folder swapped in at the end, so a refusal or a crash never leaves half a site or
    touches the previous one. A synthetic run (data_kind_of; a run file set whose
    source.json states no known kind counts as synthetic) is refused unless
    allow_synthetic is set (V23). A real run made on a dirty tree is refused
    in run_payload (D-1.34)."""
    cfg = load_config(config)
    k = None if cfg.k is None else cfg.required_k()
    files_of = run_payload if run_files is None else run_files
    _no_nesting(workspace, out)
    if not _replaceable(out):
        raise ExportRefused(f"refused: {out} exists and is not a publish folder")
    chosen = select_published(workspace)
    seen: set[str] = set()
    for p in chosen:
        # casefold: on a case-insensitive disk (macOS default) Run-X and run-x are one
        # folder under runs/, so they count as the same id.
        key = p.run_id.casefold()
        if key in seen:
            raise ExportRefused(f"refused: run id {p.run_id!r} is published twice")
        seen.add(key)
    from b2p.download import data_dir

    store = store_values(data_dir())
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / f".{out.name}.tmp-{secrets.token_hex(6)}"
    try:
        tmp.mkdir()
        shas: dict[str, dict[str, str]] = {}
        kinds: dict[str, str] = {}
        for p in chosen:
            run_dir = tmp / RUNS_DIR / p.run_id
            run_dir.mkdir(parents=True)
            shas[p.run_id] = {}
            files = files_of(p.project_id, p.folder, k)
            kinds[p.run_id] = _kind(files)
            if kinds[p.run_id] != "real" and not allow_synthetic:
                raise ExportRefused(
                    f"refused: run {p.run_id!r} of project {p.project_id!r} is "
                    "synthetic (its store has no data.lock); publish it only with "
                    "--allow-synthetic (make publish PUBLISH_ALLOW_SYNTHETIC=1), and "
                    "never on the judged site"
                )
            for name, data in sorted(files.items()):
                target = (run_dir / name).resolve()
                if not target.is_relative_to(run_dir.resolve()):
                    raise ExportRefused(f"refused: run file {name!r} leaves its folder")
                _no_personal_data(name, data, f"run {p.run_id!r}", store)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                shas[p.run_id][name] = hashlib.sha256(data).hexdigest()
        bills, manifest = _site(chosen, k, shas, kinds)
        _no_personal_data(BILLS_FILE, bills, "the site", store)
        _no_personal_data(MANIFEST_FILE, manifest, "the site", store)
        (tmp / BILLS_FILE).write_bytes(bills)
        (tmp / MANIFEST_FILE).write_bytes(manifest)  # last: marks a complete site
        swap_dir(tmp, out)  # on a failed swap the previous site is put back
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return PublishResult(out, k, tuple(p.run_id for p in chosen))
