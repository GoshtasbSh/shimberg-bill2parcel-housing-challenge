"""Tests of the builder-response floor on 2.x headlines (lead F1, 2026-11-22,
D-1.39 (d)): a 2.x run reads its option rule's registered e0 (protocol.yaml
beta_floor) and the top of the fitted file's e range (its e_to_beta, written from the
e prior high), records the floor in the manifest when e0 is above it, and every 2.x
state and county difference Figure then carries the builder_response_at_floor badge
and the floor label. Session V30 made them; every number is planted test data except
the registered Alachua values."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from b2p import fit, fitted, hazard_run, protocol, runs
from b2p.figure import answers, answers_from_run
from b2p.manifests import (
    BuilderFloor,
    CountyResult,
    RunManifest,
    StateResult,
    load_run_manifest,
)
from b2p.methods import default_methods
from b2p.outcome_draws import read_outcome_draws
from test_fitted import METHOD
from test_v21_run_v2 import (  # noqa: F401 (pytest fixtures)
    _fitted_paths,
    assumptions,
    data,
    go,
    planted,
    reg,
    run,
    sha,
    write,
)

BADGE = "builder_response_at_floor"
RULE = default_methods()["option_rule"]


def _protocol(tmp: Path, rows: dict[str, Any]) -> tuple[Path, Path]:
    path = tmp / "protocol.yaml"
    path.write_text(
        yaml.safe_dump({"version": 1, "beta_floor": rows}), encoding="utf-8"
    )
    sha_path = tmp / "protocol.sha256"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    sha_path.write_text(f"{digest}  protocol.yaml\n", encoding="utf-8")
    return path, sha_path


def test_the_registered_alachua_fit_sits_at_the_floor() -> None:
    # The real registration: the default option rule's e0 against the real fitted
    # file's e range, both read from the repo files, never a copy.
    (name,) = [p.name for p in fitted.FITTED.glob("12001-*.json")]
    f = fitted.load("12001", name[len("12001-") : -len(".json")])
    top = max(e for e, _ in f.e_to_beta)
    reg_ = yaml.safe_load(protocol.PROTOCOL.read_text(encoding="utf-8"))
    assert top == reg_["e_prior"]["high"]
    e0 = float(reg_["beta_floor"][RULE]["e0"])
    floor, why = hazard_run.floor_of(protocol.PROTOCOL, protocol.SHA_FILE, RULE, top)
    assert why is None
    assert floor == BuilderFloor(
        option_rule=RULE, e0=e0, e_high=top, label=fit.floor_label(top, e0)
    )
    assert floor is not None and floor.e0 > floor.e_high


def test_no_floor_when_e0_is_inside_the_range_or_not_measured(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    inside = _protocol(tmp_path / "a", {RULE: {"e0": 0.3}})
    assert hazard_run.floor_of(*inside, RULE, 0.4) == (None, None)
    # Lead decision (review row 26): strict >, e0 equal to the study high is not below.
    assert hazard_run.floor_of(*inside, RULE, 0.3) == (None, None)
    above, why = hazard_run.floor_of(*inside, RULE, 0.25)
    assert why is None
    assert above is not None and above.label == fit.floor_label(0.25, 0.3)
    (tmp_path / "b").mkdir()
    unmeasured = _protocol(tmp_path / "b", {RULE: {"e0": None}, METHOD: {"e0": 9.0}})
    # V30 G3: no measured e0 gives no floor and the reason, which the run logs.
    for rule in (RULE, "other@1.0.0"):
        floor, why = hazard_run.floor_of(*unmeasured, rule, 0.1)
        assert floor is None
        assert why == hazard_run.no_floor_note(unmeasured[0], rule)
        assert rule in why and "no measured e0" in why


def test_an_edited_protocol_is_refused(tmp_path: Path) -> None:
    path, sha_path = _protocol(tmp_path, {RULE: {"e0": 0.3}})
    path.write_text(path.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    with pytest.raises(ValueError, match="registered sha"):
        hazard_run.floor_of(path, sha_path, RULE, 0.1)


def _parts(
    folder: Path,
) -> tuple[RunManifest, list[StateResult], list[CountyResult]]:
    m = load_run_manifest(folder / "manifest.json")
    state = [
        StateResult.model_validate(r)
        for r in json.loads((folder / "state.json").read_text("utf-8"))
    ]
    counties = [
        CountyResult.model_validate(r)
        for r in json.loads((folder / "counties.json").read_text("utf-8"))
    ]
    return m, state, counties


def _difference(figures: Any) -> list[Any]:
    return [f.root for f in figures if f.root.stamp_scope == "difference"]


def test_every_difference_figure_carries_the_floor_badge_and_label(
    run: Path,  # noqa: F811
) -> None:
    m, state, counties = _parts(run)
    # The planted protocol measures no e0 for the run's option rule: no floor, the
    # manifest has no builder_floor key (V30 G2) and run.log says why (V30 G3).
    assert m.builder_floor is None
    raw = json.loads((run / "manifest.json").read_text("utf-8"))
    assert "builder_floor" not in raw
    log = (run / "run.log").read_text(encoding="utf-8").splitlines()
    assert sum(x.startswith("note: no builder-floor label:") for x in log) == 1
    plain = answers(m, state, counties, read_outcome_draws(run))
    assert all(BADGE not in f.root.badges for f in plain.figures)
    floor = BuilderFloor(
        option_rule=RULE, e0=0.6, e_high=0.5, label=fit.floor_label(0.5, 0.6)
    )
    at = answers(
        m.model_copy(update={"builder_floor": floor}), state, counties,
        read_outcome_draws(run),
    )  # fmt: skip
    diff = _difference(at.figures)
    assert {f.level for f in diff} == {"state", "county"}
    for f in diff:
        assert f.badges.count(BADGE) == 1
        assert f.labels.count(floor.label) == 1
    # The today baseline is a level, not a builder response: no floor badge.
    assert all(BADGE not in f.root.badges for f in at.figures
               if f.root.stamp_scope == "level")  # fmt: skip


def test_a_run_whose_e0_is_above_the_fitted_range_writes_the_floor(
    data: Path,  # noqa: F811
    assumptions: Path,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # End to end: the planted fitted e range tops at 1.0, the planted e0 of the
    # run's option rule is 1.5, so the manifest records the floor and answers_from_run
    # puts the badge and label on every difference Figure; the log prints it.
    path, sha_path = _protocol(tmp_path, {METHOD: {"e0": 0.12}, RULE: {"e0": 1.5}})
    folder = {"dir": tmp_path / "fitted", "protocol": path, "sha": sha_path}
    monkeypatch.setattr(runs, "FITTED_DIR", folder["dir"])
    monkeypatch.setattr(runs, "FITTED_PROTOCOL", (path, sha_path))
    out = go(tmp_path / "out", data, assumptions, write(folder, planted("12001")))
    m = load_run_manifest(out / "manifest.json")
    want = fit.floor_label(1.0, 1.5)
    assert m.builder_floor == BuilderFloor(
        option_rule=RULE, e0=1.5, e_high=1.0, label=want
    )
    log = (out / "run.log").read_text(encoding="utf-8")
    assert f"label: {want}" in log.splitlines()
    diff = _difference(answers_from_run(out).figures)
    assert diff and all(BADGE in f.badges and want in f.labels for f in diff)
