"""Select the Ubuntu operator's CLI login without resuming a parent chat."""

import os
import subprocess
from pathlib import Path


def _probe(*args):
    try:
        return (
            subprocess.run(
                ["codex", *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def configure_participant():
    # Run once in the standalone dashboard before starting any threads.
    # The kit launchers create distinct ephemeral, config-free sessions.
    for key in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "CODEX_THREAD_ID",
        "CODEX_INTERNAL_ORIGINATOR_OVERRIDE",
    ):
        os.environ.pop(key, None)
    os.environ.setdefault("CODEX_HOME", str(Path.home() / ".codex"))

    # Desktop launchers can resolve a broken system npm shim on the lab PC.
    # Keep a working CLI first. Only change PATH inside the dashboard.
    fallback = Path.home() / "anaconda3" / "bin"
    if os.access(fallback / "codex", os.X_OK) and not _probe("--version"):
        os.environ["PATH"] = str(fallback) + os.pathsep + os.environ.get("PATH", os.defpath)


def participant_ready():
    return _probe("login", "status")
