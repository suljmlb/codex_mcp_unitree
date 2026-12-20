"""Developer-only, one bounded live model attempt in a new simulator."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from actor import PROMPT, TASK, trial_command
from isolation import actor_profile, channel, denied_checks
from smoke import simulator

from unitree_g1_mcp.tasks import TASKS

MOTION_LIMITS = dict.fromkeys(TASKS, 100)
SECONDS = 660


def account_profile(folder, cli, home):
    # Only the installed CLI handles its existing ChatGPT login. No copy or
    # programmatic reading of secrets. Deny project, user context and history.
    parents = " ".join(f"(literal {json.dumps(str(p))})" for p in (home, *home.parents))
    return (
        actor_profile(folder, cli)
        + f"""
(deny file-read* (with errno 2) (subpath {json.dumps(str(home))}))
(allow file-read-metadata {parents})
(allow file-read* (literal {json.dumps(str(home / "auth.json"))}))
(allow file-read* file-write-data file-write-create (literal {json.dumps(str(home / "installation_id"))}))
"""
    )


def check_login():
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        folder = Path(tmp)
        cli = shutil.which("codex")
        userhome = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
        profile = account_profile(folder, cli, userhome)
        env = {
            "HOME": tmp,
            "CODEX_HOME": str(userhome),
            "TMPDIR": tmp,
            "PATH": "/usr/bin:/bin:/usr/sbin",
        }
        subprocess.run(
            ["/usr/bin/sandbox-exec", "-p", profile, cli, "login", "status"],
            env=env,
            cwd=tmp,
            check=True,
        )
        return userhome


def attempt(home, scene):
    limit = MOTION_LIMITS[scene]
    prompt = (
        PROMPT
        + TASK
        + f" You have at most {limit} simulated movement commands and {SECONDS} seconds."
        " Report observed progress, recovery attempts and any remaining uncertainty."
    )
    with simulator(max_motions=limit, scene=scene) as (port, viewer, folder):
        with channel(port) as (workspace, env, prefix, args):
            env["CODEX_HOME"] = str(home)
            prefix[2] = account_profile(workspace, prefix[-1], home)
            denied_checks(prefix[2], port)
            cmd = trial_command(args)
            try:
                outcome = subprocess.run(
                    [*prefix, *cmd[1:], "-c", 'model_reasoning_effort="medium"', prompt],
                    cwd=workspace,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    timeout=SECONDS,
                    capture_output=True,
                    text=True,
                )
            except subprocess.TimeoutExpired:
                print("Trial reached its time limit")
            else:
                if outcome.returncode:
                    signals = (
                        "permission denied",
                        "operation not permitted",
                        "unauthorized",
                        "missing credentials",
                        "connection failed",
                        "auth",
                        "failed to initialize",
                        "MCP startup",
                        "stream disconnected",
                        "rate limit",
                        "configuration",
                        "error loading",
                        "read-only",
                        "error sending request",
                        "unexpected status",
                    )
                    print(
                        "CLI exit",
                        outcome.returncode,
                        [s for s in signals if s.lower() in outcome.stderr.lower()],
                    )
                else:
                    print(outcome.stdout[-1500:])
        state = viewer.get("/api/state").json()
        if state["busy"]:
            viewer.post("/api/action", json={"type": "stop"})
        print(
            "Sequence",
            state["sequence"],
            "declared",
            bool(state["completion"]),
            "passed",
            (state["completion"] or {}).get("passed"),
        )
    print("Private episode", folder.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", choices=tuple(MOTION_LIMITS), default="bottle")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check-login", action="store_true", help="Check the CLI's login status only"
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help=(
            "Send simulated RGB, readings and the task to Codex using your account. "
            f"Allow {SECONDS} seconds per trial. Movement limits by task are "
            + ", ".join(f"{task} {limit}" for task, limit in MOTION_LIMITS.items())
            + "."
        ),
    )
    options = parser.parse_args()
    home = check_login()
    if options.live:
        attempt(home, options.scene)
