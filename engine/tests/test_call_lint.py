# These tests check tools/call_lint.py, the banned-call check behind make lint: files
# are put in place only through b2p.io (ARCH-6), so os.replace, os.rename,
# Path.replace and Path.rename are red outside it and its allowlisted spots.
# Session V05a made them.
import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
ENGINE = Path("engine/b2p/calibrate.py")


def load_lint() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "call_lint", ROOT / "tools" / "call_lint.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = load_lint()


def check(source: str, rel: Path = ENGINE) -> list[str]:
    return lint.check_source(source, rel)


def test_os_replace_is_red_with_file_and_line() -> None:
    problems = check("import os\n\nos.replace('a', 'b')\n")
    assert len(problems) == 1
    assert problems[0].startswith("engine/b2p/calibrate.py:3:")
    assert "os.replace" in problems[0]


def test_os_rename_and_an_aliased_os_are_red() -> None:
    problems = check(
        "import os as o\nimport os\no.rename('a', 'b')\nos.renames(1, 2)\n"
    )
    assert [p.split(" ")[0] for p in problems] == [
        "engine/b2p/calibrate.py:3:",
        "engine/b2p/calibrate.py:4:",
    ]


def test_path_rename_and_path_replace_are_red() -> None:
    source = "from pathlib import Path\nPath('a').rename(Path('b'))\nx.replace(dst)\n"
    problems = check(source)
    assert [p.split(" ")[0] for p in problems] == [
        "engine/b2p/calibrate.py:2:",
        "engine/b2p/calibrate.py:3:",
    ]


def test_from_os_import_replace_is_red() -> None:
    problems = check("from os import path, replace as r, rename\n")
    assert len(problems) == 2
    assert all(p.startswith("engine/b2p/calibrate.py:1:") for p in problems)


def test_str_replace_and_dataframe_rename_are_green() -> None:
    source = (
        "s = 'a'.replace('a', 'b')\n"
        "df = df.rename(columns={'a': 'b'})\n"
        "d = d.replace(year=2020)\n"
        "t = text.replace(old, new, 1)\n"
    )
    assert check(source) == []


def test_b2p_io_itself_is_allowed() -> None:
    assert check("import os\nos.replace(a, b)\n", Path("engine/b2p/io.py")) == []


def test_an_allowlisted_marker_in_its_own_file_is_green() -> None:
    source = "import os\nos.replace(path, bad)  # io-lint: allow jobs-quarantine\n"
    assert check(source, Path("api/b2p_api/jobs.py")) == []
    transient = "import os\nos.replace(src, dst)  # io-lint: allow transient-replace\n"
    assert check(transient, Path("engine/b2p/transient.py")) == []


def test_a_marker_in_another_file_or_with_an_unknown_key_is_red() -> None:
    moved = "import os\nos.replace(a, b)  # io-lint: allow jobs-quarantine\n"
    assert any(":2:" in p for p in check(moved))
    unknown = "import os\nos.replace(a, b)  # io-lint: allow because\n"
    problems = check(unknown, Path("api/b2p_api/jobs.py"))
    assert any("because" in p for p in problems)


def test_an_unused_allowlist_entry_is_reported_by_check_tree(tmp_path: Path) -> None:
    for rel in lint.ALLOW_FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x = 1\n", encoding="utf-8")
    problems = lint.check_tree(tmp_path)
    assert any("jobs-quarantine" in p and "unused" in p for p in problems)


def test_a_planted_tree_is_red_and_tests_are_skipped(tmp_path: Path) -> None:
    bad = tmp_path / "layers" / "x" / "fetch.py"
    bad.parent.mkdir(parents=True)
    bad.write_text("import os\nos.rename(a, b)\n", encoding="utf-8")
    skipped = tmp_path / "engine" / "tests" / "test_x.py"
    skipped.parent.mkdir(parents=True)
    skipped.write_text("import os\nos.rename(a, b)\n", encoding="utf-8")
    problems = [p for p in lint.check_tree(tmp_path) if "unused" not in p]
    assert [p.split(" ")[0] for p in problems] == ["layers/x/fetch.py:2:"]
    assert lint.main([str(tmp_path)]) == 1


def test_the_repo_is_clean() -> None:
    assert lint.check_tree(ROOT) == []


