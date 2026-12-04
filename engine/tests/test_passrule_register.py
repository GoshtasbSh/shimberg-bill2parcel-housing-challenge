"""Tests of b2p.passrule.register: the pass_rule section goes into a copy of
validation/protocol.yaml once, before beta_floor (which stays last for register_e0),
and the sha is re-registered. Session V26 (WP1) made this file.
"""

from pathlib import Path

import pytest
import yaml
from b2p import passrule, protocol

ROOT = Path(__file__).resolve().parents[2]


NOTE = "\n# The backtest pass rule"
FLOOR = "\n# The beta floor e0"


def base_text() -> str:
    """The registered file without pass_rule (the state before V26 registered it)."""
    text = protocol.PROTOCOL.read_text(encoding="utf-8")
    if NOTE not in text:
        return text
    return text[: text.index(NOTE)] + text[text.index(FLOOR) :]


@pytest.fixture
def copy(tmp_path: Path) -> tuple[Path, Path]:
    p, s = tmp_path / "protocol.yaml", tmp_path / "protocol.sha256"
    p.write_text(base_text(), encoding="utf-8")
    s.write_text(f"{protocol.sha(p)}  protocol.yaml\n", encoding="utf-8")
    return p, s


def test_the_real_file_holds_the_registered_rule() -> None:
    got = passrule.load()
    data = yaml.safe_load(protocol.PROTOCOL.read_text(encoding="utf-8"))
    want = passrule.section(methods_default=dict(data["methods_default"]))
    assert {k: v for k, v in got.items() if k != "evidence"} == want
    ev = got["evidence"]
    assert ev["register"] is True and ev["rho_hat"] == 0.024
    assert max(ev["false_pass_072_by_sd"].values()) <= 0.10
    assert max(ev["false_pass_088_by_sd"].values()) <= 0.10
    assert ev["alachua_power_max"] == 0.0


def test_the_copy_without_pass_rule_is_the_v20_file() -> None:
    assert NOTE in protocol.PROTOCOL.read_text(encoding="utf-8")
    assert "\npass_rule:\n" not in base_text()


def evidence(ok: bool = True) -> dict[str, object]:
    return {"rho_hat": 0.024, "register": ok, "sim_sha256": "0" * 64}


def test_register_inserts_before_beta_floor_and_reregisters(
    copy: tuple[Path, Path],
) -> None:
    p, s = copy
    sec = passrule.section(methods_default={"option_rule": "max_g@1.0.0"})
    new = passrule.register(sec, evidence(), path=p, sha_path=s)
    assert new == protocol.check(p, s)
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert list(data)[-1] == "beta_floor"
    assert list(data)[-2] == "pass_rule"
    assert data["pass_rule"]["form"] == "equivalence"
    assert data["pass_rule"]["evidence"]["rho_hat"] == 0.024
    old = yaml.safe_load(base_text())
    for key in old:
        assert data[key] == old[key]


def test_register_refuses_twice(copy: tuple[Path, Path]) -> None:
    p, s = copy
    sec = passrule.section(methods_default={})
    passrule.register(sec, evidence(), path=p, sha_path=s)
    with pytest.raises(ValueError, match="already registered"):
        passrule.register(sec, evidence(), path=p, sha_path=s)


def test_register_refuses_when_false_pass_fails(copy: tuple[Path, Path]) -> None:
    p, s = copy
    with pytest.raises(ValueError, match="false-pass"):
        passrule.register(passrule.section(methods_default={}), evidence(False),
                          path=p, sha_path=s)  # fmt: skip


def test_register_refuses_an_edited_file(copy: tuple[Path, Path]) -> None:
    p, s = copy
    p.write_text(p.read_text(encoding="utf-8") + "\n# edit\n", encoding="utf-8")
    with pytest.raises(ValueError, match="refused"):
        passrule.register(passrule.section(methods_default={}), evidence(),
                          path=p, sha_path=s)  # fmt: skip


def test_registered_rule_reads_back_and_validates(copy: tuple[Path, Path]) -> None:
    p, s = copy
    sec = passrule.section(methods_default={"option_rule": "max_g@1.0.0"})
    passrule.register(sec, evidence(), path=p, sha_path=s)
    got = passrule.load(path=p, sha_path=s)
    assert got["pooled"]["coverage_margin"] == [0.75, 0.85]
    p.write_text(
        p.read_text(encoding="utf-8").replace("- 0.75\n", "- 0.74\n", 1),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="refused"):
        passrule.load(path=p, sha_path=s)


# lead approved 2026-11-22, option_class_rule 2.0.0 smooth, e0 re-measured
# on FGIO 2026-11-18; re-registered 2026-11-28 with pool_rule 1.0.0 (Step 2 B)
# and validation_rule 1.0.0 (Step 2 D), and pool_rule 1.1.0 (2026-12-03, D2 to D4)
APPROVED = "08b805dea4fbea5ace2d2aa951922de40980e13d3ecca087b28ef7c46dd64929"


def test_the_approved_sha_is_the_registered_one() -> None:
    # Lead STOP answer 2026-11-16: this sha is approved for the sealed read.
    assert passrule.APPROVED_SHA == APPROVED == protocol.registered()


def test_sealed_read_guard_passes_only_the_approved_sha_and_default_map() -> None:
    data = yaml.safe_load(protocol.PROTOCOL.read_text(encoding="utf-8"))
    default = dict(data["methods_default"])
    rule = passrule.require_sealed_read(default)
    assert rule["form"] == "equivalence"
    planted = {**default, "option_rule": "mnl@1.0.0"}
    with pytest.raises(ValueError, match="methods_default"):
        passrule.require_sealed_read(planted)


def test_sealed_read_guard_refuses_another_sha(copy: tuple[Path, Path]) -> None:
    p, s = copy
    sec = passrule.section(methods_default={})
    passrule.register(sec, evidence(), path=p, sha_path=s)
    with pytest.raises(ValueError, match="approved"):
        passrule.require_sealed_read({}, path=p, sha_path=s)
