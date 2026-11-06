"""This module describes the bench machine, library versions and git state of a record.

Session V02 made it. The machine is named only by chip, cores, memory, OS and a short
hash of the platform UUID; no hostname, user name or serial number is ever recorded.
Session V02b added the load averages (1, 5 and 15 minutes) read for the load guard
and the engine tree label.
"""

import hashlib
import os
import platform
import re
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]


def _cmd(args: list[str]) -> str:
    """Return a command's stripped stdout, or "" when it fails or is absent."""
    try:
        out = subprocess.run(  # noqa: S603
            args, capture_output=True, text=True, check=False, timeout=10, cwd=REPO
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _sysctl(name: str) -> str:
    return _cmd(["/usr/sbin/sysctl", "-n", name])


def _int(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def machine_id() -> str:
    """Return sha256 of the platform UUID (macOS) or /etc/machine-id, first 16 hex."""
    raw = ""
    if sys.platform == "darwin":
        out = _cmd(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"])
        m = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
        raw = m.group(1) if m else ""
    else:
        for p in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
            if p.is_file():
                raw = p.read_text(encoding="utf-8").strip()
                break
    return hashlib.sha256(raw.encode()).hexdigest()[:16] if raw else "unknown"


def machine_info() -> dict[str, Any]:
    """Return the bench machine description (no hostname, user or serial)."""
    mac = platform.mac_ver()[0]
    return {
        "chip": _sysctl("machdep.cpu.brand_string") or platform.processor(),
        "cores_perf": _int(_sysctl("hw.perflevel0.physicalcpu")),
        "cores_eff": _int(_sysctl("hw.perflevel1.physicalcpu")),
        "mem_bytes": _int(_sysctl("hw.memsize")),
        "os": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "machine_id": machine_id(),
    }


def load_avg() -> tuple[float, float, float] | None:
    """Return the 1, 5 and 15 minute load averages, or None when the OS has none."""
    try:
        a, b, c = os.getloadavg()
    except (OSError, AttributeError):
        return None
    return (a, b, c)


def load_dict(load: tuple[float, float, float] | None) -> dict[str, float] | None:
    """Return a load reading as {"1m", "5m", "15m"} for a record, or None."""
    if load is None:
        return None
    return {"1m": load[0], "5m": load[1], "15m": load[2]}


def versions() -> dict[str, str | None]:
    """Return python and installed numpy, pyarrow, duckdb versions (no import)."""
    out: dict[str, str | None] = {"python": platform.python_version()}
    for name in ("numpy", "pyarrow", "duckdb"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def engine_tree(repo: Path | None = None, sub: str = "engine") -> str | None:
    """Return the git tree hash of sub/ as it is on disk, or None outside a repo.

    Uncommitted edits and new files that are not ignored count, so a row measured on a
    dirty tree can later be matched to its commit with git rev-parse <commit>:engine.
    A throwaway index is used, so the real index and staging area are never touched.
    Session V02b added it.
    """
    where = ["-C", str(repo)] if repo is not None else []
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        steps = (
            ["read-tree", "HEAD"],
            ["add", "-A", "--", sub],
            ["write-tree", f"--prefix={sub}/"],
        )
        out = ""
        for step in steps:
            try:
                done = subprocess.run(  # noqa: S603
                    ["git", *where, *step],  # noqa: S607
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=60,
                    env=env,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
            if done.returncode != 0:
                return None
            out = done.stdout.strip()
    return out or None


def git_state() -> dict[str, Any]:
    """Return the parent sha, whether tracked files differ, and the engine tree."""
    sha = _cmd(["git", "rev-parse", "HEAD"]) or None
    status = _cmd(["git", "status", "--porcelain", "--untracked-files=no"])
    return {"parent_sha": sha, "dirty": bool(status), "engine_tree": engine_tree(REPO)}
