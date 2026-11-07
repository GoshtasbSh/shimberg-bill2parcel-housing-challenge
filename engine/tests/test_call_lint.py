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


def test_the_provider_marker_is_green_and_forged_elsewhere_is_red() -> None:
    marked = (
        "import urllib.request\n"
        "o = urllib.request.build_opener(  # http-lint: allow provider-navigator\n"
        "    h\n)\n"
    )
    assert http_problems(marked, PROVIDER) == []
    assert any(":2:" in p for p in http_problems(marked, ENGINE))
    assert any(":2:" in p for p in http_problems(marked, INGEST))


def test_the_provider_exception_is_dated_and_names_v05b() -> None:
    file, why = lint.HTTP.allow["provider-navigator"]
    assert file == PROVIDER.as_posix()
    assert "V05b" in why and "2026-11-05" in why
