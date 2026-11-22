"""This script writes a local, offline CycloneDX 1.5 SBOM with every licence field
filled or flagged: sbom/local/python.cdx.json from uv.lock (uv export --frozen
--offline) and sbom/local/app.cdx.json from app/pnpm-lock.yaml, plus
sbom/local/licences.md.

Licences are the ones each package declares in its own installed metadata (the Python
environment's dist-info, app/node_modules/.pnpm/*/package.json); nothing is looked up on
the network. A package whose licence is not declared, or is not on the permissive list,
is flagged. Session V34 made it (TL-5, 2026-11-22). Usage:
uv run python -I tools/sbom_local.py [--node-modules DIR] [--out DIR].
"""

import argparse
import importlib.metadata as md
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[1]

# SPDX ids the challenge rules allow for dependencies without a flag: permissive code
# licences, plus OFL-1.1 (bundled fonts) and CC-BY-4.0 (data files) which are not code.
PERMISSIVE = frozenset(
    {
        "0BSD",
        "Apache-2.0",
        "BlueOak-1.0.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CC0-1.0",
        "CC-BY-4.0",
        "ISC",
        "MIT",
        "MIT-0",
        "OFL-1.1",
        "PSF-2.0",
        "Python-2.0",
        "Unlicense",
        "Zlib",
    }
)
# Trove classifiers with an exact SPDX id (https://pypi.org/classifiers/).
_TROVE = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: BSD License": "BSD (variant not stated)",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
}
NOT_FOUND = "NOT FOUND"


def flag(expr: str) -> str:
    """Return "ok" when an SPDX expression is permissive, else why it is flagged."""
    if expr == NOT_FOUND:
        return "flagged: licence not declared or package not installed here"
    text = expr.strip("() ")
    if " AND " in text:
        parts = [p.strip("() ") for p in text.split(" AND ")]
        return "ok" if all(p in PERMISSIVE for p in parts) else f"flagged: {expr}"
    parts = [p.strip("() ") for p in text.split(" OR ")]
    return "ok" if any(p in PERMISSIVE for p in parts) else f"flagged: {expr}"


FIRST_PARTY = frozenset({"b2p", "b2p-api", "bill2parcel-workspace"})
_ALIAS = {
    "BSD 3-Clause": "BSD-3-Clause",
    "3-Clause BSD License": "BSD-3-Clause",
    "Apache 2.0": "Apache-2.0",
    "Apache License 2.0": "Apache-2.0",
}
_SPDXISH = re.compile(r"[A-Za-z0-9.+\-]+( (AND|OR) [A-Za-z0-9.+\-]+)*")


def _licence_texts(dist: md.Distribution) -> list[tuple[str, str]]:
    out = []
    for f in dist.files or []:
        if ".dist-info/" in str(f) and re.search(r"LICEN[CS]E|COPYING", f.name, re.I):
            try:
                out.append(
                    (str(f), Path(str(dist.locate_file(f))).read_text(errors="replace"))
                )
            except OSError:
                continue
    return out


def _bsd_variant(texts: Sequence[tuple[str, str]]) -> str | None:
    main = texts[0][1] if texts else ""
    if "Redistribution" not in main or "advertising materials" in main:
        return None
    return "BSD-3-Clause" if "Neither the name" in main else "BSD-2-Clause"


def bundled(name: str) -> str:
    """Return a note when the installed wheel ships an LGPL or GPL licence file."""
    try:
        texts = _licence_texts(md.distribution(name))
    except md.PackageNotFoundError:
        return ""
    hits = [f for f, t in texts if re.search(r"GNU (LESSER )?GENERAL PUBLIC", t)]
    return f"bundles code under a GNU licence ({', '.join(hits)})" if hits else ""