# HTTP rule set (ARCH-6): one HTTP guard, b2p.transport; every other opener is red.
INGEST = Path("engine/b2p/compiler/ingest.py")
PROVIDER = Path("engine/b2p/compiler/provider.py")


def http_problems(source: str, rel: Path = ENGINE) -> list[str]:
    return [p for p in check(source, rel) if "io-lint" not in p]


def test_a_planted_urlopen_and_build_opener_are_red_with_file_and_line() -> None:
    source = (
        "import urllib.request\n"
        "urllib.request.urlopen('https://x.org')\n"
        "o = urllib.request.build_opener()\n"
        "d = urllib.request.OpenerDirector()\n"
    )
    problems = http_problems(source)
    assert [p.split(" ")[0] for p in problems] == [
        "engine/b2p/calibrate.py:2:",
        "engine/b2p/calibrate.py:3:",
        "engine/b2p/calibrate.py:4:",
    ]


def test_a_planted_urlopen_inside_ingest_is_red_at_its_line() -> None:
    lines = (ROOT / INGEST).read_text(encoding="utf-8").splitlines()
    assert http_problems("\n".join(lines) + "\n", INGEST) == []
    planted = [*lines, "", "", "def _leak(url: str) -> object:"]
    planted.append("    return urllib.request.urlopen(url)")
    planted.append("_o = urllib.request.build_opener()")
    problems = http_problems("\n".join(planted) + "\n", INGEST)
    n = len(planted)
    assert [p.split(" ")[0] for p in problems] == [
        f"{INGEST.as_posix()}:{n - 1}:",
        f"{INGEST.as_posix()}:{n}:",
    ]


def test_alias_and_from_import_forms_are_red() -> None:
    cases = [
        "import urllib.request as ur\nur.urlopen(u)\n",
        "from urllib.request import urlopen\n",
        "from urllib.request import build_opener as b\n",
        "from urllib.request import OpenerDirector\n",
        "from urllib import request\nrequest.build_opener()\n",
        "from urllib import request as r\nr.OpenerDirector()\n",
        "import requests\n",
        "import httpx as h\n",
        "from urllib3 import PoolManager\n",
        "import aiohttp.client\n",
        "from requests.adapters import HTTPAdapter\n",
        "import http.client\nhttp.client.HTTPSConnection('x')\n",
        "from http.client import HTTPConnection\n",
    ]
    for source in cases:
        assert http_problems(source), source


def test_urllib_request_types_and_http_client_types_are_green() -> None:
    source = (
        "import urllib.request\nimport http.client\n"
        "r = urllib.request.Request('https://x.org')\n"
        "h: urllib.request.BaseHandler\n"
        "e = http.client.HTTPException\n"
        "from http.client import HTTPResponse\n"
    )
    assert http_problems(source) == []


def test_transport_itself_is_green() -> None:
    source = "import urllib.request\no = urllib.request.OpenerDirector()\n"
    assert http_problems(source, Path("engine/b2p/transport.py")) == []


def test_the_provider_marker_is_gone_so_a_planted_opener_in_provider_is_red() -> None:
    # V05b moved the NaviGator call onto transport.open_url and removed the dated
    # provider-navigator exception; a marked opener in provider.py is now red.
    assert "provider-navigator" not in lint.HTTP.allow
    marked = (
        "import urllib.request\n"
        "o = urllib.request.build_opener(  # http-lint: allow provider-navigator\n"
        "    h\n)\n"
    )
    problems = http_problems(marked, PROVIDER)
    assert any(":2:" in p and "not allowlisted" in p for p in problems)
    assert any(":2:" in p and "build_opener" in p for p in problems)


def test_a_planted_urlopen_or_build_opener_in_the_real_provider_is_red() -> None:
    lines = (ROOT / PROVIDER).read_text(encoding="utf-8").splitlines()
    assert http_problems("\n".join(lines) + "\n", PROVIDER) == []
    planted = [*lines, "", "import urllib.request"]
    planted.append("_o = urllib.request.build_opener()")
    planted.append("_r = urllib.request.urlopen('https://api.ai.it.ufl.edu/v1')")
    problems = http_problems("\n".join(planted) + "\n", PROVIDER)
    n = len(planted)
    assert [p.split(" ")[0] for p in problems] == [
        f"{PROVIDER.as_posix()}:{n - 1}:",
        f"{PROVIDER.as_posix()}:{n}:",
    ]


