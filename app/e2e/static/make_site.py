"""Write a real `make publish` site of one clearly synthetic 2.x run for the static e2e.

Session V27 made it (static adapter). It builds the synthetic store sample, runs the 2.x
engine with a planted fitted file (the V21 test helpers), runs the beta sweep, and
publishes the run with a fixture k into the folder given as the only argument. Every
number is planted and illustrative, never real. Run from the repo:
`uv run python app/e2e/static/make_site.py OUT`.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine" / "tests"))

import yaml  # noqa: E402
from b2p import fitted, pipeline, runs  # noqa: E402
from b2p.publish import publish_site  # noqa: E402
from class_baseline import FIXTURE  # noqa: E402
from synth_store import ILLUSTRATIVE_CHANGES, build_sample  # noqa: E402
from test_fitted import _protocol  # noqa: E402
from test_v21_run_v2 import DRAWS, SCENARIOS, V2, planted  # noqa: E402

FIXTURE_K = 5  # fixture value only, never the published k (NOT FOUND until counsel)


def _assumptions(data: Path) -> Path:
    content = yaml.safe_load(V2.read_text(encoding="utf-8"))
    for item in content["assumptions"]:
        change = ILLUSTRATIVE_CHANGES.get(item["key"])
        if isinstance(change, dict):
            item.update(change)
        elif change is not None:
            item["value"] = change
    path = data / "illustrative-v2.yaml"
    path.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return path


def main(out: Path) -> str:
    pipeline.BASELINE = FIXTURE  # the synthetic class baseline of the engine tests
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        data = build_sample(tmp / "data")
        protocol, sha_path = _protocol(tmp, 0.12)
        runs.FITTED_DIR = tmp / "fitted"
        runs.FITTED_PROTOCOL = (protocol, sha_path)
        written = fitted.write(planted("12001"), runs.FITTED_DIR, protocol, sha_path)
        ws = tmp / "workspace"
        folder = ws / "projects" / "synthetic-bill"
        run = runs.run_simulation(
            [11], SCENARIOS, folder / "runs", draws=DRAWS, seed=7,
            metric="permits_authorized", data=data, assumptions=_assumptions(data),
            fitted={"12001": written.stem.split("-")[1]}, allow_planted=True,
        )  # fmt: skip
        runs.run_sweep(run, data)
        project = {
            "id": "synthetic-bill",
            "title": "Synthetic sample bill (illustrative)",
            "label": "synthetic sample (illustrative)",
            "published_run_id": run.name,
            "archived_run_ids": [],
        }
        (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
        cfg = tmp / "publish.yaml"
        cfg.write_text(f"k: {FIXTURE_K}\n", encoding="utf-8")
        publish_site(ws, out, cfg)
        return run.name


if __name__ == "__main__":
    print(main(Path(sys.argv[1]).resolve()))
