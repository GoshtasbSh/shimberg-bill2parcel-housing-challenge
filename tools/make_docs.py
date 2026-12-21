"""This script is `make docs`: it writes the parts of the docs that come from code, so
they cannot drift (ARCH-26, TL-7). It fills the marked blocks of docs/method.md and
README.md and writes docs/method/ADDING-A-METHOD.md whole.

Sources: assumptions/fl-2026q3.yaml (versions, every key, provisional defaults, the
legacy take-up keys), b2p.hazard.EQUATIONS and b2p.methods (equations, code map,
methods registry), rules/*-clause-ledger.md (clause totals per compiled bill),
evidence/compiler-accuracy.json (confidence-vs-match table) and data.lock (the real
data counties). Before writing it runs the registry gate (AMENDMENT-A2 A2-M8,
A2-M14): every registry entry needs a citation, a contract, tests that exist and a
bench row, and no retired formula. Session V34 made it (WP2). Usage:
uv run python -I tools/make_docs.py [--check]. --check writes nothing and exits 1
when a generated file differs from its render.
"""

import argparse
import ast
import json
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from b2p import hazard, methods
from b2p.rules import read_yaml

ROOT = Path(__file__).resolve().parents[1]
METHOD = "docs/method.md"
ADDING = "docs/method/ADDING-A-METHOD.md"
README = "README.md"
ASSUMPTIONS = "assumptions/fl-2026q3.yaml"
EVALUATION = "evidence/compiler-accuracy.json"
GENERATED = "generated from code by tools/make_docs.py; run make docs, do not edit"

# Equation-to-code map: the code that computes each b2p.hazard.EQUATIONS entry, by
# title. A title missing here, or a name that does not resolve, stops make docs.
EQUATION_CODE: Mapping[str, tuple[str, ...]] = {
    "Margin of each building option": ("b2p.hazard.margins",),
    "One option per lot in each simulated future": ("b2p.methods.max_g",),
    "Chance of a permit each year": ("b2p.methods.max_g",),
    "Homes over five years": (
        "b2p.methods.five_year",
        "b2p.methods.bebr_identity",
    ),
    "The bill's effect": ("b2p.hazard.evaluate",),
    # V30 fresh e2e F5: the smooth_max@2.0.0 equations (b2p.methods, MethodSpec.how).
    "Every allowed option weighs in": ("b2p.methods.smooth_max",),
    "Chance of a permit each year, over all options": ("b2p.methods.smooth_max",),
    "Homes over five years, shared across options": (
        "b2p.methods.smooth_max",
        "b2p.methods.five_year",
        "b2p.methods.bebr_identity",
    ),
}


def begin(name: str) -> str:
    return f"<!-- make docs: {name} begin ({GENERATED}) -->"


def end(name: str) -> str:
    return f"<!-- make docs: {name} end -->"


def splice(text: str, name: str, body: str) -> str:
    """Replace what lies between the name block's markers with body; raise
    ValueError when a marker is missing, doubled or out of order."""
    b, e = begin(name), end(name)
    if text.count(b) != 1 or text.count(e) != 1 or text.index(b) > text.index(e):
        raise ValueError(f"block {name}: missing or doubled marker")
    head, rest = text.split(b, 1)
    _, tail = rest.split(e, 1)
    return f"{head}{b}\n{body.rstrip(chr(10))}\n{e}{tail}"


def _cell(value: Any) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        text = "; ".join(f"{k}: {_cell(v)}" for k, v in value.items())
    elif isinstance(value, list):
        text = "[" + ", ".join(_cell(v) for v in value) + "]"
    else:
        text = str(value)
    return " ".join(text.split()).replace("|", "\\|")