def test_urlretrieve_is_red_in_every_form() -> None:
    cases = [
        "import urllib.request\nurllib.request.urlretrieve(u, f)\n",
        "from urllib.request import urlretrieve\n",
        "from urllib import request as r\nr.urlretrieve(u)\n",
    ]
    for source in cases:
        assert any("urlretrieve" in p for p in http_problems(source)), source


def io_problems(source: str, rel: Path = ENGINE) -> list[str]:
    return [p for p in check(source, rel) if "urllib" not in p]


def test_shutil_move_is_red_in_every_form() -> None:
    cases = [
        "import shutil\nshutil.move(a, b)\n",
        "import shutil as sh\nsh.move(a, b)\n",
        "from shutil import move\n",
        "from shutil import move as mv\n",
    ]
    for source in cases:
        problems = io_problems(source)
        assert any("shutil.move" in p for p in problems), source
    assert io_problems("import shutil\nshutil.copyfile(a, b)\n") == []
    assert io_problems("x.move(a, b)\n") == []


def test_shutil_move_is_green_in_b2p_io() -> None:
    assert check("import shutil\nshutil.move(a, b)\n", Path("engine/b2p/io.py")) == []


# --- rule set spawn (V21, lead decision after V23's SIGSEGV): no fork --------------


def test_subprocess_and_fork_are_red_in_engine_and_api_code() -> None:
    src = (
        "import os\nimport subprocess\nfrom subprocess import Popen\n"
        "subprocess.run(['git'])\nsubprocess.check_output(['x'])\nos.fork()\n"
        "os.system('x')\nos.posix_spawn('/bin/x', ['x'], {})\n"
    )
    for rel in (ENGINE, Path("api/b2p_api/runs.py")):
        problems = check(src, rel)
        joined = " ".join(problems)
        for name in ("subprocess.Popen", "subprocess.run", "subprocess.check_output",
                     "os.fork", "os.system", "os.posix_spawn"):  # fmt: skip
            assert name in joined, (rel, name)
        assert all("use b2p.io.spawn" in p for p in problems)


def test_spawn_is_free_in_b2p_io_the_supervisor_tools_and_bench() -> None:
    src = (
        "import os\nimport subprocess\nsubprocess.run(['x'])\n"
        "os.posix_spawn('/x', [], {})\n"
    )
    for rel in ("engine/b2p/io.py", "api/b2p_api/supervisor.py",
                "tools/call_lint.py", "bench/cases/__init__.py"):  # fmt: skip
        assert check(src, Path(rel)) == [], rel


def test_subprocess_error_types_stay_green() -> None:
    src = (
        "import subprocess\n"
        "try:\n    pass\nexcept (subprocess.SubprocessError, OSError):\n    pass\n"
    )
    assert check(src) == []


def test_the_repo_has_no_spawn_outside_b2p_io() -> None:
    assert [p for p in lint.check_tree(ROOT) if "b2p.io.spawn" in p] == []


# --- V21 (V23 checker finding, lead 2026-11-22): the spawn rules cover tests too ------


def test_a_raw_process_start_in_a_test_file_is_flagged(tmp_path: Path) -> None:
    """A test that forks after pyarrow, DuckDB or threads ran in the same pytest
    process can crash on macOS (SIGSEGV), so tests start processes with
    b2p.io.spawn too; a new raw start in a test file is flagged."""
    tests = tmp_path / "engine" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text(
        "import subprocess\nsubprocess.run(['git', 'status'])\n", encoding="utf-8"
    )
    problems = [p for p in lint.check_tree(tmp_path) if "unused" not in p]
    assert any(
        "engine/tests/test_x.py:2" in p and "b2p.io.spawn" in p for p in problems
    )


def test_the_cli_tests_start_their_processes_with_spawn() -> None:
    for name in ("test_cli_imports.py", "test_cli.py"):
        rel = Path("engine/tests") / name
        assert name not in {Path(f).name for f in lint.SPAWN_TEST_EXEMPT}
        source = (ROOT / rel).read_text(encoding="utf-8")
        assert lint.check_source(source, rel) == [], name


def test_every_exempt_test_file_names_its_reason_and_exists() -> None:
    for file, why in lint.SPAWN_TEST_EXEMPT.items():
        assert (ROOT / file).is_file(), file
        assert why.strip(), file
