"""V20-repro (lead, 2026-11-22): make reproduce failed on the real sb1730 2.x run
because options.parquet bytes differed between two runs with the same run hash, in the
causing_rules column only. Two field-change patterns that the same rules explain join
to the same text, so the dictionary held one text twice, and pyarrow then writes
uninitialized bytes. Each causing_rules text must appear once. Synthetic values."""

from __future__ import annotations

import io
from types import SimpleNamespace

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from b2p.pipeline import PARQUET_OPTIONS, RUN_OPTIONS, _parcel_rules, _rules_column


def _resolved() -> SimpleNamespace:
    # one rule r1 changes two fields: parcels that differ in a only, in b only, and in
    # both are three bit patterns but one text "r1"; r2 changes c.
    today = {"a": np.zeros(6), "b": np.zeros(6), "c": np.zeros(6)}
    bill = {
        "a": np.array([1.0, 0, 1, 0, 0, 0]),
        "b": np.array([0.0, 1, 1, 0, 0, 0]),
        "c": np.array([0.0, 0, 0, 1, 0, 0]),
    }
    rules = {"a": ["r1"], "b": ["r1"], "c": ["r2"]}
    return SimpleNamespace(today=today, bill=bill, causing_rules=rules)


def test_each_causing_rules_text_appears_once() -> None:
    codes, texts = _parcel_rules(_resolved(), 6)  # type: ignore[arg-type]
    assert len(texts) == len(set(texts))
    assert [texts[c] for c in codes] == ["r1", "r1", "r1", "r2", "", ""]


def test_the_options_column_dictionary_has_no_repeated_value_and_stable_bytes() -> None:
    rules = _parcel_rules(_resolved(), 6)  # type: ignore[arg-type]
    k = len(RUN_OPTIONS)
    col = _rules_column(np.ones(6 * k, dtype=bool), rules, k)
    values = col.dictionary.to_pylist()
    assert len(values) == len(set(values))

    def write() -> bytes:
        buf = io.BytesIO()
        pq.write_table(pa.table({"causing_rules": col}), buf, **PARQUET_OPTIONS)
        return buf.getvalue()

    first = write()
    assert all(write() == first for _ in range(20))


def test_two_missing_patterns_that_name_the_same_inputs_share_one_text() -> None:
    from b2p.eligibility import _BIT, INPUT_COLUMNS
    from b2p.pipeline import _missing_column

    one = int(_BIT[INPUT_COLUMNS[0]])
    bits = np.array([0, one, one | (1 << 24), one], dtype=np.uint32)  # class bits only
    col = _missing_column(bits)
    values = col.dictionary.to_pylist()
    assert len(values) == len(set(values))
    assert col.to_pylist()[1] == col.to_pylist()[2] == INPUT_COLUMNS[0]
