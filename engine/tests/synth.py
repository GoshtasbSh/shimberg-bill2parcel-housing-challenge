"""This module writes clearly synthetic test fixtures into a temporary folder.

No fixture is committed as a data file; every helper builds one when a test runs.
Session 02 made it for the registry tests; later Session 02 tasks add generators.
"""

import shutil
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]
REAL_LAYERS = REPO / "layers"
HEADER = "# Synthetic layer manifest written by engine/tests/synth.py.\n"
HEADER += "# Session 02 made it for tests; it describes no real data.\n"


def layer_manifest(layer_id: str, **changes: Any) -> dict[str, Any]:
    """Return a valid synthetic layer manifest mapping, with any fields changed."""
    data: dict[str, Any] = {
        "id": layer_id,
        "name": f"Synthetic layer {layer_id}",
        "source_url": "https://example.org/synthetic",
        "license": "public domain",
        "fetch_command": f"b2p data fetch {layer_id}",
        "join_key": "parcel_id",
        "fields": ["parcel_id"],
        "consumer_steps": ["pro_forma"],
        "refresh_cadence": "yearly",
        "status": "stale",
        "coverage": "none",
        "snapshot": None,
        "known_limits": [],
    }
    data.update(changes)
    return data


def write_yaml(path: Path, data: object, header: str = "") -> Path:
    """Write data as YAML under an optional comment header and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def add_layer_folder(layers: Path, manifest: dict[str, Any]) -> Path:
    """Write layers/<id>/manifest.yaml and add the layer to layers/index.yaml."""
    layer_id = manifest["id"]
    path = write_yaml(layers / layer_id / "manifest.yaml", manifest, HEADER)
    index_path = layers / "index.yaml"
    index: dict[str, Any] = {"layers": []}
    if index_path.exists():
        index = yaml.safe_load(index_path.read_text(encoding="utf-8"))
    entry = {
        "id": layer_id,
        "name": manifest["name"],
        "consumer_steps": manifest["consumer_steps"],
    }
    index["layers"].append(entry)
    write_yaml(index_path, index, "# Synthetic layer index.\n")
    return path


def copy_real_layers(dest: Path) -> Path:
    """Copy the repo layers folder, without bytecode caches, into dest; return it."""
    shutil.copytree(REAL_LAYERS, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return dest


def write_assumptions_citing(
    folder: Path, layer_id: str, keys: list[str], set_id: str = "syn-set"
) -> Path:
    """Write a synthetic assumption set whose given keys cite the layer as source."""
    items = [
        {
            "key": key,
            "value": 1.0,
            "unit": "USD per sqft per month",
            "step": "pro_forma",
            "source": {"kind": "layer", "ref": layer_id, "verified": False},
        }
        for key in keys
    ]
    items.append(
        {
            "key": "syn_estimate_only",
            "value": 0.5,
            "unit": "share",
            "step": "pro_forma",
            "source": {"kind": "estimate", "ref": None, "verified": False},
        }
    )
    data = {
        "id": set_id,
        "version": "1.0.0",
        "title": "Synthetic",
        "assumptions": items,
    }
    return write_yaml(folder / f"{set_id}.yaml", data, "# Synthetic assumption set.\n")


def layer_form(layer_id: str = "syn-rents", **changes: Any) -> dict[str, Any]:
    """Return a synthetic add-layer form mapping, with any fields changed."""
    data: dict[str, Any] = {
        "name": "Synthetic City A rents",
        "id": layer_id,
        "source_url": "https://example.org/synthetic-rents",
        "license": "public domain",
        "free_path": None,
        "fetch_command": None,
        "join_key": "county_fips",
        "fields": ["county_fips", "median_rent"],
        "consumer_steps": ["pro_forma"],
        "refresh_cadence": "yearly",
    }
    data.update(changes)
    return data
