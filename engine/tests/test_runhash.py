# These tests check the run identity (ARCH-4, A2-M2): run_hash covers inputs, lock sha,
# engine version, tree hash and the resolved methods map, never a path or a time, and
# it names the run folder of both the simulation and the deterministic run. Session V04
# made them; every store and assumption copy is synthetic, in tmp_path.
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import __version__, methods
from b2p.assumptions import load_assumptions
from b2p.pipeline import run_deterministic
from b2p.runhash import (
    resolve_methods,
    run_hash,
)
from b2p.runs import reproduce, run_simulation
from b2p.treehash import package_tree_hash, tree_hash
from synth_store import build_sample, write_illustrative_assumptions

REPO = Path(__file__).resolve().parents[2]


def _ref(method_id: str) -> str:
    """Return id@version of a registered method (b2p.methods, V17)."""
    slot = "option_rule" if method_id.startswith("max_") else "demand_ceiling"
    return methods.ref(slot, method_id)


HEX64 = re.compile(r"[0-9a-f]{64}")
SCENARIOS = ["fees-benchmark"]
DRAWS = 64


def identity(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "inputs": {"files": [["rules", "a", "1" * 64]], "settings": {"seed": 7}},
        "lock_sha": "2" * 64,
        "engine_version": "0.0.0",
        "tree_hash": "3" * 64,
        "methods": {
            "option_rule": _ref("max_g"),
            "demand_ceiling": _ref("bebr_identity"),
        },
    }
    base.update(changes)
    return base


def test_run_hash_is_64_hex_and_the_same_for_the_same_inputs() -> None:
    first = run_hash(identity())
    assert HEX64.fullmatch(first)
    shuffled = dict(reversed(list(identity().items())))
    assert run_hash(shuffled) == first


def test_one_methods_slot_changed_gives_another_run_hash() -> None:
    methods = dict(identity()["methods"])
    methods["demand_ceiling"] = _ref("none")
    assert run_hash(identity(methods=methods)) != run_hash(identity())


def test_each_identity_field_changes_the_run_hash() -> None:
    base = run_hash(identity())
    for key, value in (
        ("lock_sha", "4" * 64),
        ("lock_sha", None),
        ("engine_version", "0.0.1"),
        ("tree_hash", "5" * 64),
        ("inputs", {"files": [], "settings": {"seed": 8}}),
    ):
        assert run_hash(identity(**{key: value})) != base, key


@pytest.mark.parametrize("methods", [None, {}, "max_g", {"option_rule": "max_g"}])
def test_an_identity_without_a_proper_methods_map_is_refused(methods: object) -> None:
    with pytest.raises(ValueError, match="^refused:"):
        run_hash(identity(methods=methods))


def test_an_identity_with_no_methods_key_is_refused() -> None:
    fields = identity()
    del fields["methods"]
    with pytest.raises(ValueError, match="^refused:"):
        run_hash(fields)


def test_an_identity_with_an_unknown_field_is_refused() -> None:
    with pytest.raises(ValueError, match="^refused:"):
        run_hash(identity(out="runs"))


def test_editing_an_engine_file_changes_tree_hash_and_run_hash(tmp_path: Path) -> None:
    pkg = tmp_path / "b2p"
    shutil.copytree(
        REPO / "engine" / "b2p", pkg, ignore=shutil.ignore_patterns("__pycache__")
    )
    before = run_hash(identity(tree_hash=tree_hash(pkg)))
    (pkg / "simulate.py").write_bytes((pkg / "simulate.py").read_bytes() + b"\n")
    assert run_hash(identity(tree_hash=tree_hash(pkg))) != before


def test_default_assumptions_resolve_every_slot() -> None:
    s = load_assumptions(REPO / "assumptions" / "fl-2026q3.yaml")
    assert resolve_methods(s) == {
        "option_rule": _ref("max_g"),
        "demand_ceiling": _ref("bebr_identity"),
    }


def edited_set(tmp_path: Path, changes: dict[str, object]) -> Path:
    content = yaml.safe_load(
        (REPO / "assumptions" / "fl-2026q3.yaml").read_text(encoding="utf-8")
    )
    for item in content["assumptions"]:
        if item["key"] in changes:
            item["value"] = changes[item["key"]]
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def test_false_switches_resolve_to_their_own_ids(tmp_path: Path) -> None:
    path = edited_set(
        tmp_path,
        {"option_choice_max_surplus": False, "demand_ceiling_enabled": False},
    )
    assert resolve_methods(load_assumptions(path)) == {
        "option_rule": _ref("max_units"),
        "demand_ceiling": _ref("none"),
    }


