"""This module is the b2p command line, with the validate and schemas export commands.

Validate checks one rules file, assumption set, layer manifest or run manifest.
Session 01 made it so authors can check a file and export the JSON Schemas.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from b2p.assumptions import AssumptionSet, assumptions_hash, missing_core_keys
from b2p.manifests import LayerManifest, RunManifest
from b2p.rules import (
    RulesFile,
    YamlError,
    content_hash,
    read_yaml,
    rules_hash,
    runnable_problems,
    unconsumed_fields,
)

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


def format_errors(err: ValidationError) -> list[str]:
    """Return one line per error, led by its dotted location when it has one."""
    lines = []
    for item in err.errors():
        loc = ".".join(str(part) for part in item["loc"])
        lines.append(f"{loc}: {item['msg']}" if loc else item["msg"])
    return lines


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
        for line in format_errors(err):
            print(line, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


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
    args = parser.parse_args(argv)
    if args.command == "validate":
        return _validate(args.file)
    for path in export_schemas(args.dir):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
