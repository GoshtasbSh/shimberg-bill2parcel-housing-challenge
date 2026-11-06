# These tests check tools/import_lint.py, the import boundary check behind make lint:
# no file imports another module's private name, and the API reaches the engine only
# through b2p.public (ARCH-1). Session V01 made them.
import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
API_FILE = Path("api/b2p_api/exports.py")
ENGINE_FILE = Path("engine/b2p/calibrate.py")


def load_lint() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "import_lint", ROOT / "tools" / "import_lint.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = load_lint()


def test_a_private_engine_name_imported_in_an_api_module_is_a_violation() -> None:
    problems = lint.check_source("from b2p.runs import _resolve\n", API_FILE)
    assert any("api/b2p_api/exports.py:1:" in p and "_resolve" in p for p in problems)


def test_a_private_name_imported_from_another_engine_module_is_a_violation() -> None:
    problems = lint.check_source("x = 1\nfrom b2p.runs import _resolve\n", ENGINE_FILE)
    assert problems == [
        "engine/b2p/calibrate.py:2: imports the private name _resolve from b2p.runs"
    ]


def test_a_function_local_private_import_is_a_violation() -> None:
    source = "def f() -> None:\n    from b2p_api.runs import _sentence\n"
    problems = lint.check_source(source, API_FILE)
    assert problems == [
        "api/b2p_api/exports.py:2: imports the private name _sentence from b2p_api.runs"
    ]


def test_a_public_engine_name_imported_in_an_api_module_is_a_violation() -> None:
    problems = lint.check_source("from b2p.runs import resolve_input\n", API_FILE)
    assert len(problems) == 1 and "b2p.public" in problems[0]


def test_a_bare_engine_package_import_in_an_api_module_is_a_violation() -> None:
    problems = lint.check_source("import b2p\n", API_FILE)
    assert len(problems) == 1 and "b2p.public" in problems[0]


def test_an_import_through_the_facade_is_allowed() -> None:
    source = "from b2p.public import RunManifest, __version__\nimport b2p.public\n"
    assert lint.check_source(source, API_FILE) == []


def test_a_module_aliased_to_a_private_name_is_allowed() -> None:
    source = "from b2p.compiler import ingest as _ingest\n"
    assert lint.check_source(source, ENGINE_FILE) == []


def test_a_private_name_imported_from_the_same_module_is_allowed() -> None:
    assert lint.check_source("from b2p.calibrate import _x\n", ENGINE_FILE) == []


def test_a_private_first_party_module_is_a_violation() -> None:
    problems = lint.check_source("import b2p._hidden\n", ENGINE_FILE)
    assert problems == [
        "engine/b2p/calibrate.py:1: imports the private module b2p._hidden"
    ]


def test_a_relative_private_import_from_a_sibling_is_a_violation() -> None:
    problems = lint.check_source("from .runs import _resolve\n", ENGINE_FILE)
    assert problems == [
        "engine/b2p/calibrate.py:1: imports the private name _resolve from b2p.runs"
    ]


def test_the_lint_exits_one_and_names_the_line_for_a_planted_violation(
    tmp_path: Path, capsys: object
) -> None:
    folder = tmp_path / "api" / "b2p_api"
    folder.mkdir(parents=True)
    (folder / "planted.py").write_text("\nfrom b2p.runs import _resolve\n")
    assert lint.main([str(tmp_path)]) == 1


def test_files_under_tests_folders_are_not_checked(tmp_path: Path) -> None:
    folder = tmp_path / "engine" / "b2p" / "tests"
    folder.mkdir(parents=True)
    (folder / "test_x.py").write_text("from b2p.runs import _resolve\n")
    assert lint.check_tree(tmp_path) == []


def test_the_real_tree_has_no_violations() -> None:
    assert lint.check_tree(ROOT) == []


# V05a closed three gaps the V01 review left (LOW1 to LOW3).


def test_an_engine_module_reached_through_the_bound_b2p_name_is_a_violation() -> None:
    source = "import b2p.public\n\nx = b2p.runs.run_simulation\n"
    problems = lint.check_source(source, API_FILE)
    assert len(problems) == 1
    assert (
        problems[0].startswith("api/b2p_api/exports.py:3:")
        and "b2p.runs" in problems[0]
    )


def test_names_through_the_facade_attribute_are_allowed() -> None:
    source = "import b2p.public\n\nx = b2p.public.run_simulation\nv = b2p.__version__\n"
    assert lint.check_source(source, API_FILE) == []


def test_a_private_attribute_of_a_facade_module_is_a_violation_in_the_api() -> None:
    source = (
        "from b2p.public import download as dl\n"
        "import b2p.public as pub\n"
        "dl._fetch(1)\n"
        "pub.registry._scan()\n"
        "getattr(dl, '_x')\n"
        "dl.__name__\n"
    )
    problems = lint.check_source(source, API_FILE)
    assert [p.split(" ")[0] for p in problems] == [
        "api/b2p_api/exports.py:3:",
        "api/b2p_api/exports.py:4:",
        "api/b2p_api/exports.py:5:",
    ]


def test_a_private_attribute_of_an_engine_module_inside_the_engine_is_allowed() -> None:
    source = "from b2p import store\n\nfiles = store._layer_files(root, 'x')\n"
    assert lint.check_source(source, ENGINE_FILE) == []


def test_import_module_with_an_engine_string_is_a_violation_in_the_api() -> None:
    source = (
        "import importlib\n"
        "from importlib import import_module\n"
        "importlib.import_module('b2p.runs')\n"
        "import_module('b2p.public')\n"
        "__import__('b2p.store')\n"
    )
    problems = lint.check_source(source, API_FILE)
    assert [p.split(" ")[0] for p in problems] == [
        "api/b2p_api/exports.py:3:",
        "api/b2p_api/exports.py:5:",
    ]


def test_import_module_of_a_private_module_is_a_violation_anywhere() -> None:
    source = "import importlib\nimportlib.import_module('b2p._hidden')\n"
    problems = lint.check_source(source, ENGINE_FILE)
    assert problems == [
        "engine/b2p/calibrate.py:2: imports the private module b2p._hidden"
    ]
