# These tests check the DuckDB memory_limit and threads settings (V05b WP2, 06-DESIGN
# B2 and D-2.5, ARCH-7 config part): the defaults, the B2P_DUCKDB_MEMORY_LIMIT and
# B2P_DUCKDB_THREADS overrides, the refusal of bad values, and that every engine DuckDB
# connection (store build, read-only store, in-memory) opens with them.
import os
from pathlib import Path

import pytest
from b2p import store
from b2p.store import (
    DEFAULT_MEMORY_LIMIT_BYTES,
    MEMORY_ENV,
    THREADS_ENV,
    build_store,
    connect,
    duckdb_config,
    open_duckdb,
)

GIB = 1024**3


def settings(con) -> tuple[str, int]:  # type: ignore[no-untyped-def]
    row = con.sql(
        "SELECT current_setting('memory_limit'), current_setting('threads')"
    ).fetchone()
    assert row is not None
    return str(row[0]), int(row[1])


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MEMORY_ENV, raising=False)
    monkeypatch.delenv(THREADS_ENV, raising=False)


def test_defaults_are_one_gib_and_all_cores() -> None:
    assert DEFAULT_MEMORY_LIMIT_BYTES == GIB
    assert duckdb_config({}) == {
        "memory_limit": f"{GIB}B",
        "threads": os.cpu_count() or 1,
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("4GB", 4 * 1000**3),
        ("4GiB", 4 * GIB),
        ("512 MiB", 512 * 1024**2),
        ("1.5gb", 1_500_000_000),
        ("2147483648", 2 * GIB),
        (" 3 GiB ", 3 * GIB),
    ],
)
def test_memory_limit_parsed_to_bytes(value: str, expected: int) -> None:
    assert duckdb_config({MEMORY_ENV: value})["memory_limit"] == f"{expected}B"


@pytest.mark.parametrize(
    "value",
    [
        "4GB; SET threads=1",
        "4 GB'",
        "abc",
        "-1GB",
        "0",
        "1e9",
        "4 PB",
        "100MB",  # below the 256 MiB floor
        "100000GiB",  # above physical memory
        "nan GB",
    ],
)
def test_bad_memory_limit_refused(value: str) -> None:
    with pytest.raises(ValueError, match=MEMORY_ENV):
        duckdb_config({MEMORY_ENV: value})


def test_threads_override() -> None:
    assert duckdb_config({THREADS_ENV: " 3 "})["threads"] == 3


@pytest.mark.parametrize("value", ["0", "-2", "two", "1.5", "4; x", "100000"])
def test_bad_threads_refused(value: str) -> None:
    with pytest.raises(ValueError, match=THREADS_ENV):
        duckdb_config({THREADS_ENV: value})


def test_blank_values_mean_default() -> None:
    assert duckdb_config({MEMORY_ENV: " ", THREADS_ENV: ""}) == duckdb_config({})


def test_in_memory_connection_gets_defaults() -> None:
    con = open_duckdb()
    try:
        assert settings(con) == ("1.0 GiB", os.cpu_count() or 1)
    finally:
        con.close()


def test_env_override_reaches_every_store_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MEMORY_ENV, "768MiB")
    monkeypatch.setenv(THREADS_ENV, "2")
    seen: list[tuple[str, int]] = []
    real = store._create_views

    def spy(con, sources):  # type: ignore[no-untyped-def]
        seen.append(settings(con))
        return real(con, sources)

    monkeypatch.setattr(store, "_create_views", spy)
    build_store(tmp_path)
    assert seen == [("768.0 MiB", 2)]
    con = connect(tmp_path)
    try:
        assert settings(con) == ("768.0 MiB", 2)
    finally:
        con.close()


def test_bad_env_refused_before_connecting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_store(tmp_path)
    monkeypatch.setenv(THREADS_ENV, "0")
    with pytest.raises(ValueError, match=THREADS_ENV):
        connect(tmp_path)
