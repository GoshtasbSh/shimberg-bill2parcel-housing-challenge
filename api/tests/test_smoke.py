# This smoke test checks that the api package takes its version from the engine package.
# Session 00 made it; it proves the uv workspace link and holds no product logic.
import b2p
import b2p_api


def test_api_package_uses_the_engine_version() -> None:
    assert b2p_api.__version__ == b2p.__version__
