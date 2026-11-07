# These tests check a whole compile: the step log, statute context and atomic writes.
# Session 07 made them; each test checks one behavior of b2p.compiler.compile_bill.
import json
import os
import shutil
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from b2p.compiler import assemble
from b2p.compiler.assemble import (
    CompileLog,
    compile_bill,
    statute_year,
    write_atomic,
)
from b2p.compiler.ingest import ingest_text
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest, ProviderError
from b2p.rules import load_rules

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CONTRADICTION = FIXTURES / "bills" / "synthetic-contradiction.txt"
HB1389 = FIXTURES / "bills" / "hb1389-2026-er.pdf"
STATUTES = FIXTURES / "statutes"
STEPS = ["split", "resolve_statute", "extract", "attach_quotes", "score", "flag"]
# An invented test bill (not a real Florida bill) that amends one section and creates
# another; the height value 9 is invented for this test.
AMENDING_BILL = """SYNTHETIC TEST BILL (not a real Florida bill)
    1                          A bill to be entitled
    2           An act relating to affordable housing; amending s.
    3           166.04151, F.S.; creating s. 125.01055, F.S.; providing
    4           an effective date.
    5
    6  Be It Enacted by the Legislature of the State of Florida:
    7
    8         Section 1. Subsection (7) of section 166.04151, Florida
    9  Statutes, is amended to read:
   10         166.04151 Affordable housing.--
   11         (7) A municipality must allow an invented test height of 9 stories.
   12         Section 2. Section 125.01055, Florida Statutes, is created to
   13  read:
   14         125.01055 Affordable housing.--
   15         (1) Invented test text for a created section.
   16         Section 3. This act shall take effect July 1, 2026.
"""
Ask = Callable[[ChatRequest], dict[str, object]]


class Blocked(urllib.request.BaseHandler):
    """Refuse every https request and remember its URL, so no test reaches a network."""

    handler_order = 100

    def __init__(self) -> None:
        self.urls: list[str] = []

    def https_open(self, req: urllib.request.Request) -> None:
        self.urls.append(req.full_url)
        raise urllib.error.URLError("network blocked in tests")


def clause_text(request: ChatRequest) -> str:
    return request.user.rpartition("Clause text:\n")[2]


def quoting_ask(field: str = "test_field") -> Ask:
    """Answer one rule per clause quoting the first words of the clause."""

    def ask(request: ChatRequest) -> dict[str, object]:
        rule = {
            "kind": "parameter",
            "field": field,
            "value": True,
            "unit": "none",
            "evidence_quote": " ".join(clause_text(request).split()[:6]),
            "confidence": 0.7,
        }
        return {"rules": [rule]}

    return ask


def empty_ask(request: ChatRequest) -> dict[str, object]:
    return {"rules": []}


def failing_ask(request: ChatRequest) -> dict[str, object]:
    raise ProviderError("provider at 127.0.0.1 is unreachable")


def run(
    tmp_path: Path,
    ask: Ask,
    inputs: list[Any] | None = None,
    **options: object,
) -> CompileLog:
    options.setdefault("statute_cache", tmp_path / "cache")
    options.setdefault("handlers", [Blocked()])
    return compile_bill(
        inputs or [CONTRADICTION],
        ask,
        provider="fake",
        model="test-model",
        target=RECORDED_TARGET,
        rules_id="test-draft",
        title="Test draft",
        out=tmp_path / "draft.yaml",
        log=tmp_path / "log.json",
        **options,  # type: ignore[arg-type]
    )


def amending_bill(tmp_path: Path) -> Path:
    path = tmp_path / "amending.txt"
    path.write_text(AMENDING_BILL, encoding="utf-8")
    return path


def cache_statute(tmp_path: Path) -> Path:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    year = statute_year(ingest_text(AMENDING_BILL))
    shutil.copy(STATUTES / "166.04151-2026.html", cache / f"166.04151-{year}.html")
    return cache


def temp_files(folder: Path) -> list[Path]:
    return list(folder.glob(".tmp-*.tmp"))


