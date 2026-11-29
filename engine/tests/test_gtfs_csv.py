"""These tests check tools/gtfs_csv.py and the other-county GTFS register (Step 2
session C, team lead 2026-11-28): the collector's ten transit rows convert to valid
register entries (synthetic: Alachua's rows relabelled as Baker), the licence class
comes from the quoted text and never from her column, bus headway is allowed only
when she says yes and the class allows derived use, the county file merges into the
default register, and the transit fetch takes another county's licensed feeds only
on the statewide server. Nothing is fetched.
"""

import csv
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from b2p import gtfs_licences as gl

REPO = Path(__file__).resolve().parents[2]
PREP = REPO / "docs" / "reports" / "v2" / "V11a-prep" / "gtfs-licences.csv"
# a licence text the classifier reads as permissive (synthetic)
EVIDENCE = "serves_alachua_evidence"
CC0 = "Public Domain"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "gtfs_csv", REPO / "tools" / "gtfs_csv.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gtfs_csv"] = mod
    spec.loader.exec_module(mod)
    return mod


def _csv(tmp: Path, edit: dict[int, dict[str, str]] | None = None) -> Path:
    """The V11a-prep Alachua rows (no county column) as Baker rows."""
    with open(PREP, encoding="utf-8-sig") as fh:
        reader = csv.DictReader(x for x in fh if not x.startswith("#"))
        rows = list(reader)
    out = tmp / "transit-gtfs.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_ALL)
        from gtfs_csv import COLUMNS

        w.writerow(COLUMNS)
        for i, r in enumerate(rows):
            r = r | {"county_fips": "12003",
                     "serves_county_evidence": r.get(EVIDENCE, "")}  # fmt: skip
            r |= (edit or {}).get(i, {})
            w.writerow([r.get(c, "") for c in COLUMNS])
    return out


def test_the_rows_convert_to_valid_register_entries(
    tool: ModuleType, tmp_path: Path
) -> None:
    n = tool.convert(_csv(tmp_path), "12003", tmp_path / "12003.yaml")
    reg = gl.CountyRegister.model_validate(
        yaml.safe_load((tmp_path / "12003.yaml").read_text())
    )
    assert n == len(reg.agencies) == 10
    assert all(a.county_fips == "12003" for a in reg.agencies)
    assert not any(a.derived_use_allowed is True for a in reg.agencies)
    rts = reg.agencies[0]
    assert rts.feed_id == "regional-transit-system-rts-city-of-gainesville"
    assert rts.licence_class == gl.classify_licence(rts.licence_quote)


def test_headway_needs_her_yes_and_a_licence_that_allows_it(
    tool: ModuleType, tmp_path: Path
) -> None:
    edit = {0: {"licence_quote": CC0, "derived_use_allowed": "yes",
                "licence_url": "https://example.org/licence"},
            1: {"derived_use_allowed": "yes"}}  # fmt: skip
    tool.convert(_csv(tmp_path, edit), "12003", tmp_path / "12003.yaml")
    reg = gl.CountyRegister.model_validate(
        yaml.safe_load((tmp_path / "12003.yaml").read_text())
    )
    first, second = reg.agencies[0], reg.agencies[1]
    assert (
        first.licence_class in gl.DERIVED_CLASSES and first.derived_use_allowed is True
    )
    assert second.derived_use_allowed == "unknown"  # yes, but no feed or licence


def test_alachua_keeps_its_curated_register(tool: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="curated"):
        tool.convert(_csv(tmp_path), "12001", tmp_path / "x.yaml")


def test_a_county_file_merges_into_the_default_register(
    tool: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "counties"
    edit = {0: {"licence_quote": CC0, "derived_use_allowed": "yes",
                "licence_url": "https://example.org/licence"}}  # fmt: skip
    tool.convert(_csv(tmp_path, edit), "12003", folder / "12003.yaml")
    alone = gl.load_register()
    monkeypatch.setattr(gl, "COUNTY_REGISTERS", folder)
    merged = gl.load_register()
    assert merged.agencies[: len(alone.agencies)] == alone.agencies
    assert gl.licensed_feeds("12003", merged) == [
        "regional-transit-system-rts-city-of-gainesville"
    ]
    assert gl.licensed_feeds("12001", merged) == gl.licensed_feeds("12001", alone)

    spec = importlib.util.spec_from_file_location(
        "transit_gtfs_fetch_t", REPO / "layers" / "transit-gtfs" / "fetch.py"
    )
    assert spec is not None and spec.loader is not None
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    assert fetch.register_feeds([11, 12, 13]) == {
        12: [
            (
                "regional-transit-system-rts-city-of-gainesville",
                "https://go-rts.com/wp-content/uploads/2026/08/RTSGTFS_Fall2026-1.zip",
            )
        ]
    }
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    with pytest.raises(ValueError, match="Alachua only"):
        fetch.fetch(tmp_path / "out", [11, 12])
