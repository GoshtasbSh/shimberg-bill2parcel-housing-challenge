# This smoke test checks that the engine package imports and reports its version.
# Session 00 made it; it holds no product logic.
import b2p


def test_engine_package_reports_its_version() -> None:
    assert b2p.__version__ == "0.0.0"
