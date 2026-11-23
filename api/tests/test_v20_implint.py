"""V20-implint (lead, 2026-11-23): the parcel card reads a run's state.json through the
public runs.read_state, and the supervisor finds the engine folder through b2p.public,
with no behaviour change (the same rows, the same refusals, the same folder).
Session V20-implint made these tests; every value is synthetic.
"""

from pathlib import Path

import b2p
import pytest
from b2p_api import runs, supervisor
from b2p_api.app import Refusal


def test_the_supervisor_engine_root_is_the_folder_of_the_api_s_own_b2p() -> None:
    assert supervisor.engine_root() == Path(b2p.__file__).resolve().parents[1]
    assert supervisor.engine_root() == runs.engine_root()


@pytest.mark.parametrize("body", [b"[]", None, b"not json", b'[{"scenario": 1}]'])
def test_read_state_answers_as_the_private_reader_did(
    tmp_path: Path, body: bytes | None
) -> None:
    if body is not None:
        (tmp_path / "state.json").write_bytes(body)
    try:
        expected: object = runs._results(tmp_path, "state.json", runs._STATE)
    except Refusal as exc:
        expected = (exc.status, exc.error.code)
    try:
        got: object = runs.read_state(tmp_path)
    except Refusal as exc:
        got = (exc.status, exc.error.code)
    assert got == expected
    if body == b"[]":
        assert got == []
    else:
        assert got == (409, "run_unreadable")
