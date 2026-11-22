"""This module builds a run's identity (ARCH-4, A2-M2): run_hash is the sha256 of the
canonical JSON of inputs (content hashes, ids and run settings only), the store's lock
sha, the engine version, the engine tree hash and the fully resolved methods map.

Session V04 made it. No absolute path, time or out or data folder enters run_hash, so
the same inputs give the same run folder name on any machine. resolve_methods lives in
b2p.methods since V17 (the closed method registry, A2-M1) and is re-exported here.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from b2p import __version__
from b2p.methods import SLOTS, resolve_methods
from b2p.treehash import package_tree_hash

FIELDS = frozenset({"inputs", "lock_sha", "engine_version", "tree_hash", "methods"})
_METHOD = re.compile(r"[a-z][a-z0-9_]*@[0-9A-Za-z.+-]+")
__all__ = [
    "FIELDS",
    "SLOTS",
    "methods_ref",
    "resolve_methods",
    "run_hash",
    "run_identity",
]


def _check_methods(methods: object) -> None:
    if not isinstance(methods, Mapping) or not methods:
        raise ValueError(
            "refused: a run identity needs the resolved methods map {slot: id@version}"
        )
    missing = sorted(SLOTS - set(methods))
    if missing:
        raise ValueError(f"refused: the methods map lacks slot(s) {', '.join(missing)}")
    for slot, method in methods.items():
        if not isinstance(slot, str) or not isinstance(method, str):
            raise ValueError(f"refused: methods map entry {slot!r}: {method!r}")
        if _METHOD.fullmatch(method) is None:
            raise ValueError(f"refused: method {slot}={method!r} is not id@version")


def run_hash(fields: Mapping[str, Any]) -> str:
    """Return the sha256 hex of the canonical JSON of a run identity.

    fields holds exactly inputs, lock_sha, engine_version, tree_hash and methods.
    Raise ValueError (starting "refused:") for a missing or extra field or a methods
    map that is absent, empty, lacks a slot or holds a value that is not id@version.
    """
    keys = set(fields)
    if "methods" not in keys:
        raise ValueError("refused: a run identity without a methods map")
    if keys != FIELDS:
        extra, gone = sorted(keys - FIELDS), sorted(FIELDS - keys)
        raise ValueError(
            f"refused: a run identity holds exactly {', '.join(sorted(FIELDS))}"
            f" (extra: {', '.join(extra) or 'none'};"
            f" missing: {', '.join(gone) or 'none'})"
        )
    _check_methods(fields["methods"])
    text = json.dumps(
        dict(fields),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def methods_ref(methods: Mapping[str, str]) -> str:
    """Return the sha256 hex of a methods map's canonical JSON (A2-M2 methods_ref).

    Session V09 added it: run.json and answers.json carry the map once, each Figure
    only this short reference. Raise ValueError (starting "refused:") for a map that
    run_hash would refuse.
    """
    _check_methods(methods)
    text = json.dumps(
        dict(sorted(methods.items())),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_identity(
    inputs: Mapping[str, Any], lock_sha: str | None, methods: Mapping[str, str]
) -> dict[str, Any]:
    """Return the run identity fields with this engine's version and tree hash."""
    return {
        "inputs": dict(inputs),
        "lock_sha": lock_sha,
        "engine_version": __version__,
        "tree_hash": package_tree_hash(),
        "methods": dict(sorted(methods.items())),
    }
