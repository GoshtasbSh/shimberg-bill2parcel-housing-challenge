"""This module describes the bench machine, library versions and git state of a record.

Session V02 made it. The machine is named only by chip, cores, memory, OS and a short
hash of the platform UUID; no hostname, user name or serial number is ever recorded.
"""

import hashlib
import platform
import re
import subprocess
import sys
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


def versions() -> dict[str, str | None]:
    """Return python and installed numpy, pyarrow, duckdb versions (no import)."""
    out: dict[str, str | None] = {"python": platform.python_version()}
    for name in ("numpy", "pyarrow", "duckdb"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def git_state() -> dict[str, Any]:
    """Return the parent commit sha and whether tracked files differ from it."""
    sha = _cmd(["git", "rev-parse", "HEAD"]) or None
    status = _cmd(["git", "status", "--porcelain", "--untracked-files=no"])
    return {"parent_sha": sha, "dirty": bool(status)}
