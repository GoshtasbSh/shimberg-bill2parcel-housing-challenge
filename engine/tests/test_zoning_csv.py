"""These tests check tools/zoning_csv.py and the other-county path of the zoning-rules
layer (Step 2 session C, team lead 2026-11-28, plan question 5): the converter
reproduces every Alachua field rules.yaml took from the same 1,181-row CSV, writes a
valid table for another county (synthetic: the Alachua rows relabelled as Baker),
and the layer writes that county's partition on the statewide server only, beside an
unchanged Alachua partition. Nothing is fetched.
"""

import csv
import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pyarrow.parquet as pq
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
PREP = REPO / "docs" / "reports" / "v2" / "V11a-prep" / "zoning-adu-parking.csv"
RULES = REPO / "layers" / "zoning-rules" / "rules.yaml"
KEYS = ("status", "value", "number", "unit", "section", "url", "access_date",
        "reason", "checked_url", "note")  # fmt: skip


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    return _load("zoning_csv", REPO / "tools" / "zoning_csv.py")


@pytest.fixture(scope="module")
def layer() -> ModuleType:
    return _load("zoning_rules_fetch_t", REPO / "layers" / "zoning-rules" / "fetch.py")


def test_every_alachua_field_from_the_csv_is_reproduced(tool: ModuleType) -> None:
    rows = tool.read_rows(PREP)
    assert len(rows) == 1181
    got = {r["prep_line"]: r for d in tool.to_table(rows, "12001")["districts"]
           for r in d["fields"].values() if "prep_line" in r}  # fmt: skip
    real = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    n = 0
    for d in real["districts"]:
        for r in d["fields"].values():
            if "prep_line" not in r:
                continue  # added after the CSV (V11a WP2, V11e)
            n += 1
            want = {k: r.get(k) for k in KEYS}
            if want["access_date"] is not None:
                want["access_date"] = str(want["access_date"])
            assert {k: got[r["prep_line"]].get(k) for k in KEYS} == want, r["prep_line"]
    assert n == 1169


def _baker_csv(tmp: Path) -> Path:
    with open(PREP, encoding="utf-8-sig") as fh:
        lines = [x for x in fh if not x.startswith("#")]
    reader = csv.DictReader(lines)
    out = tmp / "zoning-adu-parking.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_ALL)
        cols = ["county_fips", *(reader.fieldnames or [])]
        w.writerow(cols)
        for r in reader:
            w.writerow(["12003", *(r[c] for c in cols[1:])])
    return out


def test_another_county_gets_a_valid_table(tool: ModuleType, layer: ModuleType,
                                           tmp_path: Path) -> None:  # fmt: skip
    dst = tmp_path / "counties" / "12003.yaml"
    n = tool.convert(_baker_csv(tmp_path), "12003", dst)
    t = layer.read_table(dst)
    assert n == len(t.districts) and t.county_fips == "12003"
    keys = [j.key for j in t.jurisdictions]
    assert keys == [f"12003:{i:02d}" for i in range(1, 11)]
    assert all(j.zoning_map is not None for j in t.jurisdictions)
    for d in t.districts:
        assert d.zone_codes == (d.district,)
        assert set(layer.FIELDS) <= set(d.fields)
    lot = t.districts[0].fields["max_units_by_right"]  # not a collector field
    assert lot.status == "NOT FOUND" and lot.reason == tool.NOT_RECORDED


def test_alachua_keeps_its_curated_table(tool: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="curated"):
        tool.convert(PREP, "12001", tmp_path / "x.yaml")


def test_a_bad_status_names_its_line(tool: ModuleType, tmp_path: Path) -> None:
    src = _baker_csv(tmp_path)
    text = src.read_text(encoding="utf-8").splitlines()
    text[5] = text[5].replace('"cited"', '"maybe"')
    src.write_text("\n".join(text) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 6: status 'maybe'"):
        tool.convert(src, "12003", tmp_path / "y.yaml")
    assert not (tmp_path / "y.yaml").exists()


def _digest(folder: Path) -> str:
    return hashlib.sha256((folder / "part.parquet").read_bytes()).hexdigest()


def test_the_layer_writes_the_county_on_the_server_only(
    tool: ModuleType, layer: ModuleType, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    folder = tmp_path / "counties"
    tool.convert(_baker_csv(tmp_path), "12003", folder / "12003.yaml")
    alone = tmp_path / "alone"
    monkeypatch.delenv("B2P_STATEWIDE", raising=False)
    layer.fetch(alone, [11], folder)
    with pytest.raises(ValueError, match="Alachua only"):
        layer.fetch(tmp_path / "x", [11, 12], folder)
    monkeypatch.setenv("B2P_STATEWIDE", "1")
    both = tmp_path / "both"
    layer.fetch(both, [11, 12, 13], folder)  # 13 (Bay) has no table: skipped
    assert sorted(p.name for p in both.iterdir()) == ["co_no=11", "co_no=12"]
    assert _digest(both / "co_no=11") == _digest(alone / "co_no=11")
    t = pq.read_table(both / "co_no=12" / "part.parquet")
    assert set(t.column("co_no").to_pylist()) == {12}
    assert set(t.column("county_fips").to_pylist()) == {"12003"}
    with pytest.raises(ValueError, match="no table"):
        layer.fetch(tmp_path / "none", [13], folder)
