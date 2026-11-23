"""Tests of the clause ledgers of the dated Live Local rules files (SB 102 2023, SB 328
2024, SB 1730 2025): `b2p clause-ledger <rules> --statutes <texts>` builds them from
the split of the committed statute texts alone (provider none, no compile, zero model
calls). Session V27 made them before the code (lead GO 2026-11-22); baseline
2020-2022 has no Live Local (7) clauses and keeps no ledger."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import socket
from pathlib import Path
from typing import Any

import pytest
from b2p import cli, runs
from b2p.cli import main
from b2p.compiler.ledger import COLUMNS, ledger_paths
from b2p.compiler.split import split_statute
from b2p.download import REPO
from b2p.rules import RulesFile, read_yaml
from synth_store import build_sample, write_illustrative_assumptions

STATUTES = "engine/tests/fixtures/v19/statutes"
BILLS = {
    "livelocal-sb102-2023": "2023",
    "livelocal-sb328-2024": "2024",
    "livelocal-sb1730-2025": "2025",
}
SECTIONS = ("166.04151", "125.01055")


def _texts(year: str) -> list[str]:
    return [f"{STATUTES}/{s}-{year}.txt" for s in SECTIONS]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rules(stem: str) -> RulesFile:
    return RulesFile.model_validate(read_yaml(REPO / "rules" / f"{stem}.yaml"))


def _split(year: str) -> list[Any]:
    out = []
    for s in SECTIONS:
        text = (REPO / STATUTES / f"{s}-{year}.txt").read_text(encoding="utf-8")
        out += split_statute(text, s, subsection="7")
    return out


def _no_network(mp: pytest.MonkeyPatch) -> None:
    def boom(*_: object, **__: object) -> Any:
        raise AssertionError("a live provider or network call was made")

    mp.setattr(cli, "navigator_provider", boom)
    mp.setattr(cli, "load_config", boom)
    mp.setattr(socket.socket, "connect", boom)
    mp.setattr(socket, "create_connection", boom)


def _build(mp: pytest.MonkeyPatch, rules: str, texts: list[str], prefix: Path) -> int:
    """Run the split-only clause-ledger from the repo root, as for the committed."""
    mp.chdir(REPO)
    _no_network(mp)
    return main(
        ["clause-ledger", rules, "--statutes", *texts, "--subsection", "7",
         "--out-prefix", str(prefix), "--force"]
    )  # fmt: skip


def _csv_rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize("stem", sorted(BILLS))
def test_the_split_of_each_text_holds_every_clause_its_rules_file_cites(
    stem: str,
) -> None:
    split = {c.id for c in _split(BILLS[stem])}
    cited = {r.citation.clause for r in _rules(stem).rules}
    assert cited, stem
    assert cited <= split, sorted(cited - split)


@pytest.mark.parametrize("stem", sorted(BILLS))
def test_the_committed_ledger_is_byte_identical_to_a_rebuild(
    tmp_path: Path, stem: str
) -> None:
    csv_path, md_path = ledger_paths(REPO / "rules" / f"{stem}.yaml")
    for run in ("a", "b"):
        with pytest.MonkeyPatch.context() as mp:
            code = _build(mp, f"rules/{stem}.yaml", _texts(BILLS[stem]), tmp_path / run)
        assert code == 0
    for suffix, committed in ((".csv", csv_path), (".md", md_path)):
        a = (tmp_path / f"a{suffix}").read_bytes()
        assert a == (tmp_path / f"b{suffix}").read_bytes()  # a rerun is identical
        assert a == committed.read_bytes(), f"{committed.name} is stale"


@pytest.mark.parametrize("stem", sorted(BILLS))
def test_the_rows_are_the_split_joined_to_the_rules_file(stem: str) -> None:
    year = BILLS[stem]
    csv_path, md_path = ledger_paths(REPO / "rules" / f"{stem}.yaml")
    rows = _csv_rows(csv_path.read_text(encoding="utf-8"))
    split = _split(year)
    # one row per clause of the split, in split order, with its text lines
    assert [r["clause_id"] for r in rows] == [c.id for c in split]
    for r, c in zip(rows, split, strict=True):
        assert r["citation"] == f"s. {c.id}, text lines {c.line_start}-{c.line_end}"
    rf = _rules(stem)
    by_clause: dict[str, list[str]] = {}
    for rule in rf.rules:
        by_clause.setdefault(rule.citation.clause, []).append(rule.id)
    for r in rows:
        ids = by_clause.get(r["clause_id"], [])
        assert r["rule_ids"] == " ".join(ids)
        assert r["rules_proposed"] == str(len(ids))
        assert r["pending"] == r["rejected_by_verifier"] == "0"
        if not ids:
            assert r["status"] == "no rule proposed: human check"
    assert list(rows[0]) == list(COLUMNS)
    # the header names the texts by sha and says no model was asked
    md = md_path.read_text(encoding="utf-8")
    shas = [_sha(REPO / t) for t in _texts(year)]
    source = next(line for line in md.splitlines() if line.startswith("- Source: "))
    assert "split of the committed statute texts" in source
    assert "zero model calls" in source
    for t, sha in zip(_texts(year), shas, strict=True):
        assert f"{t} sha256 {sha}" in source
    assert f"- Input sha256: {', '.join(shas)}." in md
    assert "--statutes" in md and "--log" not in md


def test_a_rule_citing_a_clause_the_text_lacks_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = read_yaml(REPO / "rules" / "livelocal-sb1730-2025.yaml")
    data["rules"][0]["citation"]["clause"] = "166.04151(7)(zz)"  # type: ignore[index]
    rules = tmp_path / "planted.yaml"
    rules.write_text(json.dumps(data), encoding="utf-8")  # JSON is YAML
    with pytest.MonkeyPatch.context() as mp:
        code = _build(mp, str(rules), _texts("2025"), tmp_path / "out")
    assert code != 0
    assert "166.04151(7)(zz)" in capsys.readouterr().err
    assert not (tmp_path / "out.csv").exists()
    assert not (tmp_path / "out.md").exists()


def test_a_run_of_sb1730_records_the_ledger_sha_and_publishes_its_rows(
    tmp_path: Path,
) -> None:
    from test_publish_rules import _publish

    data = build_sample(tmp_path / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    job = runs.run_simulation(
        [11], ["livelocal-sb1730-2025"], tmp_path / "runs", draws=16, seed=7,
        metric="permits_authorized", data=data, assumptions=a,
    )  # fmt: skip
    ledger = ledger_paths(REPO / "rules" / "livelocal-sb1730-2025.yaml")[0]
    m = json.loads((job / "manifest.json").read_bytes())
    rules_in = {i["key"]: i["path"] for i in m["inputs"] if i["role"] == "rules"}
    assert m["ledgers"] == {rules_in["livelocal-sb1730-2025"]: _sha(ledger)}
    body = json.loads((_publish(tmp_path, job) / "ledger.json").read_bytes())
    want = _csv_rows(ledger.read_text(encoding="utf-8"))
    assert body["entries"] == [
        {**r, "rules_file": "livelocal-sb1730-2025"} for r in want
    ]
