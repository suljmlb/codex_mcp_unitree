"""User-local x86-64 Linux CPU build. Never starts hardware during setup."""

import argparse
import os
import platform
import subprocess
import sys
import tempfile

from native_stage import WORK, build, install
from vision import ROOT, check


def command(exe, base, mode):
    return [str(exe), "-I", "-B", str(ROOT / "native_worker.py"), str(base), mode]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", nargs="?", default="sim", choices=("sim", "menu", "controller", "tasks")
    )
    mode = parser.parse_args().mode
    check(
        platform.system() == "Linux" and platform.machine() in ("x86_64", "amd64"),
        "Use a local x86-64 Linux laptop. For observation only use --lite.",
    )
    check(os.getuid() != 0, "Run from your normal user account")
    check(not os.environ.get("CYCLONEDDS_URI"), "Use a clean shell without a DDS network override.")
    if mode == "sim":
        print("CPU setup and simulation only. Uses a private Python under", WORK, flush=True)
    else:
        check(WORK.exists(), "Run sh monday.sh --native first")
    exe = install()
    base = build()
    if mode in ("controller", "tasks"):
        check(
            (base / "simulation.json").is_file(),
            "Run sh monday.sh --native for this exact build first.",
        )
    env = dict(os.environ)
    for key in (
        "PYTHONHOME",
        "PYTHONPATH",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "CYCLONEDDS_HOME",
        "G1_LAPTOP_MENU",
    ):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="g1-native-") as tmp:
        if mode == "menu":
            env["CODEX_HOME"] = tmp
            env["PATH"] = str(ROOT / "runs/laptop/cli/bin") + os.pathsep + env.get("PATH", "")
        subprocess.run(command(exe, base, mode), env=env, check=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (
        RuntimeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as exc:
        sys.exit(str(exc) or "Interrupted")