def test_compile_with_the_fake_provider_writes_a_draft_and_a_log(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, quoting_ask())
    assert log.status == "ok"
    assert load_rules(tmp_path / "draft.yaml").rules
    assert json.loads((tmp_path / "log.json").read_text())["status"] == "ok"


def test_the_log_lists_the_six_steps_in_order_with_counts(tmp_path: Path) -> None:
    log = run(tmp_path, quoting_ask())
    assert [s.step for s in log.steps] == STEPS
    assert [s.count for s in log.steps][:3] == [5, 0, 5]


def test_the_log_names_the_provider_model_prompt_version_and_elapsed_seconds(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, quoting_ask())
    assert (log.provider, log.model, log.prompt_version) == (
        "fake",
        "test-model",
        "extract-v2",
    )
    assert log.elapsed_s >= 0


def test_the_log_records_one_input_sha256_per_input(tmp_path: Path) -> None:
    inputs: list[str | Path] = [
        STATUTES / "166.04151-2026.html",
        STATUTES / "125.01055-2026.html",
    ]
    log = run(tmp_path, quoting_ask(), inputs, subsection="7")
    assert len(log.input_sha256) == 2


def test_a_provider_error_leaves_no_draft_and_no_temp_file_and_the_log_says_failed(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, failing_ask)
    assert log.status == "failed"
    assert log.error is not None and "unreachable" in log.error
    assert not (tmp_path / "draft.yaml").exists()
    assert temp_files(tmp_path) == []


