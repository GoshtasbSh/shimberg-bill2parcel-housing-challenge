# These tests check how a whole compile fails: no reviewed rule, clashing inputs,
# an unwritable log, and the warnings a draft must carry. Session 07 made them after
# the WP4 checks; each test checks one behavior of b2p.compiler.compile_bill.
import shutil
import stat
from collections.abc import Callable
from pathlib import Path

from b2p.compiler.assemble import CompileLog, compile_bill, dump_requests
from b2p.compiler.provider import RECORDED_TARGET, ChatRequest
from b2p.rules import load_rules

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CONTRADICTION = FIXTURES / "bills" / "synthetic-contradiction.txt"
Ask = Callable[[ChatRequest], dict[str, object]]


def answer(quote: str, **changes: object) -> Ask:
    """Answer one rule per clause with the given quote."""

    def ask(request: ChatRequest) -> dict[str, object]:
        rule: dict[str, object] = {
            "kind": "parameter",
            "field": "test_field",
            "value": True,
            "unit": "none",
            "evidence_quote": quote or request.user.rpartition("Clause text:\n")[2],
            "confidence": 0.7,
        }
        rule.update(changes)
        return {"rules": [rule]}

    return ask


def run(
    tmp_path: Path, ask: Ask, inputs: list[str | Path] | None = None, **opts: object
) -> CompileLog:
    opts.setdefault("log", tmp_path / "log.json")
    return compile_bill(
        inputs or [CONTRADICTION],
        ask,
        provider="fake",
        model="test-model",
        target=RECORDED_TARGET,
        rules_id="test-draft",
        title="Test draft",
        out=tmp_path / "draft.yaml",
        statute_cache=tmp_path / "cache",
        **opts,  # type: ignore[arg-type]
    )


def test_a_job_where_every_proposal_is_rejected_fails_with_no_rules(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, answer("words that appear in no clause of this bill"))
    assert log.status == "failed" and (log.error or "").startswith("no_rules:")
    assert not (tmp_path / "draft.yaml").exists()


def test_every_rejected_proposal_is_still_listed_when_no_rule_is_accepted(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, answer("words that appear in no clause of this bill"))
    assert log.rejected and {r["codes"] for r in log.rejected} == {"quote_not_found"}


def test_two_inputs_that_share_a_clause_id_fail_with_duplicate_clause(
    tmp_path: Path,
) -> None:
    copy = tmp_path / "copy.txt"
    text = CONTRADICTION.read_text(encoding="utf-8")
    copy.write_text(text.replace("600", "500"), encoding="utf-8")
    log = run(tmp_path, answer(""), [CONTRADICTION, copy])
    assert log.status == "failed"
    assert (log.error or "").startswith("duplicate_clause:")
    assert not (tmp_path / "draft.yaml").exists()


def test_a_log_path_that_is_a_folder_fails_the_job_and_leaves_no_draft(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "log-folder"
    folder.mkdir()
    log = run(tmp_path, answer(""), log=folder)
    assert log.status == "failed" and (log.error or "").startswith("unwritable:")
    assert not (tmp_path / "draft.yaml").exists()


def test_an_out_path_that_is_a_folder_fails_the_job_with_unwritable(
    tmp_path: Path,
) -> None:
    (tmp_path / "draft.yaml").mkdir()
    log = run(tmp_path, answer(""))
    assert log.status == "failed" and (log.error or "").startswith("unwritable:")


def test_a_failed_draft_write_is_recorded_as_failed_in_the_log_file(
    tmp_path: Path,
) -> None:
    (tmp_path / "draft.yaml").mkdir()
    run(tmp_path, answer(""))
    assert '"status": "failed"' in (tmp_path / "log.json").read_text(encoding="utf-8")


def test_two_accepted_thresholds_that_disagree_on_one_field_are_a_log_warning(
    tmp_path: Path,
) -> None:
    def ask(request: ChatRequest) -> dict[str, object]:
        text = request.user.rpartition("Clause text:\n")[2]
        value = 600 if "600" in text else 750
        rule = {
            "kind": "parameter",
            "field": "test_threshold",
            "value": value,
            "unit": "sqft",
            "evidence_quote": " ".join(text.split()[:6]),
            "threshold": True,
            "confidence": 0.7,
        }
        return {"rules": [rule]}

    log = run(tmp_path, ask)
    assert any(w.startswith("threshold_conflict test_threshold") for w in log.warnings)


def test_a_draft_whose_source_status_was_not_found_says_so_in_its_changelog(
    tmp_path: Path,
) -> None:
    run(tmp_path, answer(""))
    note = load_rules(tmp_path / "draft.yaml").changelog[0].note
    assert "status not found in the input; filed assumed" in note


def test_the_draft_scope_is_statewide_because_a_bill_names_no_local_codes(
    tmp_path: Path,
) -> None:
    run(tmp_path, answer(""))
    scope = load_rules(tmp_path / "draft.yaml").scope
    assert (scope.applies_to, scope.jurisdictions) == ("state", ["12"])


def test_a_dumped_request_folder_is_readable_by_group_and_others(
    tmp_path: Path,
) -> None:
    out = tmp_path / "requests"
    dump_requests(
        [CONTRADICTION],
        out,
        statute_cache=tmp_path / "cache",
        target=RECORDED_TARGET,
    )
    assert stat.S_IMODE(out.stat().st_mode) == 0o755
    shutil.rmtree(out)


def test_a_failed_job_lists_every_rejected_proposal_with_in_draft_no(
    tmp_path: Path,
) -> None:
    log = run(tmp_path, answer("words that appear in no clause of this bill"))
    assert log.status == "failed"
    assert log.rejected and {r["in_draft"] for r in log.rejected} == {"no"}
