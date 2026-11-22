# These tests check b2p.public, the one door from the API into the engine (ARCH-1):
# every listed name resolves to the engine object it names, and importing the door
# loads no engine module until a name is asked for. Session V01 made them.
import importlib
import subprocess
import sys

import b2p.public as public

HEAVY = (
    "duckdb",
    "pyarrow",
    "shapely",
    "numpy",
    "b2p.pipeline",
    "b2p.simulate",
    "b2p.store",
)


def test_every_exported_name_is_the_engine_object_it_names() -> None:
    for name, (module, attr) in public.LAZY.items():
        target = importlib.import_module(module)
        expected = target if attr is None else getattr(target, attr)
        assert getattr(public, name) is expected, name


def test_all_lists_exactly_the_lazy_names_and_the_version() -> None:
    assert sorted(public.__all__) == sorted([*public.LAZY, "__version__"])


def test_dir_lists_the_exported_names() -> None:
    assert set(public.__all__) <= set(dir(public))


def test_an_unknown_name_raises_attribute_error() -> None:
    try:
        public.no_such_name  # noqa: B018
    except AttributeError as exc:
        assert "no_such_name" in str(exc)
    else:
        raise AssertionError("expected AttributeError")


def test_importing_the_facade_loads_no_engine_module_or_heavy_library() -> None:
    code = (
        "import sys, b2p.public\n"
        "print(sorted(m for m in sys.modules if m.startswith('b2p.') "
        f"or m in {HEAVY!r}))"
    )
    out = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        close_fds=False,  # posix_spawn: a fork after a 2.x run can crash (V21)
    ).stdout
    assert out.strip() == "['b2p.public']"


def test_asking_for_one_name_loads_only_its_engine_module() -> None:
    code = (
        "import sys\nfrom b2p.public import load_config\n"
        f"print([m for m in {HEAVY!r} if m in sys.modules])"
    )
    out = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        close_fds=False,  # posix_spawn: a fork after a 2.x run can crash (V21)
    ).stdout
    assert out.strip() == "[]"
