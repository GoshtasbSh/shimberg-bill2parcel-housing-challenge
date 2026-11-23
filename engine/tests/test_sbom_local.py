"""Tests of tools/sbom_local.py, the offline SBOM with every licence filled or flagged
(TL-5). They check the permissive rule on SPDX expressions, the BSD clause reading, the
pnpm runtime closure and that a missing licence is written as NOT FOUND and flagged,
never left blank. Session V34 made them (2026-11-22).
"""

import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "sbom_local_tool", ROOT / "tools" / "sbom_local.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_permissive_expressions_pass_and_copyleft_or_unknown_are_flagged() -> None:
    f = tool().flag
    assert f("MIT") == "ok"
    assert f("MIT OR Apache-2.0") == "ok"
    assert f("BSD-3-Clause AND 0BSD AND MIT") == "ok"
    assert f("MPL-2.0") == "flagged: MPL-2.0"
    assert f("MIT AND LGPL-2.1-only") == "flagged: MIT AND LGPL-2.1-only"
    assert f("GPL-3.0-only OR LGPL-3.0-only").startswith("flagged")
    assert f("NOT FOUND").startswith("flagged")
    assert f("BSD (variant not stated)").startswith("flagged")


def test_bsd_variant_reads_the_clauses() -> None:
    t = tool()
    three = "Redistribution and use ... Neither the name of the copyright holder ..."
    two = "Redistribution and use in source and binary forms ..."
    four = (
        "Redistribution ... All advertising materials mentioning ... Neither the name"
    )
    assert t._bsd_variant([("L", three)]) == "BSD-3-Clause"
    assert t._bsd_variant([("L", two)]) == "BSD-2-Clause"
    assert t._bsd_variant([("L", four)]) is None
    assert t._bsd_variant([]) is None


def test_runtime_closure_follows_snapshots_from_the_dependency_roots() -> None:
    lock = {
        "snapshots": {
            "a@1.0.0": {"dependencies": {"b": "2.0.0(c@3.0.0)"}},
            "b@2.0.0(c@3.0.0)": {"optionalDependencies": {"d": "4.0.0"}},
            "d@4.0.0": {},
            "dev@9.0.0": {"dependencies": {"e": "1.0.0"}},
        }
    }
    assert tool()._closure(lock, ["a@1.0.0"]) == {"a@1.0.0", "b@2.0.0", "d@4.0.0"}


def test_a_missing_licence_is_written_as_not_found_and_flagged() -> None:
    t = tool()
    comp: dict[str, object] = {"name": "x", "version": "1"}
    t._fill(comp, t.NOT_FOUND, "not installed here", "")
    assert comp["licenses"] == [{"license": {"name": "NOT FOUND"}}]
    props = {p["name"]: p["value"] for p in comp["properties"]}  # type: ignore[union-attr]
    assert props["b2p:licence-flag"].startswith("flagged")


def test_a_bundled_gnu_licence_flags_a_permissive_package() -> None:
    assert tool()._flag("BSD-3-Clause", "bundles code under a GNU licence (x)") == (
        "flagged: bundles code under a GNU licence (x)"
    )
