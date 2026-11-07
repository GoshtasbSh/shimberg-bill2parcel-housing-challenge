# These tests check the notices b2p compile gives a person: clear codes for bad
# output names and subsection filters, log warnings on stdout, a failed log for a
# config error, a guard on a model name holding the key, and the statute cache folder.
# Session 07 made them after the WP4 fix checks; each test checks one behavior.
import json
from pathlib import Path

import pytest
from b2p.cli import main
from b2p.compiler import assemble
from b2p.compiler.extract import build_request
from b2p.compiler.ingest import IngestError, ingest
from b2p.compiler.provider import RECORDED_TARGET
from b2p.compiler.split import split

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CONTRADICTION = FIXTURES / "bills" / "synthetic-contradiction.txt"
HB1389 = FIXTURES / "bills" / "hb1389-2026-er.pdf"
STATUTE = FIXTURES / "statutes" / "166.04151-2026.html"
ENV = ("B2P_LLM_BASE_URL", "B2P_LLM_API_KEY", "B2P_LLM_MODEL")
QUOTES = {
    "(2)": (600, "minimum floor area of at least 600 square feet"),
    "(4)": (750, "accessory dwelling unit allowed under this section is 750 square"),
}


def recordings(source: Path, folder: Path) -> Path:
    """Answer clauses (2) and (4) of the contradiction bill; other clauses empty."""
    folder.mkdir()
    for clause in split(ingest(source)):
        request = build_request(clause, RECORDED_TARGET)
        rules = []
        for end, (value, quote) in QUOTES.items():
            if clause.id.endswith(end):
                rule = {"kind": "parameter", "field": "adu_min_size_sqft"}
                rule |= {"value": value, "unit": "sqft", "evidence_quote": quote}
                rules.append(rule | {"confidence": 0.8})
        data = request.model_dump(exclude={"system", "user", "key"})
        data["request_sha256"] = request.key
        data["key_version"] = "2"  # Session V09: recording key v2
        data |= {
            "produced_by": "test recording written by test_cli_compile_notices",
            "recorded_on": "2026-10-04",
            "answer": {"rules": rules},
        }
        (folder / f"{request.key}.json").write_text(json.dumps(data), "utf-8")
    return folder


def fake(tmp_path: Path, source: Path = CONTRADICTION) -> list[str]:
    folder = recordings(source, tmp_path / "recordings")
    argv = ["compile", str(source), "--provider", "fake", "--recordings", str(folder)]
    return argv + ["--out", str(tmp_path / "draft.yaml")]


def test_an_out_name_over_the_file_name_limit_is_reported_as_unwritable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(CONTRADICTION), "--provider", "fake"]
    argv += ["--recordings", str(tmp_path), "--out", str(tmp_path / ("a" * 1000))]
    assert main(argv) == 1
    assert "ERROR unwritable:" in capsys.readouterr().err


def test_a_subsection_in_parentheses_selects_the_same_clauses_as_the_bare_number(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    counts = []
    for name, sub in (("bare", "7"), ("paren", "(7)")):
        argv = ["compile", str(STATUTE), "--provider", "fake", "--subsection", sub]
        main(argv + ["--dump-requests", str(tmp_path / name)])
        counts.append(len(list((tmp_path / name).glob("*.json"))))
    assert counts[0] > 0 and counts[0] == counts[1]


def test_a_subsection_that_matches_no_clause_is_bad_args_without_the_paste_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(STATUTE), "--provider", "fake", "--subsection", "99"]
    main(argv + ["--dump-requests", str(tmp_path / "d")])
    err = capsys.readouterr().err
    assert "ERROR bad_args:" in err and "Paste text" not in err


def test_the_contradiction_compile_prints_its_value_conflict_on_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(fake(tmp_path))
    assert "warning value_conflict adu_min_size_sqft" in capsys.readouterr().out


def test_a_model_name_holding_the_api_key_is_refused_without_printing_it(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    sentinel: str,
    dead_port: int,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("B2P_LLM_BASE_URL", "https://api.ai.it.ufl.edu/v1")
    monkeypatch.setenv("B2P_LLM_API_KEY", sentinel)
    monkeypatch.setenv("B2P_LLM_MODEL", sentinel)
    argv = ["compile", str(CONTRADICTION), "--provider", "navigator"]
    code = main(argv + ["--out", str(tmp_path / "d.yaml")])
    out = capsys.readouterr()
    assert code == 1 and "B2P_LLM_MODEL" in out.err
    assert sentinel not in out.out + out.err


def test_a_provider_config_error_still_writes_a_failed_log(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    log = tmp_path / "log.json"
    argv = ["compile", str(CONTRADICTION), "--provider", "navigator", "--log", str(log)]
    main(argv + ["--out", str(tmp_path / "d.yaml")])
    data = json.loads(log.read_text(encoding="utf-8"))
    assert data["status"] == "failed" and "B2P_LLM_BASE_URL" in data["error"]


def test_a_compile_that_resolves_statutes_names_the_default_cache_folder(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def offline(section: str, year: int, **options: object) -> str:
        raise IngestError("fetch_failed", f"{section} is not cached (test)")

    monkeypatch.setattr(assemble, "fetch_statute", offline)
    monkeypatch.delenv("B2P_DATA_DIR", raising=False)
    main(fake(tmp_path, source=HB1389))
    assert f"statute cache: {Path('data') / 'statutes'}" in capsys.readouterr().out


def test_a_subsection_of_only_parentheses_is_bad_args_subsection_is_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["compile", str(STATUTE), "--provider", "fake", "--subsection", "(("]
    assert main(argv + ["--dump-requests", str(tmp_path / "d")]) == 1
    assert "ERROR bad_args: subsection is empty" in capsys.readouterr().err
