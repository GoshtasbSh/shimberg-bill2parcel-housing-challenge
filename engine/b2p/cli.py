"""This module is the b2p command line: validate, schemas export and the data commands.

Validate checks one rules file, assumption set, layer manifest or run manifest.
Session 01 made it; Session 02 added data status, validate, add, remove, fetch and
build-store, and made a fetch that succeeded rebuild the store. Session 03 added
data proxy-accuracy.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ValidationError

from b2p.assumptions import AssumptionSet, assumptions_hash, missing_core_keys
from b2p.download import ManualStepsNeeded
from b2p.manifests import LayerManifest, RunManifest
from b2p.parcel_accuracy import proxy_accuracy
from b2p.registry import (
    MANUAL,
    LayerState,
    add_layer,
    data_dir,
    error_lines,
    fetch_all,
    fetch_layer,
    layers_dir,
    remove_layer,
    scan,
    status_table,
)
from b2p.rules import (
    RulesFile,
    YamlError,
    content_hash,
    read_yaml,
    rules_hash,
    runnable_problems,
    unconsumed_fields,
)
from b2p.store import build_store, join_report, view_names

Kind = Literal["rules", "assumptions", "layer", "run"]

SCHEMAS: dict[str, type[BaseModel]] = {
    "rules-file.schema.json": RulesFile,
    "assumption-set.schema.json": AssumptionSet,
    "layer-manifest.schema.json": LayerManifest,
    "run-manifest.schema.json": RunManifest,
}


def detect_kind(data: dict[str, object]) -> Kind | None:
    """Guess the file kind from its top-level keys, or return None."""
    # A run manifest also holds rules and assumptions keys, so run_id is checked first.
    if "run_id" in data:
        return "run"
    if "rules" in data:
        return "rules"
    if "assumptions" in data:
        return "assumptions"
    if "join_key" in data:
        return "layer"
    return None


def export_schemas(out_dir: Path) -> list[Path]:
    """Write the four JSON Schemas into out_dir and return their paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, model in SCHEMAS.items():
        path = out_dir / name
        schema = model.model_json_schema()
        text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def _report(kind: Kind, data: dict[str, object]) -> list[str]:
    """Validate data as the given kind and return the lines to print."""
    if kind == "rules":
        rf = RulesFile.model_validate(data)
        lines = [f"OK rules {rf.id} {rf.version} hash {rules_hash(rf)[:12]}"]
        problems = runnable_problems(rf)
        lines.append("runnable: no" if problems else "runnable: yes")
        lines.extend(f"  {p}" for p in problems)
        unused = unconsumed_fields(rf)
        if unused:
            lines.append(f"not consumed by engine: {', '.join(unused)}")
        return lines
    if kind == "assumptions":
        s = AssumptionSet.model_validate(data)
        lines = [f"OK assumptions {s.id} {s.version} hash {assumptions_hash(s)[:12]}"]
        missing = missing_core_keys(s)
        if missing:
            lines.append(f"missing core keys: {', '.join(missing)}")
        return lines
    if kind == "layer":
        m = LayerManifest.model_validate(data)
        digest = content_hash(m.model_dump(mode="json"))[:12]
        return [f"OK layer {m.id} {m.status} hash {digest}"]
    r = RunManifest.model_validate(data)
    digest = content_hash(r.model_dump(mode="json"))[:12]
    return [f"OK run {r.run_id} {r.engine_version} hash {digest}"]


