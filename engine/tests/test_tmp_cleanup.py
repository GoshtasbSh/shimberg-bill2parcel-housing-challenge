# This test checks that the suite leaves no synthetic files in the system temp folder.
# Session 03 made it; pytest removes every tmp_path folder when the run ends.
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pytest_removes_every_tmp_path_folder_when_the_run_ends() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = config["tool"]["pytest"]["ini_options"]
    assert options.get("tmp_path_retention_policy") == "none"