def test_an_ingest_error_leaves_no_draft(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n", encoding="utf-8")
    log = run(tmp_path, quoting_ask(), [empty])
    assert log.error is not None and log.error.startswith("empty:")
    assert not (tmp_path / "draft.yaml").exists()


def test_an_input_given_as_a_reader_compiles_to_the_same_draft_as_its_path(
    tmp_path: Path,
) -> None:
    from b2p.compiler.ingest import ingest

    by_path, by_reader = tmp_path / "path", tmp_path / "reader"
    by_path.mkdir()
    by_reader.mkdir()
    first = run(by_path, quoting_ask(), [CONTRADICTION])
    second = run(by_reader, quoting_ask(), [lambda: ingest(CONTRADICTION)])
    assert (first.status, second.status) == ("ok", "ok")
    assert first.input_sha256 == second.input_sha256
    draft = (by_path / "draft.yaml").read_bytes()
    assert (by_reader / "draft.yaml").read_bytes() == draft


def test_an_ingest_error_raised_by_a_reader_is_logged_like_one_from_a_path(
    tmp_path: Path,
) -> None:
    from b2p.compiler.ingest import IngestError

    def reader() -> Any:
        raise IngestError("unreadable", "reading the bill took over 1 s")

    log = run(tmp_path, quoting_ask(), [reader])
    assert log.error == "unreadable: reading the bill took over 1 s"
    assert not (tmp_path / "draft.yaml").exists()


def test_an_existing_draft_file_is_untouched_when_the_job_fails(tmp_path: Path) -> None:
    (tmp_path / "draft.yaml").write_text("old draft\n", encoding="utf-8")
    run(tmp_path, failing_ask)
    assert (tmp_path / "draft.yaml").read_text(encoding="utf-8") == "old draft\n"


def test_a_job_where_no_rule_survives_fails_with_code_no_rules(tmp_path: Path) -> None:
    log = run(tmp_path, empty_ask)
    assert log.error == "no_rules: no rule survived verification"
    assert not (tmp_path / "draft.yaml").exists()


def test_a_temp_file_is_named_tmp_dash_and_is_gone_after_write(tmp_path: Path) -> None:
    seen: list[str] = []
    real_replace = os.replace

    def spy(src: str, dst: Path) -> None:
        seen.append(Path(src).name)
        real_replace(src, dst)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(assemble.os, "replace", spy)
        write_atomic(tmp_path / "out.yaml", "a: 1\n")
    assert seen[0].startswith(".tmp-out.yaml.") and seen[0].endswith(".tmp")
    assert temp_files(tmp_path) == []


def test_a_temp_file_is_gone_after_a_failed_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(src: str, dst: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(assemble.os, "replace", broken)
    with pytest.raises(OSError):
        write_atomic(tmp_path / "out.yaml", "a: 1\n")
    assert temp_files(tmp_path) == []
    assert not (tmp_path / "out.yaml").exists()


def test_a_draft_that_fails_re_validation_after_serialization_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(assemble, "serialize_draft", lambda rf: "id: Not A Slug\n")
    log = run(tmp_path, quoting_ask())
    assert log.status == "failed"
    assert not (tmp_path / "draft.yaml").exists()


def test_two_inputs_compile_into_one_draft_with_clauses_from_both(
    tmp_path: Path,
) -> None:
    inputs: list[str | Path] = [
        STATUTES / "166.04151-2026.html",
        STATUTES / "125.01055-2026.html",
    ]
    run(tmp_path, quoting_ask(), inputs, subsection="7")
    clauses = {r.citation.clause for r in load_rules(tmp_path / "draft.yaml").rules}
    assert {c.split("(")[0] for c in clauses} == {"166.04151", "125.01055"}


def test_only_sections_named_in_is_amended_to_read_are_fetched(
    tmp_path: Path,
) -> None:
    blocked = Blocked()
    run(tmp_path, quoting_ask(), [amending_bill(tmp_path)], handlers=[blocked])
    assert len(blocked.urls) == 1 and blocked.urls[0].endswith("/166.04151")


def test_a_bill_that_creates_a_new_section_compiles_offline_with_a_warning(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, quoting_ask())
    resolve = log.steps[1]
    assert log.status == "ok" and resolve.count == 0
    assert any("163.9906" in w for w in resolve.warnings)


def test_a_fetch_miss_for_an_amended_section_is_a_counted_warning(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, quoting_ask(), [amending_bill(tmp_path)])
    resolve = log.steps[1]
    assert log.status == "ok" and resolve.count == 0
    assert any("fetch_failed" in w and "166.04151" in w for w in resolve.warnings)


def test_fetched_statute_text_is_context_only_and_a_quote_only_in_it_is_rejected(
    tmp_path: Path,
) -> None:
    statute_only = "a municipality may adopt and maintain in effect any law"
    asked: list[str] = []

    def ask(request: ChatRequest) -> dict[str, object]:
        asked.append(request.user)
        rule = {
            "kind": "principle",
            "field": "local_inclusionary_allowed",
            "value": True,
            "unit": "none",
            "evidence_quote": statute_only,
            "confidence": 0.9,
        }
        return {"rules": [rule]}

    cache_statute(tmp_path)
    log = run(tmp_path, ask, [amending_bill(tmp_path)])
    assert log.steps[1].count == 1
    assert any(statute_only in user for user in asked)
    assert {r["codes"] for r in log.rejected} == {"quote_not_found"}


def test_the_struck_text_warning_of_a_pdf_input_is_written_to_the_log_warnings(
    tmp_path: Path,
) -> None:
    run(tmp_path, quoting_ask(), [HB1389])
    data = json.loads((tmp_path / "log.json").read_text(encoding="utf-8"))
    assert "struck_text_undetectable" in data["warnings"]


def test_resolve_statute_uses_the_cache_only_and_never_the_network_in_tests(
    tmp_path: Path,
) -> None:
    blocked = Blocked()
    cache_statute(tmp_path)
    log = run(tmp_path, quoting_ask(), [amending_bill(tmp_path)], handlers=[blocked])
    assert blocked.urls == [] and log.steps[1].count == 1


def test_an_unexpected_exception_is_logged_as_internal_with_its_type_only(
    tmp_path: Path,
) -> None:
    def broken(request: ChatRequest) -> dict[str, object]:
        raise RuntimeError("secret detail")

    log = run(tmp_path, broken)
    assert log.error == "internal: RuntimeError"


def test_the_verify_time_is_counted_once_not_on_every_verify_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticks = iter(range(1000))
    monkeypatch.setattr(assemble.time, "monotonic", lambda: float(next(ticks)))
    log = run(tmp_path, quoting_ask())
    seconds = {s.step: s.seconds for s in log.steps}
    assert seconds["attach_quotes"] > 0
    assert seconds["score"] == seconds["flag"] == 0
