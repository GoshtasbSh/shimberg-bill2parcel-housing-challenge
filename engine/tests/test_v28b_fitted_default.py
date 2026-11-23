"""Tests of the registered fitted-parameter set a 2.x run takes by default (lead F7-7,
2026-11-22): b2p.fitted.registered lists the county's files that load (edited, other
county's and, unless allowed, planted files are left out), and runs.resolve_fitted
picks the one registered file per run county, accepts an override only from that set
and refuses none, several or an unknown sha. Session V28b made them (WP0); every file
here is planted test data, never real."""

import json
from pathlib import Path

import pytest
from b2p import fitted, runs
from test_fitted import _protocol, planted


@pytest.fixture
def reg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    path, sha_path = _protocol(tmp_path, 0.12)
    folder = tmp_path / "fitted"
    monkeypatch.setattr(runs, "FITTED_DIR", folder)
    monkeypatch.setattr(runs, "FITTED_PROTOCOL", (path, sha_path))
    return {"dir": folder, "protocol": path, "sha": sha_path}


def write(reg: dict[str, Path], f: fitted.Fitted | None = None) -> str:
    path = fitted.write(f or planted(), reg["dir"], reg["protocol"], reg["sha"])
    return path.stem.split("-", 1)[1]


def listed(reg: dict[str, Path], fips: str = "12001", **kw: bool) -> list[str]:
    return fitted.registered(fips, reg["dir"], reg["protocol"], reg["sha"], **kw)


def test_registered_lists_only_files_that_load(reg: dict[str, Path]) -> None:
    sha = write(reg)
    assert listed(reg) == []  # a planted file needs allow_planted
    assert listed(reg, allow_planted=True) == [sha]
    # an edited copy under a sha-looking name and another county's file are not listed
    body = json.loads((reg["dir"] / f"12001-{sha}.json").read_text(encoding="utf-8"))
    body["shock_sd"] = 0.3
    (reg["dir"] / f"12001-{'e' * 64}.json").write_text(json.dumps(body), "utf-8")
    (reg["dir"] / "12001-not-a-sha.json").write_text("{}", "utf-8")
    assert listed(reg, allow_planted=True) == [sha]
    assert listed(reg, "12003", allow_planted=True) == []


def test_a_registered_file_edited_in_place_drops_out(reg: dict[str, Path]) -> None:
    """registered() memoises one load per file state (lead checker 2026-11-22): a
    listed file edited in place, under its own name, is loaded again and left out;
    so is every file once the protocol it was written under is edited."""
    import os

    sha = write(reg)
    path = reg["dir"] / f"12001-{sha}.json"
    assert listed(reg, allow_planted=True) == [sha]
    assert listed(reg, allow_planted=True) == [sha]  # from the memo
    body = json.loads(path.read_text(encoding="utf-8"))
    body["shock_sd"] = 0.3
    path.write_text(json.dumps(body), "utf-8")
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert listed(reg, allow_planted=True) == []
    other = write(reg)
    assert listed(reg, allow_planted=True) == [other]
    proto = reg["protocol"]
    proto.write_bytes(proto.read_bytes() + b"\n")
    assert listed(reg, allow_planted=True) == []


def test_the_one_registered_file_is_the_default(reg: dict[str, Path]) -> None:
    sha = write(reg)
    assert runs.resolve_fitted([11], None, allow_planted=True) == {"12001": sha}
    assert runs.resolve_fitted([11], {"12001": sha}, allow_planted=True) == {
        "12001": sha
    }


def test_no_registered_file_is_refused(reg: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match="no registered fitted-parameter file"):
        runs.resolve_fitted([11], None, allow_planted=True)
    write(reg)
    with pytest.raises(ValueError, match="no registered fitted-parameter file"):
        runs.resolve_fitted([11], None)  # the only file is planted


def test_several_registered_files_need_an_override(reg: dict[str, Path]) -> None:
    a = write(reg)
    b = write(reg, planted(shock_sd=0.2))
    assert a != b
    with pytest.raises(ValueError, match="2 registered fitted-parameter files"):
        runs.resolve_fitted([11], None, allow_planted=True)
    assert runs.resolve_fitted([11], {"12001": b}, allow_planted=True) == {"12001": b}


def test_an_override_outside_the_registered_set_is_refused(
    reg: dict[str, Path],
) -> None:
    write(reg)
    with pytest.raises(ValueError, match="not a registered fitted-parameter file"):
        runs.resolve_fitted([11], {"12001": "0" * 64}, allow_planted=True)
    with pytest.raises(ValueError, match="outside the run"):
        runs.resolve_fitted([11], {"12003": "0" * 64}, allow_planted=True)
