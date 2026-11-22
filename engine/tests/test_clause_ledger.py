# These tests check the clause ledger (AMENDMENT-A2 A2-1): one row per statute clause
# the compiler saw, with counts from rule statuses and a status that never reads as
# "all covered". Session V01 made them; every compile here replays recordings offline.
import csv
import hashlib
import io
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from b2p import cli
from b2p.cli import main
from b2p.compiler import ledger as ledger_mod
from b2p.compiler.assemble import CompileLog
from b2p.compiler.ledger import (
    build_ledger,
    ledger_csv,
    ledger_md,
    ledger_paths,
    log_clauses,
)
from b2p.compiler.verify import GoldRule, GoldSet, evaluate, format_eval_table
from b2p.rules import RulesFile, load_rules, read_yaml

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
STATUTES = FIXTURES / "statutes"
LIVELOCAL = ROOT / "rules" / "livelocal.yaml"
REVIEW = ROOT / "rules" / "livelocal-review.md"
CONSUMED = "transit_distance_m"  # a field registry key the engine reads
UNCONSUMED = "allowable_uses"  # not in the field registry


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _no_network(mp: pytest.MonkeyPatch) -> None:
    """Fail the test if any live provider or socket path is touched."""

    def boom(*_: object, **__: object) -> Any:
        raise AssertionError("a live provider or network call was made")

    mp.setattr(cli, "navigator_provider", boom)
    mp.setattr(cli, "load_config", boom)
    mp.setattr(socket.socket, "connect", boom)
    mp.setattr(socket, "create_connection", boom)


def _replay(folder: Path, *extra: str) -> int:
    return main(
        [
            "compile",
            str(STATUTES / "166.04151-2026.html"),
            str(STATUTES / "125.01055-2026.html"),
            "--subsection",
            "7",
            "--provider",
            "fake",
            "--recordings",
            str(FIXTURES / "recordings" / "livelocal"),
            "--out",
            str(folder / "ll.yaml"),
            "--log",
            str(folder / "ll.log.json"),
            *extra,
        ]
    )


@pytest.fixture(scope="module")
def replay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    folder = tmp_path_factory.mktemp("ledger")
    with pytest.MonkeyPatch.context() as mp:
        _no_network(mp)
        assert _replay(folder) == 0
    yield folder


def _log(folder: Path) -> CompileLog:
    return CompileLog.model_validate_json((folder / "ll.log.json").read_bytes())


def _draft(folder: Path) -> RulesFile:
    return RulesFile.model_validate(read_yaml(folder / "ll.yaml"))


def _rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def _with(rf: RulesFile, changes: dict[str, dict[str, Any]]) -> RulesFile:
    rules = [
        r.model_copy(update=changes[r.id]) if r.id in changes else r for r in rf.rules
    ]
    return rf.model_copy(update={"rules": rules})


def _row(rows: list[dict[str, str]], clause: str) -> dict[str, str]:
    return next(r for r in rows if r["clause_id"] == clause)


def test_compile_writes_the_ledger_next_to_the_draft_named_after_its_stem(
    replay: Path,
) -> None:
    csv_path, md_path = ledger_paths(replay / "ll.yaml")
    assert csv_path == replay / "ll-clause-ledger.csv"
    assert md_path == replay / "ll-clause-ledger.md"
    assert csv_path.is_file() and md_path.is_file()


def test_every_clause_in_the_log_appears_exactly_once(replay: Path) -> None:
    log = _log(replay)
    rows = _rows((replay / "ll-clause-ledger.csv").read_text(encoding="utf-8"))
    assert len(log_clauses(log)) == 76
    assert [r["clause_id"] for r in rows] == [c.id for c in log_clauses(log)]
    assert len({r["clause_id"] for r in rows}) == 76


def test_totals_reconcile_128_rules_113_approved_15_rejected_by_the_reviewer(
    replay: Path, tmp_path: Path
) -> None:
    prefix = tmp_path / "livelocal-clause-ledger"
    code = main(
        [
            "clause-ledger",
            str(LIVELOCAL),
            "--log",
            str(replay / "ll.log.json"),
            "--out-prefix",
            str(prefix),
        ]
    )
    assert code == 0
    rows = _rows(prefix.with_suffix(".csv").read_text(encoding="utf-8"))
    sums = {
        k: sum(int(r[k]) for r in rows)
        for k in (
            "rules_proposed",
            "pending",
            "rejected_by_verifier",
            "approved",
            "edited",
            "rejected_by_reviewer",
        )
    }
    # V19 WP3 + L0b: 95 compiled + 33 added in review (L0a X5, Q9; L0b dates and
    # radii); the 4 verifier rejections were revived (D-1.27, L0a); 15 rejected by
    # the reviewer (L0a 12, D-1.27 duplicates r047, r081, r049); the rest approved.
    assert sums == {
        "rules_proposed": 128,
        "pending": 0,
        "rejected_by_verifier": 0,
        "approved": 113,
        "edited": 0,
        "rejected_by_reviewer": 15,
    }
    md = prefix.with_suffix(".md").read_text(encoding="utf-8")
    assert "28 of 76 clauses modelled" in md
    assert (
        "128 rules (48 parameter, 10 principle, 14 exemption, 48 scope, 8 date)" in md
    )
    assert "113 approved" in md and "15 rejected by the reviewer" in md
    assert (
        "replayed compile log (recordings, zero live calls) joined to "
        f"{LIVELOCAL} statuses by rule id, plus 33 rules added in review" in md
    )
    for sha in _log(replay).input_sha256:
        assert sha in md
    modelled = [r for r in rows if r["status"].startswith("modelled")]
    assert len(modelled) == 28


