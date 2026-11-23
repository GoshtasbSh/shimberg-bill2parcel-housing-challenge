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
no API loader. `make publish` calls the b2p publish CLI."""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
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


def run_payload(project_id: str, folder: Path, k: int | None) -> Mapping[str, bytes]:
    """Return one published run's files: source.json and run.json, the run bundle
    (grid_export.run_bundle) of the job's Figures read by answers_from_run, dumped
    unchanged, plus the manifest's fit_notes (an empty list when every class fits),
    and for a 2.x run its beta_sweep.json, the sweep's bytes read once and checked
    against sweep.json's sha, and the place unit when the manifest's outputs list it,
    read once and checked against that sha. A 2.x run without its whole beta sweep or
    without a listed place unit
    (runs.require_sweep), a damaged run folder or a payload over RUN_BYTES_MAX is
    refused."""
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
    bundle["run"] = {
        "run_hash": answers.run_hash,
        "run_id": manifest.run_id,
        "lock_sha": manifest.lock_sha,
        "seed": manifest.seed,
        "engine_version": manifest.engine_version,
    }
    files = {
        SOURCE_FILE: dumps({"project_id": project_id}),
        RUN_FILE: dumps(bundle),
    }
    if sweep is not None:
        files[BETA_SWEEP_FILE] = sweep
    if unit is not None:
        files[PLACES_UNIT_FILE] = unit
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


# Gate audit 4.6 (D-2.3: name fields dropped; phy_addr1, homestead and state_par_id
# internal only): what no published file may hold. The site carries Figures, rules and
# counts, so a hit is a leak. A method id (smooth_max@2.0.0) is not an email: the
# domain must end in letters. Parcel ids are the DOR NAL form 00000-000-000 (or 11
# digits under a parcel key); street addresses are the NAL upper-case or a mixed-case
# form. With the parcel store present, its own ids and phy_addr1 values are checked too.
_NANP = r"[2-9]\d{2}"  # a North American area code or exchange never starts 0 or 1
_SUFFIX = (
    "ST|STREET|AVE|AVENUE|RD|ROAD|DR|DRIVE|BLVD|BOULEVARD|LN|LANE|CT|COURT|WAY|TER|"
    "TERRACE|PL|PLACE|CIR|CIRCLE|HWY|HIGHWAY|PKWY|PARKWAY|LOOP|TRL|TRAIL"
)
# Words that open a measure or a phrase, never a street name: "20 PERCENT OF THE AREA
# ST", "5 MILE WAY", "4 LANE ROAD" are ordinary text (lead checker 2026-11-22).
_NOT_A_NAME = (
    "PERCENT|PER|OF|THE|AND|OR|FOR|TO|IN|ON|AT|BY|A|AN|MILE|MILES|FOOT|FEET|ACRE|ACRES|"
    "STORY|STORIES|UNIT|UNITS|YEAR|YEARS|DAY|DAYS|LANE|LANES|PERSON|PERSONS"
)
_WORD = rf"(?!(?i:{_NOT_A_NAME})\b)(?:\d+(?i:st|nd|rd|th)|[A-Z][a-z]+|[A-Z]{{2,}})"
_PERSONAL_TEXT = {
    "email": re.compile(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w.])"
    ),
    # 352-555-0147, (352) 555-0147, (352)555-0147, 1-352-..., +1-352-..., and a bare
    # 3525550147 only when no digit, letter or dash touches it (never inside a hash)
    "phone number": re.compile(
        rf"(?<![\w.+-])(?:\+?1[ .-]?)?(?:\({_NANP}\) ?|{_NANP}[ .-]){_NANP}[ .-]\d{{4}}"
        rf"(?![\w-])|(?<![\w.+-]){_NANP}{_NANP}\d{{4}}(?![\w-])"
    ),
    # the DOR NAL form 00000-000-000, with a letter suffix, also after id_ or similar
    "parcel id": re.compile(r"(?<![A-Za-z0-9-])\d{5}-\d{3}-\d{3}[A-Za-z]?(?![\w-])"),
    # NAL upper case (3609 NW 108TH BLVD) or mixed case (3609 NW 108th Blvd), with an
    # abbreviated or full suffix (100 MAIN STREET, 12 OAK DRIVE)
    "street address": re.compile(
        rf"(?<![\w.,])\d{{1,6}} (?:(?:[NSEW]|NE|NW|SE|SW|North|South|East|West|NORTH|"
        rf"SOUTH|EAST|WEST) )?{_WORD}(?: {_WORD}){{0,3}} "
        rf"(?:{_SUFFIX}|{_SUFFIX.title()})\.?(?![\w-])"
    ),
}
# Keys are compared by token (split on _ - . space and case, lead checker 2026-11-22),
# so a tenure figure (owner_occupied, renter_vs_owner) and mailing or gmail pass. A key
# is personal when it is one of these columns (DOR NAL OWN_*, PHY_*, PARCEL_ID, situs,
# mailing address) or an owner/own/phy/situs/mail token followed by a name, address,
# city, state or zip token.
_KEY_SPLIT = re.compile(r"[_\-.\s]+|(?<=[a-z])(?=[A-Z])")
_PERSONAL_KEYS = frozenset(
    {"owner", "owners", "parcel_id", "parcelid", "parcel_no", "parcel_number", "pin",
     "folio", "situs", "phyaddr", "phyaddr1", "phyaddr2", "ownaddr", "ownaddr1",
     "ownaddr2", "ownname", "email", "e_mail", "phone", "telephone", "street_address",
     "address", "addr"}
)  # fmt: skip
_PERSON_HEAD = frozenset({"owner", "owners", "own", "phy", "situs", "mail", "mailing"})
_PERSON_FIELD = frozenset(
    {"name", "names", "addr", "addr1", "addr2", "address", "city", "state", "zip",
     "zipcd", "zipcode", "street", "phone", "email"}
)  # fmt: skip
_PARCEL_TOKENS = frozenset({"parcel", "parcels", "pin", "folio"})
_NODASH_ID = re.compile(r"\d{11}[A-Za-z]?")


def _key_tokens(key: str) -> list[str]:
    return [t for t in _KEY_SPLIT.split(key.strip().strip('"')) if t]


def _personal_key(key: str) -> bool:
    tokens = [t.lower() for t in _key_tokens(key)]
    if "_".join(tokens) in _PERSONAL_KEYS:
        return True
    for i, t in enumerate(tokens):
        if t in _PERSON_HEAD and any(u in _PERSON_FIELD for u in tokens[i + 1 :]):
            return True
    return False


def _walk(obj: Any) -> tuple[set[str], bool]:
    """The keys of a parsed JSON value, and whether a parcel-ish key holds an
    11-digit DOR parcel id written without dashes."""
    keys: set[str] = set()
    nodash = False
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                keys.add(str(k))
                if isinstance(v, str | int) and not isinstance(v, bool):
                    tokens = {t.lower() for t in _key_tokens(str(k))}
                    if tokens & _PARCEL_TOKENS and _NODASH_ID.fullmatch(str(v)):
                        nodash = True
                stack.append(v)
        elif isinstance(o, list):
            stack.extend(o)
    return keys, nodash


def _parsed(text: str) -> list[Any] | None:
    """The file as JSON, else as JSON lines, else None."""
    try:
        return [json.loads(text)]
    except ValueError:
        pass
    lines = [line for line in text.splitlines() if line.strip()]
    try:
        return [json.loads(line) for line in lines] if len(lines) > 1 else None
    except ValueError:
        return None


def personal_data(data: bytes) -> str | None:
    """What personal data a published file holds (gate audit 4.6), or None: an email,
    phone number, parcel id or street address in its text, or a key (JSON, JSON lines
    or a CSV header) named like an owner, parcel id, situs, physical or mailing
    address column. The kind and the offset or key class are named, never the value."""
    text = data.decode("utf-8", errors="replace")
    for kind, pattern in _PERSONAL_TEXT.items():
        found = pattern.search(text)
        if found is not None:
            return f"{kind} at byte offset {found.start()}"
    docs = _parsed(text)
    keys: set[str] = set()
    if docs is None:
        header = text.split("\n", 1)[0]
        keys = set(header.split(",")) if "," in header else set()
    for doc in docs or []:
        found_keys, nodash = _walk(doc)
        if nodash:
            return "a parcel id without dashes under a parcel key"
        keys |= found_keys
    if any(_personal_key(k) for k in keys):
        return "a key named like an owner, parcel id, situs or mailing column"
    return None


# The exact check (lead checker 2026-11-22): when the parcel store is present at
# publish, no published file may hold one of its parcel ids (any table, any form the
# table stores) or one of its NAL phy_addr1 values; with no store it is skipped.
_ID_TABLES = ("nal-dor", "sdf-dor", "parcels-fgio", "parcels-fgio-rest",
              "parcels-mapdata-dor")  # fmt: skip
_ID_TOKEN = re.compile(r"[0-9][0-9A-Za-z-]{5,}")
_ADDR_START = re.compile(r"(?<![0-9A-Z])\d{1,6} ")


_StoreKey = tuple[tuple[str, str, int, int], ...]


def _store_values(data: Path) -> tuple[frozenset[str], frozenset[str]] | None:
    """The parcel ids and phy_addr1 values of the store under data, or None when no
    store table is present. Read once per process while its files keep their size and
    mtime (a warm or repeat publish costs nothing; a changed file is read again)."""
    key: list[tuple[str, str, int, int]] = []
    for t in _ID_TABLES:
        for path in sorted((data / "current" / t).glob("co_no=*/part.parquet")):
            st = path.stat()
            key.append((t, str(path), st.st_size, st.st_mtime_ns))
    return _read_store(tuple(key)) if key else None


@functools.lru_cache(maxsize=2)
def _read_store(key: _StoreKey) -> tuple[frozenset[str], frozenset[str]]:
    import duckdb

    con = duckdb.connect()
    ids: set[str] = set()
    addrs: set[str] = set()
    for table, name, _, _ in key:
        path = Path(name)
        cols = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",
                                          [str(path)]).fetchall()}  # fmt: skip
        if "parcel_id" in cols:
            ids.update(
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT CAST(parcel_id AS VARCHAR) FROM "
                    "read_parquet(?) WHERE parcel_id IS NOT NULL",
                    [str(path)],
                ).fetchall()
            )
        if table == "nal-dor" and "phy_addr1" in cols:
            addrs.update(
                " ".join(str(r[0]).upper().split())
                for r in con.execute(
                    "SELECT DISTINCT phy_addr1 FROM read_parquet(?) WHERE "
                    "phy_addr1 IS NOT NULL",
                    [str(path)],
                ).fetchall()
            )
    con.close()
    # an address needs a house number and a name (a bare "0" or "UNKNOWN" is no one's)
    keep = {a for a in addrs if _ADDR_START.match(a + " ") and len(a) >= 6}
    return frozenset(i for i in ids if len(i) >= 6), frozenset(keep)


def _store_hit(data: bytes, store: tuple[frozenset[str], frozenset[str]]) -> str | None:
    ids, addrs = store
    text = data.decode("utf-8", errors="replace")
    if any(t in ids for t in _ID_TOKEN.findall(text)):
        return "a parcel id of the parcel store"
    up = " ".join(text.upper().split())
    for m in _ADDR_START.finditer(up):
        words = up[m.start() : m.start() + 80].split(" ")
        for n in range(2, min(len(words), 9) + 1):
            if " ".join(words[:n]).rstrip('",;:.') in addrs:
                return "a phy_addr1 value of the parcel store"
    return None


def _no_personal_data(
    name: str,
    data: bytes,
    where: str,
    store: tuple[frozenset[str], frozenset[str]] | None = None,
) -> None:
    found = personal_data(data)
    if found is None and store is not None:
        found = _store_hit(data, store)
    if found is not None:
        raise ExportRefused(
            f"refused: {name} of {where} holds personal data ({found}); the site "
            "carries no names, addresses, parcel ids or contact details (D-2.3)"
        )


def _site(
    chosen: list[Published], k: int | None, shas: Mapping[str, Mapping[str, str]]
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
                "files": dict(shas[p.run_id]),
            }
            for p in chosen
        ],
    }
    return dumps(bills), dumps(manifest)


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
) -> PublishResult:
    """Write the site to out and return what was written. The order is the refusal
    contract: k first (below 2 refuses before the workspace is read; null publishes
    the site without the 1 km grid, publish.json saying so, lead decision 2026-11-22:
    ARCH-19's small-cell rule governs grid cells only, and any grid export still
    calls required_k), then the selection, then a full build in a sibling temp
    folder swapped in at the end, so a refusal or a crash never leaves half a site or
    touches the previous one."""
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

    store = _store_values(data_dir())
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / f".{out.name}.tmp-{secrets.token_hex(6)}"
    try:
        tmp.mkdir()
        shas: dict[str, dict[str, str]] = {}
        for p in chosen:
            run_dir = tmp / RUNS_DIR / p.run_id
            run_dir.mkdir(parents=True)
            shas[p.run_id] = {}
            for name, data in sorted(files_of(p.project_id, p.folder, k).items()):
                target = (run_dir / name).resolve()
                if not target.is_relative_to(run_dir.resolve()):
                    raise ExportRefused(f"refused: run file {name!r} leaves its folder")
                _no_personal_data(name, data, f"run {p.run_id!r}", store)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                shas[p.run_id][name] = hashlib.sha256(data).hexdigest()
        bills, manifest = _site(chosen, k, shas)
        _no_personal_data(BILLS_FILE, bills, "the site", store)
        _no_personal_data(MANIFEST_FILE, manifest, "the site", store)
        (tmp / BILLS_FILE).write_bytes(bills)
        (tmp / MANIFEST_FILE).write_bytes(manifest)  # last: marks a complete site
        swap_dir(tmp, out)  # on a failed swap the previous site is put back
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return PublishResult(out, k, tuple(p.run_id for p in chosen))
