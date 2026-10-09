"""This module loads a layer script by its file path, since layers are not a package, so
tests can reach its helpers and caps. Session 03 made it to replace fifteen copies of
the same loader in its tests.
"""

import importlib.util
from types import ModuleType

from synth import REAL_LAYERS


def load_script(layer: str, script: str = "fetch.py") -> ModuleType:
    """Return layers/<layer>/<script> as a new module, a fresh copy on every call."""
    path = REAL_LAYERS / layer / script
    name = f"syn_{layer.replace('-', '_')}_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
