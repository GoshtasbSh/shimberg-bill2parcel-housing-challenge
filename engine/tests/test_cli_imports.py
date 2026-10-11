"""These tests check that the b2p command line starts without the simulation stack.

Compile, compile-eval and validate never touch scipy, pyarrow or numpy, so importing
b2p.cli must not load them; the commands that do import them inside their handlers.
The layer registry, store and input-manifest models are kept out the same way.
The Session 07 recheck made them (findings PERF-1 and PERF-3).
"""

import os
import subprocess
import sys

HEAVY = ("scipy", "pyarrow", "numpy")


def test_importing_the_cli_loads_no_simulation_stack() -> None:
    code = (
        "import sys, b2p.cli; "
        f"print(','.join(m for m in {HEAVY!r} if m in sys.modules))"
    )
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    out = subprocess.run(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert out.stdout.strip() == ""


def test_light_names_are_the_same_objects_the_engine_uses() -> None:
    from b2p import aggregate, pipeline, runnames

    assert aggregate.METRICS is runnames.METRICS
    assert aggregate.METRICS == ("permits_authorized", "completions", "stock")
    assert pipeline.DEFAULT_SCENARIOS is runnames.DEFAULT_SCENARIOS


# The layer registry, store, download and input-manifest models serve the data,
# validate, schemas and run commands only; compile and compile-eval start without them.
DATA_STACK = (
    "b2p.assumptions",
    "b2p.download",
    "b2p.manifests",
    "b2p.parcels_view",
    "b2p.registry",
    "b2p.store",
    "multiprocessing",
)


def test_importing_the_cli_loads_no_data_stack() -> None:
    code = (
        "import sys, b2p.cli; "
        f"print(','.join(m for m in {DATA_STACK!r} if m in sys.modules))"
    )
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    out = subprocess.run(  # noqa: S603 (fixed argument list)
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert out.stdout.strip() == ""
