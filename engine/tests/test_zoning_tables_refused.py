# These tests check that the two hand-written zoning class tables are refused when a row
# is broken: lookup.yaml of zoning-proxy and classes.yaml of zoning-verified, and that
# the proxy fetch refuses a layer without a last edit date. Session 03 made them; each
# bad table is a changed copy of the committed one written into tmp_path.
import importlib.util
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from synth import REAL_LAYERS, local_server
from test_arcgis import LAYER, ArcgisLike, syn_info
from test_layer_zoning_proxy import SYN_CODES, data, flu_features

__all__ = ["data"]  # pytest fixture used by name below


def _load(layer: str) -> ModuleType:
    path = REAL_LAYERS / layer / "fetch.py"
    spec = importlib.util.spec_from_file_location(
        f"syn_tables_{path.parent.name}", path
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ZP = _load("zoning-proxy")
ZV = _load("zoning-verified")


def bad_copy(
    tmp_path: Path, layer: str, name: str, change: Callable[[dict[str, Any]], None]
) -> Path:
    """Write the committed table with one change into tmp_path; return its path."""
    table = yaml.safe_load((REAL_LAYERS / layer / name).read_text(encoding="utf-8"))
    change(table)
    path = tmp_path / name
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    return path


def bad_lookup(tmp_path: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    return bad_copy(tmp_path, "zoning-proxy", "lookup.yaml", change)


def test_a_lookup_row_without_a_required_key_is_refused(tmp_path: Path) -> None:
    path = bad_lookup(tmp_path, lambda t: t["use_codes"]["001"].pop("page"))
    with pytest.raises(ValueError, match="lookup row 001 lacks one of"):
        ZP.load_lookup(path)


@pytest.mark.parametrize(
    ("code", "conf"), [("UNK", 0.5), ("WAT", 1.5), ("WAT", True), ("WAT", None)]
)
def test_a_lookup_confidence_without_a_class_or_outside_zero_to_one_is_refused(
    tmp_path: Path, code: str, conf: Any
) -> None:
    def change(table: dict[str, Any]) -> None:
        table["flu_l2"][code]["confidence"] = conf
        if code == "WAT":
            table["flu_l2"][code]["class"] = "other"

    path = bad_lookup(tmp_path, change)
    with pytest.raises(ValueError, match=f"lookup row {code}: confidence"):
        ZP.load_lookup(path)


def test_a_lookup_row_with_a_blank_reason_is_refused(tmp_path: Path) -> None:
    path = bad_lookup(tmp_path, lambda t: t["flu_l2"]["WAT"].update(reason="  "))
    with pytest.raises(ValueError, match="lookup row WAT has no reason"):
        ZP.load_lookup(path)


def test_a_lookup_exclude_naming_an_unknown_class_is_refused(tmp_path: Path) -> None:
    path = bad_lookup(tmp_path, lambda t: t["use_codes"]["001"].update(exclude=["x"]))
    with pytest.raises(ValueError, match="lookup row 001: exclude names an unknown"):
        ZP.load_lookup(path)


@pytest.mark.parametrize(
    "change", [{"decides": "zoning"}, {"class": None, "confidence": None}]
)
def test_a_use_code_that_decides_nothing_or_has_no_class_is_refused(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    path = bad_lookup(tmp_path, lambda t: t["use_codes"]["001"].update(change))
    with pytest.raises(ValueError, match="lookup row 001: decides use_code or flu"):
        ZP.load_lookup(path)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """An FLU layer whose metadata states no last edit date."""
    state = {"info": syn_info(editingInfo={}), "features": flu_features(SYN_CODES)}
    with local_server(state, ArcgisLike) as url:  # type: ignore[arg-type]
        monkeypatch.setenv("B2P_ZONING_PROXY_BASE_URL", url + LAYER)
        yield


def test_proxy_fetch_refuses_a_layer_without_a_last_edit_date(
    server: None, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="states no last edit date"):
        ZP.fetch(tmp_path, [11])
    assert not list(tmp_path.glob("co_no=*"))


def _first_code(table: dict[str, Any], zclass: str, ref: str) -> None:
    code = next(iter(table["codes"]))
    table["codes"][code] = [zclass, ref]


def test_a_verified_class_outside_the_eight_classes_is_refused(tmp_path: Path) -> None:
    path = bad_copy(
        tmp_path,
        "zoning-verified",
        "classes.yaml",
        lambda t: _first_code(t, "duplex", "nd"),
    )
    with pytest.raises(ValueError, match="classes.yaml: 0000ND has class 'duplex'"):
        ZV.load_classes(path)


def test_a_verified_code_citing_evidence_that_does_not_exist_is_refused(
    tmp_path: Path,
) -> None:
    path = bad_copy(
        tmp_path,
        "zoning-verified",
        "classes.yaml",
        lambda t: _first_code(t, "other", "no-such"),
    )
    with pytest.raises(ValueError, match="ref 'no-such'"):
        ZV.load_classes(path)