def _py_licence(name: str) -> tuple[str, str]:
    if name in FIRST_PARTY:
        return "Apache-2.0", "first-party: repository LICENSE"
    try:
        dist = md.distribution(name)
    except md.PackageNotFoundError:
        return NOT_FOUND, "not installed in this environment"
    meta = dist.metadata
    expr = meta.get("License-Expression")
    if expr:
        return expr, "License-Expression"
    raw = (meta.get("License") or "").strip()
    if raw in _ALIAS:
        return _ALIAS[raw], "License field"
    if raw and _SPDXISH.fullmatch(raw) and raw != "BSD":
        return raw, "License field"
    trove = [c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    mapped = sorted({_TROVE[c] for c in trove if c in _TROVE})
    if mapped == ["BSD (variant not stated)"] or raw == "BSD":
        variant = _bsd_variant(_licence_texts(dist))
        if variant:
            return variant, "licence text in dist-info (clauses read)"
        return "BSD (variant not stated)", "classifier; licence text not a plain BSD"
    if len(mapped) == 1:
        return mapped[0], "classifier"
    if trove:
        return "; ".join(trove), "classifier (no single SPDX id)"
    return NOT_FOUND, "no licence in metadata"


def _uv_export(dev: bool) -> dict[str, Any]:
    cmd = [
        "uv",
        "export",
        "--quiet",
        "--frozen",
        "--offline",
        "--all-packages",
        "--format",
        "cyclonedx1.5",
    ]
    if not dev:
        cmd.append("--no-dev")
    out = subprocess.run(  # noqa: S603 (fixed uv argv, no user input)
        cmd, cwd=ROOT, check=True, capture_output=True, text=True
    )
    return json.loads(out.stdout)  # type: ignore[no-any-return]


def python_bom() -> tuple[dict[str, Any], list[dict[str, str]]]:
    bom = _uv_export(dev=True)
    runtime = {
        (c["name"], c["version"]) for c in _uv_export(dev=False).get("components", [])
    }
    rows = []
    for comp in bom.get("components", []):
        expr, how = _py_licence(comp["name"])
        note = bundled(comp["name"])
        _fill(comp, expr, how, note)
        run = (comp["name"], comp["version"]) in runtime
        rows.append(_row("python", comp, expr, how, run, note))
    return bom, rows


def _base(ref: str) -> str:
    return ref.split("(", 1)[0]


def _split(key: str) -> tuple[str, str]:
    at = key.rindex("@")
    return key[:at], key[at + 1 :]


def _closure(lock: dict[str, Any], roots: Iterable[str]) -> set[str]:
    snaps = {_base(k): v or {} for k, v in (lock.get("snapshots") or {}).items()}
    seen: set[str] = set()
    todo = list(roots)
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        snap = snaps.get(key, {})
        for group in ("dependencies", "optionalDependencies"):
            for name, ver in (snap.get(group) or {}).items():
                todo.append(f"{name}@{_base(str(ver))}")
    return seen


def _js_licence(store: Path, name: str, version: str) -> tuple[str, str]:
    stem = f"{name.replace('/', '+')}@{version}"
    for folder in sorted(store.glob(f"{stem}*")):
        if folder.name != stem and not folder.name.startswith(f"{stem}_"):
            continue
        pkg = folder / "node_modules" / name / "package.json"
        if pkg.is_file():
            data = json.loads(pkg.read_text(encoding="utf-8"))
            lic = data.get("license")
            if isinstance(lic, dict):
                lic = lic.get("type")
            if isinstance(lic, str) and lic.strip():
                return lic.strip(), "package.json license"
            return NOT_FOUND, "package.json has no license"
    return NOT_FOUND, "not installed here (optional or other-platform package)"


def app_bom(node_modules: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    # The one guarded YAML loader (b2p.rules; engine/tests/test_yaml_guarded_sites.py).
    lock: dict[str, Any] = read_yaml(ROOT / "app" / "pnpm-lock.yaml")
    imp = (lock.get("importers") or {}).get(".", {})
    roots = [
        f"{n}@{_base(str(v['version']))}"
        for n, v in (imp.get("dependencies") or {}).items()
    ]
    runtime = _closure(lock, roots)
    store = node_modules / ".pnpm"
    comps, rows = [], []
    for key in sorted(lock.get("packages") or {}):
        name, version = _split(key)
        expr, how = _js_licence(store, name, version)
        comp: dict[str, Any] = {
            "type": "library",
            "bom-ref": key,
            "name": name,
            "version": version,
            "purl": f"pkg:npm/{name.replace('@', '%40')}@{version}",
        }
        _fill(comp, expr, how, "")
        comps.append(comp)
        rows.append(_row("app", comp, expr, how, key in runtime, ""))
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {"component": {"type": "application", "name": "bill2parcel-app"}},
        "components": comps,
    }
    return bom, rows


def _flag(expr: str, note: str) -> str:
    base = flag(expr)
    if not note:
        return base
    return f"flagged: {note}" if base == "ok" else f"{base}; {note}"


def _fill(comp: dict[str, Any], expr: str, how: str, note: str) -> None:
    src = {"name": "b2p:licence-source", "value": how}
    status = {"name": "b2p:licence-flag", "value": _flag(expr, note)}
    comp["properties"] = [*(comp.get("properties") or []), src, status]
    if expr == NOT_FOUND:
        comp["licenses"] = [{"license": {"name": NOT_FOUND}}]
    elif re.fullmatch(r"[A-Za-z0-9.+\-]+", expr):
        comp["licenses"] = [{"license": {"id": expr}}]
    else:
        comp["licenses"] = [{"expression": expr}]


def _row(
    eco: str, comp: dict[str, Any], expr: str, how: str, run: bool, note: str
) -> dict[str, str]:
    return {
        "ecosystem": eco,
        "name": comp["name"],
        "version": comp["version"],
        "licence": expr,
        "source": how,
        "use": "runtime" if run else "dev-only",
        "flag": _flag(expr, note),
    }


def summary(rows: Sequence[dict[str, str]]) -> str:
    flagged = [r for r in rows if r["flag"] != "ok"]
    lines = [
        "# Local SBOM licence summary",
        "",
        f"Generated offline by tools/sbom_local.py from uv.lock and app/pnpm-lock.yaml:"
        f" {len(rows)} components, {len(rows) - len(flagged)} permissive,"
        f" {len(flagged)} flagged.",
        "",
        "| Ecosystem | Dependency | Version | Licence | Runtime or dev-only | Flag |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {r['ecosystem']} | {r['name']} | {r['version']} | {r['licence']} "
        f"({r['source']}) | {r['use']} | {r['flag']} |"
        for r in sorted(flagged, key=lambda r: (r["ecosystem"], r["name"]))
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--node-modules", type=Path, default=ROOT / "app" / "node_modules")
    ap.add_argument("--out", type=Path, default=ROOT / "sbom" / "local")
    args = ap.parse_args(argv)
    if not (args.node_modules / ".pnpm").is_dir():
        print(
            f"sbom_local: {args.node_modules}/.pnpm is missing; run make setup",
            file=sys.stderr,
        )
        return 1
    py, py_rows = python_bom()
    app, app_rows = app_bom(args.node_modules)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, bom in (("python.cdx.json", py), ("app.cdx.json", app)):
        (args.out / name).write_text(json.dumps(bom, indent=1, sort_keys=True) + "\n")
    text = summary([*py_rows, *app_rows])
    (args.out / "licences.md").write_text(text, encoding="utf-8")
    print(text.split("\n")[2])
    return 0


if __name__ == "__main__":
    sys.exit(main())