def _validate(path: Path) -> int:
    if not path.is_file():
        print(f"INVALID {path}: file not found", file=sys.stderr)
        return 1
    try:
        data = read_yaml(path)
    except (YamlError, OSError) as exc:
        print(f"INVALID {path}", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    kind = detect_kind(data)
    if kind is None:
        print(f"INVALID {path}: unknown file kind", file=sys.stderr)
        return 1
    try:
        lines = _report(kind, data)
    except ValidationError as err:
        print(f"INVALID {path}", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


def _data_validate() -> int:
    """Print one line per layer and return 1 when any manifest is invalid."""
    invalid = 0
    for s in scan():
        if s.status == "invalid":
            invalid += 1
            print(f"INVALID {s.id}: {s.problem}", file=sys.stderr)
        elif s.status == "missing":
            print(f"MISSING {s.id}: {s.problem}")
        else:
            print(f"OK {s.id} {s.status}")
    return 1 if invalid else 0


def _data_remove(layer_id: str) -> int:
    deps = remove_layer(layer_id)
    print(f"removed layers/{deps.layer_id}/ and its index entry")
    print(f"steps that used it: {', '.join(deps.steps) or 'none'}")
    print(f"assumption keys that cite it: {', '.join(deps.assumption_keys) or 'none'}")
    print(f"data in {data_dir() / deps.layer_id} is kept; delete it by hand if unused")
    return 0


def _county_list(text: str) -> list[int]:
    """Parse --counties 11,1 style text into sorted DOR county numbers 11 to 77."""
    try:
        numbers = sorted({int(part) for part in text.split(",")})
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a list of numbers: {text!r}") from exc
    if not all(11 <= n <= 77 for n in numbers):
        raise argparse.ArgumentTypeError("DOR county numbers run from 11 to 77")
    return numbers


def _fetched(s: LayerState) -> str:
    snap = s.manifest.snapshot if s.manifest else None
    detail = f", {snap.rows:,} rows, snapshot {snap.date}" if snap else ""
    coverage = s.manifest.coverage if s.manifest else "-"
    return f"fetched {s.id}: {s.status}, {coverage}{detail}"


def _build_store() -> int:
    """Rebuild the store, print its views and join report, and return the exit code."""
    try:
        path = build_store()
        views = view_names()
        print(f"built {path} with views: {', '.join(views) or 'none'}")
        if "parcels" in views:
            for key, value in join_report().items():
                print(f"  {key}: {value:,}")
    except (ValueError, OSError, duckdb.Error) as exc:
        print(f"b2p data build-store: {exc}", file=sys.stderr)
        return 1
    return 0


def _data_fetch(args: argparse.Namespace) -> int:
    """Fetch one layer or all, then rebuild the store when any fetch succeeded.

    Exit 2 when only manual steps are missing, else 1 for any failure.
    """
    if args.all == (args.id is not None):
        print("b2p data fetch: give one layer id or --all", file=sys.stderr)
        return 1
    if not args.all:
        try:
            print(_fetched(fetch_layer(args.id, args.counties)))
        except ManualStepsNeeded as exc:
            print(f"{args.id}: {MANUAL}{exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # one line, not a traceback, for any fetch failure
            print(f"b2p data fetch {args.id}: {exc}", file=sys.stderr)
            return 1
        return _build_store()
    code, fetched = 0, False
    for s in fetch_all(args.counties):
        if s.problem is None:
            print(_fetched(s))
            fetched = True
            continue
        print(f"{s.id}: {s.problem}", file=sys.stderr)
        code = 2 if s.problem.startswith(MANUAL) and code != 1 else 1
    if fetched and _build_store() != 0:
        return 1
    return code


def _matched(got: dict[str, Any]) -> str:
    """Return 'M of N parcels match (S%)', or say that nothing was compared."""
    share = "no parcel has both classes" if got["share"] is None else ""
    share = share or f"({100 * got['share']:.1f}%)"
    return f"{got['matches']} of {got['compared']} parcels match {share}"


def _proxy_accuracy(co_no: int) -> int:
    """Print the share of parcels whose proxy class equals the verified class."""
    got = proxy_accuracy(data_dir(), co_no)
    print(f"county {co_no}: {_matched(got)}")
    print(f"  verified class not other: {_matched(got['excluding_other'])}")
    if got["two_family_note"]:
        print(f"  note: {got['two_family_note']}")
    for verified, row in sorted(got["confusion"].items()):
        for proxy, count in sorted(row.items()):
            print(f"  {verified} -> {proxy}: {count:,}")
    return 0


def _data(action: str, args: argparse.Namespace) -> int:
    """Run one b2p data action and turn refusals into exit code 1."""
    try:
        if action == "status":
            print(status_table(scan()))
            return 0
        if action == "validate":
            return _data_validate()
        if action == "build-store":
            return _build_store()
        if action == "fetch":
            return _data_fetch(args)
        if action == "proxy-accuracy":
            return _proxy_accuracy(args.county)
        if action == "add":
            state = add_layer(args.form)
            print(f"added {state.id} as {state.status} in {layers_dir() / state.id}")
            return 0
        return _data_remove(args.id)
    except ValidationError as err:
        print(f"b2p data {action}: refused", file=sys.stderr)
        for line in error_lines(err):
            print(line, file=sys.stderr)
    except (ValueError, OSError) as exc:
        print(f"b2p data {action}: {exc}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    """Run the b2p command line and return the exit code."""
    parser = argparse.ArgumentParser(prog="b2p")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="check one YAML file")
    validate.add_argument("file", type=Path)
    schemas = sub.add_parser("schemas", help="JSON Schema commands")
    schemas_sub = schemas.add_subparsers(dest="action", required=True)
    export = schemas_sub.add_parser("export", help="write the JSON Schemas")
    export.add_argument("dir", type=Path)
    data = sub.add_parser("data", help="layer registry commands")
    data_sub = data.add_subparsers(dest="action", required=True)
    data_sub.add_parser("status", help="list every layer with its status")
    data_sub.add_parser("validate", help="check every layer manifest")
    data_sub.add_parser("build-store", help="rebuild the DuckDB store and its views")
    add = data_sub.add_parser("add", help="add a layer from a form")
    add.add_argument("--from", dest="form", type=Path, required=True)
    remove = data_sub.add_parser("remove", help="remove a layer folder")
    remove.add_argument("id")
    fetch = data_sub.add_parser("fetch", help="download and convert layer data")
    fetch.add_argument("id", nargs="?")
    fetch.add_argument("--all", action="store_true", help="every layer with a fetch")
    fetch.add_argument("--counties", type=_county_list, help="DOR numbers, e.g. 11,12")
    accuracy = data_sub.add_parser(
        "proxy-accuracy", help="proxy versus verified zoning"
    )
    accuracy.add_argument(
        "--county", type=int, required=True, help="DOR number, e.g. 11"
    )
    args = parser.parse_args(argv)
    if args.command == "validate":
        return _validate(args.file)
    if args.command == "data":
        return _data(args.action, args)
    for path in export_schemas(args.dir):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
