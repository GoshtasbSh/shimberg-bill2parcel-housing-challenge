"""Tests of the rules and clause-ledger units of the judged static site (V27 item c,
D-4.12 "every question card ... drill, Note"): rules.json holds the rules of every
rules file the run simulated (each file checked against the sha the run manifest
recorded), ledger.json the rows of each file's <stem>-clause-ledger.csv beside it,
and a changed, missing or linked file or a ledger row naming an unknown rule is
refused. Session V27 made them before the code; the run is the synthetic sample."""

from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path

import pytest
from b2p import runs
from b2p.compiler.ledger import COLUMNS
from b2p.download import REPO
from b2p.grid_export import ExportRefused
from b2p.publish import RUNS_DIR, publish_site
from b2p.rules import load_rules
from test_publish_run import FIXTURE_K, _config, _workspace, job  # noqa: F401

RULES = "rules/adu-benchmark.yaml"


def _repo(tmp: Path) -> Path:
    """A repo root holding a copy of the run's rules file, so a test can add or damage
    files beside it without touching the real rules/ folder."""
    root = tmp / "repo"
    (root / "rules").mkdir(parents=True)
    shutil.copy(REPO / RULES, root / RULES)
    return root


def _ledger(
    root: Path, rows: list[dict[str, str]], header: tuple[str, ...] = COLUMNS
) -> Path:
    path = root / "rules" / "adu-benchmark-clause-ledger.csv"
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=header, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")
    return path


def _row(clause: str, ids: str) -> dict[str, str]:
    return {
        "clause_id": clause, "citation": f"s. {clause}", "rule_ids": ids,
        "rules_proposed": "1", "pending": "0", "rejected_by_verifier": "0",
        "approved": "1", "edited": "0", "rejected_by_reviewer": "0",
        "status": f"modelled by {ids}",
    }  # fmt: skip


def _publish(tmp: Path, job: Path) -> Path:  # noqa: F811
    out = tmp / "site"
    publish_site(
        _workspace(tmp, job), out, _config(tmp, FIXTURE_K), allow_synthetic=True
    )
    return out / RUNS_DIR / job.name


def test_rules_json_holds_every_rule_of_the_runs_rules_files(
    tmp_path: Path,
    job: Path,  # noqa: F811
) -> None:
    folder = _publish(tmp_path, job)
    body = json.loads((folder / "rules.json").read_bytes())
    rf = load_rules(REPO / RULES)
    assert body["run_hash"] == job.name
    assert body["rules"] == [
        {**r.model_dump(mode="json"), "rules_file": rf.id, "scenario": "adu-benchmark"}
        for r in rf.rules
    ]
    assert all(r["evidence_quote"] for r in body["rules"])
    listed = json.loads((folder.parents[1] / "publish.json").read_bytes())
    assert "rules.json" in listed["runs"][0]["files"]


def test_no_ledger_file_ships_no_ledger_unit(
    tmp_path: Path,
    job: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runs, "REPO", _repo(tmp_path))
    assert not (_publish(tmp_path, job) / "ledger.json").exists()


def test_the_ledger_rows_go_out_with_their_rules_file(
    tmp_path: Path,
    job: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _repo(tmp_path)
    ids = [r.id for r in load_rules(root / RULES).rules]
    rows = [_row("c1", ids[0]), _row("c2", " ".join(ids[1:]))]
    _ledger(root, rows)
    monkeypatch.setattr(runs, "REPO", root)
    body = json.loads((_publish(tmp_path, job) / "ledger.json").read_bytes())
    assert body["run_hash"] == job.name
    assert body["entries"] == [{**r, "rules_file": "adu-benchmark"} for r in rows]


@pytest.mark.parametrize(
    "damage",
    ["changed", "missing", "link", "unknown-rule", "header", "ledger-link"],
)
def test_a_rules_or_ledger_file_that_is_not_the_runs_is_refused(
    tmp_path: Path,
    job: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    root = _repo(tmp_path)
    rules = root / RULES
    ids = [r.id for r in load_rules(rules).rules]
    if damage == "changed":
        rules.write_text(
            rules.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8"
        )
    elif damage == "missing":
        rules.unlink()
    elif damage == "link":
        outside = tmp_path / "outside.yaml"
        shutil.copy(rules, outside)
        rules.unlink()
        rules.symlink_to(outside)
    elif damage == "unknown-rule":
        _ledger(root, [_row("c1", f"{ids[0]} not-a-rule")])
    elif damage == "header":
        _ledger(root, [{k: v for k, v in _row("c1", ids[0]).items() if k != "pending"}],
                header=tuple(c for c in COLUMNS if c != "pending"))  # fmt: skip
    else:
        outside = tmp_path / "outside.csv"
        _ledger(root, [_row("c1", ids[0])]).rename(outside)
        (root / "rules" / "adu-benchmark-clause-ledger.csv").symlink_to(outside)
    monkeypatch.setattr(runs, "REPO", root)
    what = (
        "ledger"
        if damage in ("unknown-rule", "header", "ledger-link")
        else "rules file"
    )
    with pytest.raises(ExportRefused, match=what):
        _publish(tmp_path, job)
    assert not (tmp_path / "site").exists()
