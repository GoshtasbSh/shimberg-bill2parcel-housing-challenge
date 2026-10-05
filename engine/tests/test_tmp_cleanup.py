# This test checks that the suite leaves no synthetic files in the system temp folder.
# Session 03 made it; pytest removes every tmp_path folder when the run ends.
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pytest_removes_every_tmp_path_folder_when_the_run_ends() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = config["tool"]["pytest"]["ini_options"]
    assert options.get("tmp_path_retention_policy") == "none"


def test_each_run_keeps_its_tmp_path_folders_in_its_own_base_folder(
    tmp_path: Path,
) -> None:
    parents = [p.name for p in tmp_path.parents]
    assert any(name.startswith("b2p-pytest-") for name in parents)
    assert not any(name.startswith("pytest-of-") for name in parents)