def test_a_clause_with_no_rule_reads_no_rule_proposed_human_check(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    empty = next(c for c in log_clauses(log) if not c.rules and not c.dropped)
    rows = _rows(ledger_csv(build_ledger(log, rf, rules_name="ll.yaml")))
    row = _row(rows, empty.id)
    assert row["status"] == "no rule proposed: human check"
    assert row["rules_proposed"] == "0"


def test_a_planted_clause_with_no_rule_reads_no_rule_proposed_human_check(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    planted = ledger_mod.LoggedClause(id="999.99(1)(a)", line_start=1, line_end=1)
    log = log.model_copy(update={"clauses": [*log.clauses, planted.model_dump()]})
    row = _row(_rows(ledger_csv(build_ledger(log, rf, rules_name="x"))), planted.id)
    assert row["status"] == "no rule proposed: human check"


def test_a_clause_whose_only_rules_the_verifier_rejected_reads_rejected_by_the_verifier(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    only = next(
        c for c in log_clauses(log) if c.rules and set(c.rules) == set(c.rejected)
    )
    codes = sorted({x.strip() for v in only.rejected.values() for x in v.split(",")})
    row = _row(_rows(ledger_csv(build_ledger(log, rf, rules_name="x"))), only.id)
    assert row["status"] == "not modelled: rejected by the verifier: " + ", ".join(
        codes
    )


def test_an_approved_rule_on_a_consumed_field_reads_modelled_by_its_id(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    rule = next(r for r in rf.rules if r.status == "pending")
    rf = _with(rf, {rule.id: {"status": "approved", "field": CONSUMED}})
    row = _row(
        _rows(ledger_csv(build_ledger(log, rf, rules_name="x"))),
        rule.citation.clause,
    )
    assert row["status"] == f"modelled by {rule.id}"
    assert row["approved"] == "1"
    md = ledger_md(build_ledger(log, rf, rules_name="x"))
    assert "1 of 76 clauses modelled" in md


def test_an_approved_rule_on_an_unconsumed_field_reads_field_not_consumed(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    clause = next(c for c in log_clauses(log) if len(c.rules) == 1 and not c.rejected)
    rid = clause.rules[0]
    rf = _with(rf, {rid: {"status": "edited", "field": UNCONSUMED}})
    row = _row(_rows(ledger_csv(build_ledger(log, rf, rules_name="x"))), clause.id)
    assert row["status"] == (
        f"not modelled: field not consumed by the engine: {UNCONSUMED} ({rid})"
    )
    assert row["edited"] == "1"


def test_a_reviewer_rejection_is_counted_apart_from_the_verifier(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    clause = next(c for c in log_clauses(log) if len(c.rules) == 1 and not c.rejected)
    rid = clause.rules[0]
    rf = _with(rf, {rid: {"status": "rejected"}})
    row = _row(_rows(ledger_csv(build_ledger(log, rf, rules_name="x"))), clause.id)
    assert (row["rejected_by_reviewer"], row["rejected_by_verifier"]) == ("1", "0")
    assert row["status"] == f"not modelled: rejected by the reviewer: {rid}"


def test_the_replay_makes_zero_provider_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_network(monkeypatch)
    assert _replay(tmp_path) == 0
    prefix = tmp_path / "again"
    log = str(tmp_path / "ll.log.json")
    args = ["clause-ledger", str(LIVELOCAL), "--log", log, "--out-prefix", str(prefix)]
    assert main(args) == 0


def test_livelocal_yaml_is_byte_unchanged(replay: Path, tmp_path: Path) -> None:
    before = _sha(LIVELOCAL)
    prefix = tmp_path / "ledger"
    log = str(replay / "ll.log.json")
    args = ["clause-ledger", str(LIVELOCAL), "--log", log, "--out-prefix", str(prefix)]
    assert main(args) == 0
    assert _sha(LIVELOCAL) == before


def test_an_id_mismatch_falls_back_to_the_review_sheet_and_says_so(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    first = rf.rules[0]
    rf = _with(rf, {first.id: {"id": "r999"}})
    led = build_ledger(log, rf, rules_name="rules/livelocal.yaml", review=REVIEW)
    md = ledger_md(led)
    assert led.fallback
    assert "fallback" in md and "livelocal-review.md" in md
    source = next(line for line in md.splitlines() if line.startswith("- Source:"))
    assert "replayed compile log" not in source
    rows = _rows(ledger_csv(led))
    assert sum(int(r["rules_proposed"]) for r in rows) == 95
    assert "of 76 clauses modelled" in md


def test_the_committed_livelocal_ledger_matches_a_fresh_replay(
    replay: Path, tmp_path: Path
) -> None:
    prefix = tmp_path / "livelocal-clause-ledger"
    log = str(replay / "ll.log.json")
    rel = LIVELOCAL.relative_to(ROOT)
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ROOT)
        argv = ["clause-ledger", str(rel), "--log", log, "--out-prefix", str(prefix)]
        assert main(argv) == 0
    for suffix in (".csv", ".md"):
        fresh = prefix.with_suffix(suffix).read_bytes()
        committed = (ROOT / "rules" / f"livelocal-clause-ledger{suffix}").read_bytes()
        assert fresh == committed


def test_the_ledger_is_ascii_with_no_em_dash(replay: Path) -> None:
    for name in ("ll-clause-ledger.csv", "ll-clause-ledger.md"):
        text = (replay / name).read_text(encoding="utf-8")
        assert text.isascii()
        assert "—" not in text


def test_the_ledger_never_reads_as_all_clauses_covered(replay: Path) -> None:
    log, rf = _log(replay), _draft(replay)
    rf = _with(rf, {r.id: {"status": "approved", "field": CONSUMED} for r in rf.rules})
    md = ledger_md(build_ledger(log, rf, rules_name="x"))
    assert "all clauses" not in md.lower()
    assert "human check" in md


def test_compile_refuses_an_existing_ledger_without_force(
    replay: Path, tmp_path: Path
) -> None:
    (tmp_path / "ll-clause-ledger.md").write_text("old", encoding="utf-8")
    assert _replay(tmp_path) == 1
    assert (tmp_path / "ll-clause-ledger.md").read_text(encoding="utf-8") == "old"
    assert _replay(tmp_path, "--force") == 0


def test_compile_eval_reports_gold_rules_in_clauses_with_no_proposal(
    replay: Path,
) -> None:
    log, rf = _log(replay), _draft(replay)
    empty = next(c for c in log_clauses(log) if not c.rules and not c.dropped)
    proposed = rf.rules[0]
    texts = {empty.id: "planted clause text", proposed.citation.clause: "x"}
    gold = GoldSet(
        id="t",
        source_fixture="t.txt",
        labeler="test",
        notes="",
        rules=[
            GoldRule(
                clause=empty.id,
                kind="parameter",
                field="planted_field",
                value=1,
                unit="none",
                evidence_quote="planted clause",
            ),
            GoldRule(
                clause=proposed.citation.clause,
                kind="parameter",
                field="other_field",
                value=1,
                unit="none",
                evidence_quote="x",
            ),
        ],
    )
    result = evaluate(gold, rf, texts, rejected=log.rejected)
    assert result.gold_without_proposal == [f"planted_field at {empty.id}"]
    table = format_eval_table(result)
    assert "gold rules in clauses with no proposal: 1" in table
    assert f"planted_field at {empty.id}" in table


def test_d127_rules_no_longer_read_not_consumed_by_the_engine(replay: Path) -> None:
    # A2 gate: the clauses of r008, r009 and r011 give no not_consumed reason
    led = build_ledger(_log(replay), load_rules(LIVELOCAL), rules_name="x")
    for row in led.rows:
        ids = row["rule_ids"].split()
        if {"r008", "r009", "r011"} & set(ids):
            assert "not consumed" not in row["status"], row
    assert len(led.rows) == 76


def test_a_review_added_rule_on_an_unlogged_clause_falls_back(replay: Path) -> None:
    rf = load_rules(LIVELOCAL)
    extra = rf.rules[0].model_copy(
        update={
            "id": "r999",
            "citation": rf.rules[0].citation.model_copy(
                update={"clause": "166.04151(9)"}
            ),
        }  # fmt: skip
    )
    rf = rf.model_copy(update={"rules": [*rf.rules, extra]})
    led = build_ledger(_log(replay), rf, rules_name="x", review=REVIEW)
    assert led.fallback is not None and "only in the rules file" in led.fallback


def _row_of(rows: list[dict[str, str]], clause: str) -> str:
    return next(r["status"] for r in rows if r["clause_id"] == clause)


def test_a_wired_rule_whose_data_does_not_exist_says_so(replay: Path) -> None:
    # V19 (lead LOW, L0b check): "modelled" only where the input data exists
    led = build_ledger(_log(replay), load_rules(LIVELOCAL), rules_name="x")
    rows = led.rows
    d1 = _row_of(rows, "166.04151(7)(d)1.")
    assert "modelled by r036" in d1
    assert "modelled by r035, data NOT FOUND: table livelocal-max-height" in d1
    assert "data NOT FOUND: column available_parking_dist_m" in _row_of(
        rows, "166.04151(7)(f)1.c."
    )
    assert "data NOT FOUND: column in_tod_area" in _row_of(rows, "166.04151(7)(f)2.")
    a1 = _row_of(rows, "166.04151(7)(a)1.")
    assert "data NOT FOUND: utility allowance" in a1
    assert "data NOT FOUND" not in _row_of(rows, "166.04151(7)(f)1.a.")
    md = ledger_md(led)
    assert "of them with data NOT FOUND for at least one rule" in md