def test_a_set_without_a_method_switch_is_refused(tmp_path: Path) -> None:
    content = yaml.safe_load(
        (REPO / "assumptions" / "fl-2026q3.yaml").read_text(encoding="utf-8")
    )
    content["assumptions"] = [
        a for a in content["assumptions"] if a["key"] != "demand_ceiling_enabled"
    ]
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="^refused:"):
        resolve_methods(load_assumptions(path))


# -- run folders --------------------------------------------------------------------


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build_sample(tmp_path_factory.mktemp("sample-a") / "data")
    write_illustrative_assumptions(root / "illustrative.yaml")
    return root


@pytest.fixture(scope="module")
def data_copy(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The same data at another absolute path (a real copy, no symbolic link)."""
    copy = tmp_path_factory.mktemp("elsewhere") / "other-data"
    shutil.copytree(data, copy, symlinks=True)
    return copy


def simulate(out: Path, data: Path, assumptions: Path | None = None) -> Path:
    return run_simulation(
        [11],
        list(SCENARIOS),
        out,
        draws=DRAWS,
        seed=7,
        data=data,
        assumptions=assumptions or data / "illustrative.yaml",
    )


@pytest.fixture(scope="module")
def sim(data: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return simulate(tmp_path_factory.mktemp("runs-a"), data)


def test_simulation_folder_is_the_run_hash(sim: Path) -> None:
    assert HEX64.fullmatch(sim.name)
    m = json.loads((sim / "manifest.json").read_text(encoding="utf-8"))
    assert m["run_id"] == m["run_hash"] == sim.name
    assert m["tree_hash"] == package_tree_hash()
    assert m["engine_version"] == __version__
    assert m["methods"] == {
        "option_rule": _ref("max_g"),
        "demand_ceiling": _ref("bebr_identity"),
    }


def test_same_inputs_other_out_folder_and_other_data_root_give_the_same_run_hash(
    sim: Path, data_copy: Path, tmp_path: Path
) -> None:
    other = simulate(tmp_path / "somewhere" / "else", data_copy)
    assert other.name == sim.name
    assert other.parent != sim.parent


def test_a_method_switch_changes_the_simulation_run_hash(
    sim: Path, data: Path, tmp_path: Path
) -> None:
    content = yaml.safe_load((data / "illustrative.yaml").read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        if item["key"] == "demand_ceiling_enabled":
            item["value"] = False
    folder = data / "test-inputs" / tmp_path.name
    folder.mkdir(parents=True)
    path = folder / "no-ceiling.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    other = simulate(tmp_path / "runs", data, path)
    assert other.name != sim.name
    m = json.loads((other / "manifest.json").read_text(encoding="utf-8"))
    assert m["methods"]["demand_ceiling"] == _ref("none")


def test_reproduce_gives_the_same_run_hash(sim: Path, data: Path) -> None:
    report = reproduce(sim, data)
    assert report.rerun_id == report.run_id == sim.name
    assert "run_hash" in report.compared
    assert report.matches


def test_reproduce_flags_a_run_hash_that_differs(
    sim: Path, data: Path, tmp_path: Path
) -> None:
    m = json.loads((sim / "manifest.json").read_text(encoding="utf-8"))
    m["run_hash"] = "0" * 64
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(m), encoding="utf-8")
    report = reproduce(path, data)
    assert "run_hash" in report.mismatched
    assert not report.matches


def test_deterministic_folder_is_the_run_hash_and_path_free(
    data: Path, data_copy: Path, tmp_path: Path
) -> None:
    a = run_deterministic([11], ["adu-benchmark"], tmp_path / "a", data)
    b = run_deterministic([11], ["adu-benchmark"], tmp_path / "b" / "c", data_copy)
    assert HEX64.fullmatch(a.name)
    assert a.name == b.name
    run = json.loads((a / "run.json").read_text(encoding="utf-8"))
    assert run["run_id"] == run["run_hash"] == a.name
    assert run["tree_hash"] == package_tree_hash()
    assert set(run["methods"]) == {"option_rule", "demand_ceiling"}