def _table(head: list[str], rows: list[list[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return out


def _distribution(dist: Mapping[str, Any]) -> str:
    params = [f"{k} {_cell(v)}" for k, v in dist.items() if k != "kind"]
    return str(dist["kind"]) + (" " + ", ".join(params) if params else "")


def _value(entry: Mapping[str, Any]) -> str:
    # distribution is optional in b2p.assumptions (default Fixed).
    dist = entry.get("distribution") or {"kind": "fixed"}
    shown = _cell(entry["value"])
    return shown if dist["kind"] == "fixed" else f"{shown} ({_distribution(dist)})"


def _source(entry: Mapping[str, Any]) -> tuple[str, str]:
    src = entry.get("source") or {}
    kind = str(src.get("kind", "NOT FOUND"))
    if src.get("verified"):
        kind += " (verified)"
    return kind, _cell(src.get("ref"))


class Sources:
    """Everything make docs reads, loaded once from one checkout."""

    def __init__(self, root: Path) -> None:
        self.root = root
        # The guarded loader (size cap, no aliases; test_yaml_guarded_sites).
        self.assumptions: dict[str, Any] = dict(read_yaml(root / ASSUMPTIONS))
        self.evaluation = json.loads((root / EVALUATION).read_text(encoding="utf-8"))
        self.ledgers = sorted((root / "rules").glob("*-clause-ledger.md"))
        lock = json.loads((root / "data.lock").read_text(encoding="utf-8"))
        self.counties = sorted(
            {e["county_fips"] for e in lock["entries"] if e.get("county_fips")}
        )

    @property
    def version(self) -> str:
        return str(self.assumptions["version"])

    @property
    def entries(self) -> list[dict[str, Any]]:
        return list(self.assumptions["assumptions"])


def _qualname(fn: Callable[..., Any] | None) -> str:
    return "none" if fn is None else f"{fn.__module__}.{fn.__qualname__}"


def _resolve(dotted: str) -> None:
    module, _, name = dotted.rpartition(".")
    owner = {"b2p.hazard": hazard, "b2p.methods": methods}.get(module)
    if owner is None or not callable(getattr(owner, name, None)):
        raise ValueError(f"equation map: {dotted} does not resolve")


# ---- method.md blocks -------------------------------------------------------------


def block_versions(s: Sources) -> str:
    defaults = ", ".join(f"{k} `{v}`" for k, v in methods.default_methods().items())
    return "\n".join(
        [
            f"- Assumption set: `{ASSUMPTIONS}` (version {s.version}). Every number "
            "the engine uses that is not a parcel value, a baseline value or a rule "
            "value is a key there (section 8). Engine code holds no provisional "
            "default: the settings objects (`EligibilitySettings`, "
            "`EnvelopeSettings`, `ProFormaSettings`) have no default values and are "
            "built with `from_assumptions`, which raises `ValueError` naming every "
            "missing key (`b2p.scenario.setting_values`).",
            f"- Methods (AMENDMENT-A2 A2-M1): the default map is {defaults} "
            "(`b2p.methods.DEFAULTS`; section 27).",
        ]
    )


def block_assumption_keys(s: Sources) -> str:
    rows = []
    for e in s.entries:
        kind, ref = _source(e)
        rows.append(
            [
                f"`{e['key']}`",
                _value(e),
                e.get("unit"),
                e["step"],
                kind,
                ref,
                e.get("note"),
            ]
        )
    head = ["key", "value", "unit", "step", "source", "reference", "note"]
    return "\n".join(
        [
            f"## 8. Every assumption key (fl-2026q3 {s.version})",
            "",
            f"Every row is read from `{ASSUMPTIONS}`, the source of truth. A source "
            "kind `estimate` is an unverified estimate. A value with a distribution "
            "other than fixed is drawn by the simulation in file order. Keys of step "
            "`take_up` belong to the legacy run path (section 13).",
            "",
            *_table(head, rows),
        ]
    )


def block_provisional(s: Sources) -> str:
    rows = [
        [f"`{e['key']}`", _value(e), e["step"], _source(e)[0], e.get("note")]
        for e in s.entries
        if "provisional default" in str(e.get("note") or "")
    ]
    return "\n".join(_table(["key", "value", "step", "source kind", "status"], rows))


def block_take_up(s: Sources) -> str:
    rows = [
        [f"`{e['key']}`", _value(e), e.get("unit"), _source(e)[0]]
        for e in s.entries
        if e["step"] == "take_up"
    ]
    return "\n".join(
        [
            "## 13. Draws and the legacy take-up path",
            "",
            "The model in force is the hazard model of section 27 (D-1.1; the take-up "
            "rates and the local veto are retired by D-4.10, since they double-count "
            "what the hazard fits). Until the V21 assumption-set major version, "
            "`b2p run simulate` still runs the legacy run path (`b2p.histograms`, "
            "`b2p.draws`, `b2p.simulate`): it reads the keys below, and its formulas "
            "are the docstrings of those modules. They are listed so the docs match "
            "the code; they are not the model the public pages describe.",
            "",
            *_table(["key", "value", "unit", "source kind"], rows),
        ]
    )


def equation_problems(eqs: list[dict[str, str]]) -> list[str]:
    """Every equation that cites no source (AMENDMENT-A1 A1-5: every formula cites an
    opened source); empty when each one names it."""
    return [
        f"equation {eq.get('title')!r}: no source (A1-5)"
        for eq in eqs
        if not str(eq.get("source") or "").strip()
    ]


def block_equations(s: Sources) -> str:
    lines = [
        "## 27. Model equations and code map",
        "",
        "Each equation is read from `b2p.hazard.equations()` (EQUATIONS, with "
        "equations 2 to 4 from the default option rule's registry entry), with the "
        "code that "
        "computes it. The How it works page shows the same rows "
        "(`app/src/content/model-sources.ts`, written by `tools/how_sources.py`).",
        "",
    ]
    rows = []
    eqs = hazard.equations()
    if problems := equation_problems(eqs):
        raise ValueError("; ".join(problems))
    for eq in eqs:
        code = EQUATION_CODE.get(eq["title"])
        if code is None:
            raise ValueError(f"equation map: no code for {eq['title']!r}")
        for dotted in code:
            _resolve(dotted)
        rows.append(
            [
                eq["title"],
                f"`{eq['formula']}`",
                ", ".join(f"`{c}`" for c in code),
                eq["source"],
            ]
        )
    return "\n".join(lines + _table(["equation", "formula", "code", "source"], rows))


def registry_rows() -> list[list[Any]]:
    defaults = methods.default_methods()
    rows = []
    for slot, entries in methods.REGISTRY.items():
        for spec in entries.values():
            design = spec.citation_ids == methods.DESIGN_CHOICE
            cites = (
                methods.DESIGN_CHOICE
                if design
                else "; ".join(
                    f"{c}: {methods.CITATIONS[c]}" for c in spec.citation_ids
                )
            )
            rows.append(
                [
                    slot,
                    spec.id,
                    spec.version,
                    "yes" if defaults[slot] == f"{spec.id}@{spec.version}" else "no",
                    f"`{_qualname(spec.fn)}`",
                    "yes" if spec.monotone_in_z else "no",
                    "yes" if spec.needs_refit else "no",
                    cites,
                    "; ".join(f"`{t}`" for t in spec.test_ids),
                    spec.bench_row,
                ]
            )
    return rows


REGISTRY_HEAD = [
    "slot",
    "method",
    "version",
    "default",
    "callable",
    "monotone_in_z",
    "needs_refit",
    "citation",
    "tests",
    "bench row",
]


def block_registry(s: Sources) -> str:
    return "\n".join(
        [
            "## Methods registry",
            "",
            "One row per entry of `b2p.methods.REGISTRY`; citations are the "
            "`b2p.methods.CITATIONS` rows. The registry gate (make docs and "
            "`engine/tests/test_make_docs.py`) refuses an entry without a citation, "
            "contract, existing test or bench row, and any retired formula "
            "(AMENDMENT-A2 A2-M14). How to add one: "
            "[`docs/method/ADDING-A-METHOD.md`](method/ADDING-A-METHOD.md).",
            "",
            *_table(REGISTRY_HEAD, registry_rows()),
        ]
    )


def block_ledgers(s: Sources) -> str:
    lines = [
        "## Clause ledgers (compiled bills)",
        "",
        "Totals per compiled bill, read from its clause ledger (AMENDMENT-A2 A2-1). "
        "A modelled clause still needs a human check that its rules capture the whole "
        "clause; the ledger is never a claim that all clauses are covered.",
        "",
    ]
    for md in s.ledgers:
        text = md.read_text(encoding="utf-8").splitlines()
        title = next((t[2:] for t in text if t.startswith("# ")), md.name)
        first = next((t for t in text if t.startswith("- ") and "clauses" in t), None)
        if first is None:
            raise ValueError(f"{md.name}: no totals line")
        lines.append(f"- {title} (`rules/{md.name}`): {first[2:]}")
    return "\n".join(lines)


def block_confidence(s: Sources) -> str:
    table = s.evaluation["totals"]["all"]["confidence_vs_match"]
    rows = [
        [
            r["bin"],
            r["n"],
            r["matched"],
            r["unmatched"],
            r["match_share"],
            "none"
            if r["wilson_low"] is None
            else f"{r['wilson_low']}-{r['wilson_high']}",
        ]
        for r in table
    ]
    total = s.evaluation["totals"]["all"]
    return "\n".join(
        [
            "## Compiler confidence and match",
            "",
            "Every kept proposal of the compiler gold evaluation "
            f"(`{EVALUATION}`, written by `make compiler-eval`; {total['proposed']} "
            f"proposals, {total['matched']} matched to a gold rule), by the confidence "
            "the verifier gave it, with the 95% Wilson score interval of the matched "
            "share (AMENDMENT-A2 A2-11 Y7b). The bin edges are a design choice, no "
            "published source. Published whatever it shows; n per bin is small.",
            "",
            *_table(
                [
                    "confidence",
                    "n",
                    "matched",
                    "unmatched",
                    "matched share",
                    "95% Wilson",
                ],
                rows,
            ),
        ]
    )


METHOD_BLOCKS: Mapping[str, Callable[[Sources], str]] = {
    "versions": block_versions,
    "assumption-keys": block_assumption_keys,
    "provisional-defaults": block_provisional,
    "take-up": block_take_up,
    "equations": block_equations,
    "methods-registry": block_registry,
    "clause-ledgers": block_ledgers,
    "compiler-confidence": block_confidence,
}


# ---- README and the adding guide ------------------------------------------------


def block_scope(s: Sources) -> str:
    counties = ", ".join(s.counties) or "none"
    return "\n".join(
        [
            "Bill2Parcel is an open-source tool that turns a state housing bill into "
            "development rules, each tied to a verbatim quote and clause of the bill, "
            "and tests those rules on Florida parcels. A person approves every rule "
            "before it is used.",
            "",
            "Scope today:",
            "",
            "- Alachua first; statewide run pending. The data.lock of this "
            f"repository covers county FIPS {counties}; the 67-county run is in "
            "progress and no statewide result is claimed.",
            "- Results by county and place on the public pages; parcel view in the "
            "local workbench only, until counsel answers on republishing per-parcel "
            "values (AMENDMENT-A1 A1-d).",
            "- Intended users: legislative and housing-finance staff; also local "
            "planning staff, to see how a state bill changes their jurisdiction's "
            "lots and to write a local ordinance's rules by hand (AMENDMENT-A2 A2-6).",
            "- Non-uses: not a permitting, zoning-verification, plan-review or "
            "legal-conflict tool. Local values outside opened codes are PROXY.",
            "- Docs from code: `make docs` writes the generated parts of "
            "`docs/method.md`, this scope block and `docs/method/ADDING-A-METHOD.md`; "
            "`make lint` fails when they are stale.",
            "- `make figma-diff` is a maintainer check: it needs the private design "
            "pack (`docs/design/figma-v2/`) and skips with a notice in the public "
            "repo.",
        ]
    )


ADDING_STEPS = (
    "Open and quote the source (AMENDMENT-A1 A1-5): page, table or equation, with "
    "the URL and the access date. If there is none, say so: the entry then carries "
    f"the label {methods.DESIGN_CHOICE!r}.",
    "Write the callable in `engine/b2p/methods.py` to the slot's contract below "
    "(vectorised over draws and atoms; no branch per atom or draw).",
    "Add the registry row (`MethodSpec` in the slot's table) and the citation row "
    "(`CITATIONS` in the same file), with its contract, formula, tests and bench row.",
    "Declare `monotone_in_z` (permits the ARCH-12 settle) and `needs_refit` (the "
    "method needs its own alpha fit).",
    "Pass the conformance suite (`engine/tests/test_methods.py`, "
    "`engine/tests/test_hazard.py`) and the registry gate of `make docs`.",
    "Bench before and after (`make bench`); revert the change on a confirmed "
    "regression.",
    "Run a method variant on Alachua (`b2p run variant`, once built) and report it.",
    "Never edit the defaults (`DEFAULTS`, AMENDMENT-A2 A2-M4): a new method is an "
    "option, fixed in advance, never a silent switch.",
)


def render_adding(s: Sources) -> str:
    defaults = methods.default_methods()
    slot_rows = []
    for slot, entries in methods.REGISTRY.items():
        first = next(iter(entries.values()))
        slot_rows.append(
            [
                slot,
                defaults[slot],
                ", ".join(
                    f"{e.id}@{e.version}" + ("" if e.fn else " (no callable)")
                    for e in entries.values()
                ),
                first.contract,
            ]
        )
    lines = [
        "# Adding a method",
        "",
        "This guide lists the steps to add a method to a built slot of the engine's "
        "methods registry (AMENDMENT-A2 A2-M8). It describes only the slots that "
        f"exist in code. It is {GENERATED} (Session V34).",
        "",
        "## Steps",
        "",
        *[f"{i}. {step}" for i, step in enumerate(ADDING_STEPS, 1)],
        "",
        "Never registered (A2-M14, enforced by the registry gate): the old margin g = "
        "(RLV - acquisition) / cost, the retired take_up_rate keys, the veto keys and "
        "the 55-60% carry balance. No free-text formula field and no runtime plugin "
        "loading.",
        "",
        "## Built slots",
        "",
        *_table(["slot", "default", "registered methods", "contract"], slot_rows),
        "",
        "## Registered methods",
        "",
        *_table(REGISTRY_HEAD, registry_rows()),
    ]
    return "\n".join(lines) + "\n"


# ---- registry gate --------------------------------------------------------------

_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _test_names(path: Path) -> set[str]:
    """The pytest node names a test file defines: each top-level function ("test_f")
    and each method of a top-level class ("TestA::test_m"). Empty when the file is
    missing or does not parse."""
    try:
        tree = ast.parse(path.read_text("utf-8"))
    except (OSError, SyntaxError, ValueError):
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, _FUNCS):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            names |= {
                f"{node.name}::{m.name}" for m in node.body if isinstance(m, _FUNCS)
            }
    return names


def _node(test: str) -> tuple[str, str]:
    """(file, node name) of a pytest id, the parametrize suffix "[...]" dropped."""
    path, _, name = test.partition("::")
    return path, re.sub(r"\[.*\]$", "", name)


def _bench_names(root: Path) -> set[str]:
    names: set[str] = set()
    for path in sorted((root / "bench" / "cases").glob("*.py")):
        names |= set(re.findall(r'name\s*=\s*"([\w-]+)"', path.read_text("utf-8")))
    return names


def registry_problems(
    registry: Mapping[str, Mapping[str, methods.MethodSpec]], root: Path
) -> list[str]:
    """Every reason the registry fails the A2-M8 gate: the A2-M14 deny-list and
    citation check of b2p.methods.check_registry, then a contract, tests that exist
    and a bench row per entry. Empty when the registry passes."""
    problems: list[str] = []
    try:
        methods.check_registry(registry)
    except ValueError as exc:
        problems.append(str(exc))
    benches = _bench_names(root)
    defs: dict[Path, set[str]] = {}
    for slot, entries in registry.items():
        for name, spec in entries.items():
            where = f"{slot}={name}"
            if not spec.contract.strip():
                problems.append(f"{where}: no contract")
            if not spec.test_ids:
                problems.append(f"{where}: no test")
            for test in spec.test_ids:
                path, func = _node(test)
                file = root / path
                if file not in defs:
                    defs[file] = _test_names(file)
                if not func or func not in defs[file]:
                    problems.append(f"{where}: test {test} does not exist")
            row = spec.bench_row.strip()
            legacy = row == "none" and spec.fn is None
            if not row or not (legacy or row in benches):
                problems.append(f"{where}: bench row {row!r} is not a bench case")
    return problems


# ---- render, check, write -------------------------------------------------------


def render_all(root: Path, source_root: Path | None = None) -> dict[str, str]:
    """{repo-relative path: full text} of every generated file: the marked blocks
    spliced into the files at root, sources read from source_root (default root)."""
    s = Sources(source_root or root)
    method = (root / METHOD).read_text(encoding="utf-8")
    for name, fn in METHOD_BLOCKS.items():
        method = splice(method, name, fn(s))
    readme = splice(
        (root / README).read_text(encoding="utf-8"), "scope", block_scope(s)
    )
    return {METHOD: method, README: readme, ADDING: render_adding(s)}


def check(root: Path, source_root: Path | None = None) -> list[str]:
    """The repo-relative paths whose text differs from the render; writes nothing."""
    stale = []
    for rel, text in render_all(root, source_root).items():
        path = root / rel
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            stale.append(rel)
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing")
    args = parser.parse_args(argv)
    problems = registry_problems(methods.REGISTRY, ROOT)
    problems += equation_problems(hazard.equations())
    if problems:
        for p in problems:
            print(f"make docs: registry gate: {p}", file=sys.stderr)
        raise SystemExit(1)
    if args.check:
        stale = check(ROOT)
        for rel in stale:
            print(f"make docs: {rel} is stale; run make docs", file=sys.stderr)
        return 1 if stale else 0
    for rel, text in render_all(ROOT).items():
        path = ROOT / rel
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"make docs: wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
