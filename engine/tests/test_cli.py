# These tests check the b2p command line, its validate and schemas export commands.
# Session 01 made them; each test checks one behavior of b2p.cli.
import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p.cli import export_schemas, main
from b2p.io import spawn

ROOT = Path(__file__).resolve().parents[2]
ADU = ROOT / "rules" / "adu-benchmark.yaml"
SCHEMA_NAMES = [
    "assumption-set.schema.json",
    "county-result.schema.json",
    "evidence-studies.schema.json",
    "figure.v1.json",
    "layer-manifest.schema.json",
    "rules-file.schema.json",
    "run-manifest.schema.json",
    "sensitivity.v1.json",
    "state-result.schema.json",
]


def adu_data() -> dict[str, Any]:
    data = yaml.safe_load(ADU.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return copy.deepcopy(data)


def write_yaml(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "broken.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def run_validate(path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main(["validate", str(path)])
    out = capsys.readouterr()
    return code, out.out + out.err


def test_validate_prints_ok_and_exits_zero_on_adu_benchmark(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, text = run_validate(ADU, capsys)
    assert code == 0
    assert text.startswith("OK rules adu-benchmark 1.0.1 hash ")


def test_validate_reports_runnable_for_benchmark(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, text = run_validate(ADU, capsys)
    assert "runnable: yes" in text.splitlines()


def test_validate_exits_one_naming_confidence_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = adu_data()
    data["rules"][0]["confidence"] = 1.5
    code, text = run_validate(write_yaml(tmp_path, data), capsys)
    assert code == 1
    assert "rules.0.confidence:" in text


def test_validate_exits_one_naming_applies_to(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = adu_data()
    data["scope"]["applies_to"] = "galaxy"
    code, text = run_validate(write_yaml(tmp_path, data), capsys)
    assert code == 1
    assert "scope.applies_to:" in text


def test_validate_exits_one_naming_jurisdictions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = adu_data()
    del data["scope"]["jurisdictions"]
    code, text = run_validate(write_yaml(tmp_path, data), capsys)
    assert code == 1
    assert "scope.jurisdictions:" in text


def test_validate_exits_one_naming_evidence_quote_for_bill_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = adu_data()
    data["source"] = {
        "kind": "bill",
        "bill_number": "SB 1",
        "session_year": 2026,
        "status": "filed",
        "effective_date": None,
        "sunset_date": None,
        "text_hash": None,
    }
    data["rules"][0]["evidence_quote"] = "   "
    code, text = run_validate(write_yaml(tmp_path, data), capsys)
    assert code == 1
    assert "evidence_quote" in text


def test_validate_exits_one_on_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope.yaml"
    code, text = run_validate(missing, capsys)
    assert code == 1
    assert str(missing) in text


def test_validate_exits_one_on_yaml_alias(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "alias.yaml"
    path.write_text("a: &x 1\nb: *x\n", encoding="utf-8")
    code, text = run_validate(path, capsys)
    assert code == 1
    assert f"INVALID {path}" in text


def test_validate_exits_one_on_deeply_nested_yaml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "deep.yaml"
    path.write_text("a: " + "[" * 5000 + "]" * 5000 + "\n", encoding="utf-8")
    code, text = run_validate(path, capsys)
    assert code == 1
    assert f"INVALID {path}" in text
    assert "Traceback" not in text


def test_validate_accepts_default_assumption_set(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, text = run_validate(ROOT / "assumptions" / "fl-2026q3.yaml", capsys)
    assert code == 0
    assert text.startswith("OK assumptions fl-2026q3 1.13.1 hash ")


def test_validate_accepts_insurance_layer_manifest(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = ROOT / "layers" / "property-insurance" / "manifest.yaml"
    code, text = run_validate(path, capsys)
    assert code == 0
    assert text.startswith("OK layer property-insurance ")


def test_validate_lists_unconsumed_fields(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = adu_data()
    data["rules"][0]["field"] = "garage_color"
    code, text = run_validate(write_yaml(tmp_path, data), capsys)
    assert code == 0
    assert "not consumed by engine: garage_color" in text


def test_schemas_export_writes_eight_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "schemas"
    code = main(["schemas", "export", str(out)])
    capsys.readouterr()
    assert code == 0
    assert sorted(p.name for p in out.iterdir()) == SCHEMA_NAMES


def test_exported_schemas_match_committed_schemas(tmp_path: Path) -> None:
    written = export_schemas(tmp_path)
    for path in written:
        committed = ROOT / "docs" / "schemas" / path.name
        assert path.read_bytes() == committed.read_bytes(), path.name


def test_the_committed_figure_schema_holds_the_gate_fields() -> None:
    # Session V09 (ARCH-17): figure.v1.json is in the byte gate above; its Figure
    # defs carry the gate keys as required, and the result rows carry them too.
    schema = json.loads(
        (ROOT / "docs" / "schemas" / "figure.v1.json").read_text(encoding="utf-8")
    )
    defs = schema["$defs"]
    assert {"Figure", "StateFigure", "CountyFigure", "AnswersFile"} <= set(defs)
    assert "pooled_gate_passed" in defs["StateFigure"]["required"]
    for key in ("backtest_pass", "coverage_tier", "source_status", "stamp_scope"):
        assert key in defs["CountyFigure"]["required"], key
    county = json.loads(
        (ROOT / "docs" / "schemas" / "county-result.schema.json").read_text("utf-8")
    )
    for key in ("backtest_pass", "coverage_tier", "residential_parcels"):
        assert key in county["required"], key
    state = json.loads(
        (ROOT / "docs" / "schemas" / "state-result.schema.json").read_text("utf-8")
    )
    assert "pooled_gate_passed" in state["required"]
    run = json.loads(
        (ROOT / "docs" / "schemas" / "run-manifest.schema.json").read_text("utf-8")
    )
    for key in ("methods", "methods_ref", "near_ties", "fingerprint"):
        assert key in run["properties"], key


@pytest.mark.parametrize(
    "name", ["county-result.schema.json", "state-result.schema.json"]
)
def test_committed_result_schemas_hold_bill_and_today_levels(name: str) -> None:
    schema = json.loads((ROOT / "docs" / "schemas" / name).read_text(encoding="utf-8"))
    level = schema["$defs"]["Level"]
    assert sorted(level["required"]) == ["median", "p10", "p90"]
    for side in ("bill", "today"):
        refs = [opt.get("$ref") for opt in schema["properties"][side]["anyOf"]]
        assert "#/$defs/Level" in refs, side


def test_console_script_b2p_validate_runs() -> None:
    # V21: posix_spawn, never fork (a fork after native libraries can crash on
    # macOS); spawn takes no cwd, so the project and the rule file are absolute
    rule = str(ROOT / "rules" / "adu-benchmark.yaml")
    if shutil.which("uv"):
        cmd = ["uv", "run", "--project", str(ROOT), "b2p", "validate", rule]
    else:
        cmd = [sys.executable, "-m", "b2p.cli", "validate", rule]
    result = spawn(cmd, timeout=300)
    assert result.returncode == 0, result.stderr.decode()
    assert result.stdout.decode().startswith("OK rules adu-benchmark")
