"""Tests of the rules and clause-ledger units of the judged static site (V27 item c,
D-4.12 "every question card ... drill, Note"): rules.json holds the rules of every
rules file the run simulated (each file checked against the sha the run manifest
recorded), ledger.json the rows of each file's <stem>-clause-ledger.csv beside it,
and a changed, missing or linked file or a ledger row naming an unknown rule is
refused. Session V27 made them before the code; the run is the synthetic sample.
The run records each ledger's sha (manifest ledgers, lead decision 2026-11-22); a
ledger with no recorded sha or another sha publishes no ledger.json ("not computed")."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
from pathlib import Path

import pytest
from b2p import runhash, runs
from b2p.compiler.ledger import COLUMNS
from b2p.download import REPO
from b2p.grid_export import ExportRefused
from b2p.publish import RUNS_DIR, publish_site

from b2p.rules import load_rules
from synth_store import build_sample, write_illustrative_assumptions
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


def _publish(tmp: Path, job: Path, ledgers: dict[str, str] | None = None) -> Path:  # noqa: F811
    """Publish a copy of job; ledgers, when given, is written into the copy's manifest
    as the ledger shas the run recorded (a run made with those ledgers beside it)."""
    out = tmp / "site"
    ws = _workspace(tmp, job)
    if ledgers is not None:
        path = next(ws.glob(f"projects/*/runs/{job.name}/manifest.json"))
        m = json.loads(path.read_bytes())
        m["ledgers"] = ledgers
        path.write_text(json.dumps(m), encoding="utf-8")
    publish_site(ws, out, _config(tmp, FIXTURE_K), allow_synthetic=True)
    return out / RUNS_DIR / job.name


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _recorded(path: Path) -> dict[str, str]:
    """The manifest ledgers map of a run whose rules file RULES had path beside it."""
    return {RULES: _sha(path)}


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
    recorded = _recorded(_ledger(root, rows))
    monkeypatch.setattr(runs, "REPO", root)
    body = json.loads((_publish(tmp_path, job, recorded) / "ledger.json").read_bytes())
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
    recorded = None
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
        recorded = _recorded(_ledger(root, [_row("c1", f"{ids[0]} not-a-rule")]))
    elif damage == "header":
        recorded = _recorded(_ledger(
            root, [{k: v for k, v in _row("c1", ids[0]).items() if k != "pending"}],
            header=tuple(c for c in COLUMNS if c != "pending")))  # fmt: skip
    else:
        outside = tmp_path / "outside.csv"
        recorded = _recorded(_ledger(root, [_row("c1", ids[0])]))
        _ledger(root, [_row("c1", ids[0])]).rename(outside)
        (root / "rules" / "adu-benchmark-clause-ledger.csv").symlink_to(outside)
    monkeypatch.setattr(runs, "REPO", root)
    what = (
        "ledger"
        if damage in ("unknown-rule", "header", "ledger-link")
        else "rules file"
    )
    with pytest.raises(ExportRefused, match=what):
        _publish(tmp_path, job, recorded)
    assert not (tmp_path / "site").exists()


@pytest.mark.parametrize("case", ["no-sha", "other-sha", "gone"])
def test_a_ledger_the_run_did_not_record_publishes_no_ledger_unit(
    tmp_path: Path,
    job: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    # lead decision 2026-11-22: never an unverified ledger. A ledger written after
    # the run (no sha), edited since (another sha) or gone since publishes no
    # ledger.json, so the page says "not computed"; rules.json still goes out.
    root = _repo(tmp_path)
    ids = [r.id for r in load_rules(root / RULES).rules]
    path = _ledger(root, [_row("c1", ids[0])])
    recorded = None if case == "no-sha" else _recorded(path)
    if case == "other-sha":
        _ledger(root, [_row("c1", ids[0]), _row("c2", ids[0])])
    elif case == "gone":
        path.unlink()
    monkeypatch.setattr(runs, "REPO", root)
    folder = _publish(tmp_path, job, recorded)
    assert not (folder / "ledger.json").exists()
    assert (folder / "rules.json").exists()
    listed = json.loads((folder.parents[1] / "publish.json").read_bytes())
    assert "ledger.json" not in listed["runs"][0]["files"]


def test_a_run_without_a_ledger_has_no_ledgers_key(job: Path) -> None:  # noqa: F811
    # no rules file of the run has a ledger beside it: the manifest bytes are as
    # before (no ledgers key), and ledgers is never part of the run identity
    assert "ledgers" not in json.loads((job / "manifest.json").read_bytes())
    assert "ledgers" not in runhash.FIELDS


@pytest.fixture(scope="module")
def two(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A real run of a scenario with a clause ledger beside its rules file
    (livelocal) and one without (adu-benchmark): the synthetic sample, 16 draws."""
    base = tmp_path_factory.mktemp("ledger-run")
    data = build_sample(base / "data")
    a = write_illustrative_assumptions(data / "illustrative.yaml")
    return runs.run_simulation(
        [11], ["adu-benchmark", "livelocal"], base / "runs", draws=16, seed=7,
        metric="permits_authorized", data=data, assumptions=a,
    )  # fmt: skip


LIVELOCAL_LEDGER = "rules/livelocal-clause-ledger.csv"


def test_a_run_records_its_ledger_sha_and_publishes_that_ledger(
    tmp_path: Path,
    two: Path,
) -> None:
    # the manifest records the livelocal ledger's sha by its rules input path, and
    # publish ships its rows
    m = json.loads((two / "manifest.json").read_bytes())
    ledger = REPO / LIVELOCAL_LEDGER
    rules_in = {i["key"]: i["path"] for i in m["inputs"] if i["role"] == "rules"}
    assert m["ledgers"] == {rules_in["livelocal"]: _sha(ledger)}
    body = json.loads((_publish(tmp_path, two) / "ledger.json").read_bytes())
    with ledger.open(encoding="utf-8", newline="") as f:
        want = list(csv.DictReader(f))
    assert body["entries"] == [{**r, "rules_file": "livelocal"} for r in want]


def test_one_unrecorded_ledger_leaves_the_whole_ledger_unit_out(
    tmp_path: Path,
    two: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # the livelocal ledger matches its recorded sha, but a ledger written beside
    # adu-benchmark after the run has none: no ledger.json at all, never a part
    root = _repo(tmp_path)
    shutil.copy(REPO / "rules" / "livelocal.yaml", root / "rules" / "livelocal.yaml")
    shutil.copy(REPO / LIVELOCAL_LEDGER, root / LIVELOCAL_LEDGER)
    ids = [r.id for r in load_rules(root / RULES).rules]
    _ledger(root, [_row("c1", ids[0])])
    monkeypatch.setattr(runs, "REPO", root)
    folder = _publish(tmp_path, two)
    assert not (folder / "ledger.json").exists()
    assert (folder / "rules.json").exists()
