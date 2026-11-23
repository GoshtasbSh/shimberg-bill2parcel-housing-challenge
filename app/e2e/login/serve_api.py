"""Start the API for the login e2e (app/playwright.login.config.ts) with a test-only
credential file in a temp folder. Session V23 (deploy, lead GO on item 4) made it.

It writes users.json (one test user, its argon2id hash, mode 0600) and an empty
workspace, data and layers folder under the temp folder given as the first argument,
then runs the API on loopback with B2P_API_CREDENTIALS set, so every /api path but
health and login answers 401 until the browser logs in. Nothing goes to the repo.
"""

import json
import os
import sys
from pathlib import Path

from argon2 import PasswordHasher

# Test-only credential, never a real one: login.spec.ts logs in with the same strings.
USER = "e2e-tester"
PASSWORD = "e2e-test-only-password"  # noqa: S105 - a test fixture value
DROP = ("B2P_LLM_", "B2P_API_", "B2P_DATA", "B2P_LAYERS", "B2P_WORKSPACE")


def main() -> None:
    base = Path(sys.argv[1]).resolve()
    port = sys.argv[2]
    for sub in ("workspace", "data", "layers"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    creds = base / "users.json"
    hashed = PasswordHasher().hash(PASSWORD)
    creds.write_text(json.dumps({"users": {USER: hashed}}), encoding="utf-8")
    creds.chmod(0o600)
    env = {k: v for k, v in os.environ.items() if not k.startswith(DROP)}
    env |= {
        "B2P_API_CREDENTIALS": str(creds),
        "B2P_WORKSPACE": str(base / "workspace"),
        "B2P_DATA_DIR": str(base / "data"),
        "B2P_LAYERS_DIR": str(base / "layers"),
        "B2P_API_ENV_FILE": str(base / "no.env"),
        # desktop and phone log in about ten times a minute together; the default of
        # 5 per minute is covered by api/tests/test_exposure.py
        "B2P_API_LOGIN_PER_MIN": "100",
    }
    args = [sys.executable, "-m", "b2p_api.app", "serve", "--port", port]
    os.execve(sys.executable, args, env)  # noqa: S606 - fixed argv, no shell


if __name__ == "__main__":
    main()
