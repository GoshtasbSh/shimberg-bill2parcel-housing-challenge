"""These tests check tools/fees_csv.py (Step 2 session C, team lead 2026-11-28), the
converter of the data collector's impact-fee CSV into layers/impact-fees/fees.yaml:
the committed 66 groups go to CSV and back unchanged, the written file passes the
layer's validator, and a bad row is refused with its line. The fee rows are the
committed layer's; nothing is fetched.
"""

import csv
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
FEES = REPO / "layers" / "impact-fees" / "fees.yaml"


def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "fees_csv", REPO / "tools" / "fees_csv.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fees_csv"] = mod
    spec.loader.exec_module(mod)
    return mod


def _rows(path: Path) -> list[list[str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def test_the_66_groups_round_trip_through_the_collector_csv(tmp_path: Path) -> None:
    t = tool()
    assert t.to_csv(FEES, tmp_path / "fees.csv") == 66
    assert t.to_yaml(tmp_path / "fees.csv", tmp_path / "fees.yaml") == 66
    a = yaml.safe_load(FEES.read_text(encoding="utf-8"))
    b = yaml.safe_load((tmp_path / "fees.yaml").read_text(encoding="utf-8"))
    assert a == b


def test_the_csv_has_the_collector_columns(tmp_path: Path) -> None:
    t = tool()
    t.to_csv(FEES, tmp_path / "fees.csv")
    with open(tmp_path / "fees.csv", newline="", encoding="utf-8") as fh:
        head = next(csv.reader(fh))
    assert tuple(head) == t.COLUMNS and head[-1] == "researched_on"


def test_a_row_the_layer_refuses_is_not_written(tmp_path: Path) -> None:
    t = tool()
    t.to_csv(FEES, tmp_path / "fees.csv")
    rows = _rows(tmp_path / "fees.csv")
    status = rows[0].index("status")
    sf = rows[0].index("amount_sf")
    found = next(i for i, r in enumerate(rows) if i and r[status] == "found" and r[sf])
    rows[found][sf] = "0"  # a found 0: must be none_levied with its quote
    with open(tmp_path / "bad.csv", "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, quoting=csv.QUOTE_ALL).writerows(rows)
    with pytest.raises(ValueError, match="0 amount"):
        t.to_yaml(tmp_path / "bad.csv", tmp_path / "bad.yaml")
    assert not (tmp_path / "bad.yaml").exists()


def test_a_bad_date_names_its_line(tmp_path: Path) -> None:
    t = tool()
    t.to_csv(FEES, tmp_path / "fees.csv")
    rows = _rows(tmp_path / "fees.csv")
    rows[3][rows[0].index("effective_date")] = "March 2026"
    with open(tmp_path / "bad.csv", "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, quoting=csv.QUOTE_ALL).writerows(rows)
    with pytest.raises(ValueError, match="line 4"):
        t.to_yaml(tmp_path / "bad.csv", tmp_path / "bad.yaml")
