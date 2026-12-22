"""Developer-only, one bounded live model attempt in a new simulator."""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from actor import EXPERIENCE_PROMPT, PROMPT, ROOT, TASK, trial_command
from isolation import actor_profile, channel, denied_checks
from smoke import simulator

from unitree_g1_mcp.contracts import ACTION_NOTE_GUIDE
from unitree_g1_mcp.experience import Experience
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


def print_settings(raw):
    # Report only the CLI's model settings. Its diagnostics can contain private data.
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    if isinstance(raw, str):
        for line in raw.splitlines()[:40]:
            if re.fullmatch(
                r"(?:model|reasoning effort|reasoning): [a-zA-Z0-9._-]{1,64}", line.strip()
            ):
                print("CLI", line.strip(), flush=True)


def attempt(
    home, scene, *, experience=None, model=None, reasoning_effort="medium", action_notes=False
):
    limit = MOTION_LIMITS[scene]
    intro = PROMPT
    if experience is not None:
        if Experience.load(ROOT / "experiences", experience).clip.scene != scene:
            raise ValueError("Experience is for a different task")
        intro = EXPERIENCE_PROMPT
    prompt = (
        intro
        + TASK
        + f" You have at most {limit} simulated movement commands and {SECONDS} seconds."
        " Report observed progress, recovery attempts and any remaining uncertainty."
    )
    options = {"experience": experience}
    simulator_options = {"max_motions": limit, "scene": scene}
    if action_notes:
        options["action_notes"] = True
        simulator_options["record_timing"] = True
        prompt += (
            " For each movement, include action_note in the same tool call. Write one short "
            "public caption for the video viewer in plain English (160 characters maximum). "
            "Connect a specific visible cue or sensor reading to the immediate goal of the "
            f"move. {ACTION_NOTE_GUIDE} "
            "For example, 'HEAD shows the object right of the target. LEFT shows clearance. "
            "Shift left.' Use only your own observations. "
            "Express uncertainty if needed. No private reasoning or internal deliberation. "
            "Do not include notes on reads, stop or done."
        )
    with simulator(**simulator_options) as (port, viewer, folder):
        with channel(port, **options) as (workspace, env, prefix, args):
            env["CODEX_HOME"] = str(home)
            prefix[2] = account_profile(workspace, prefix[-1], home)
            denied_checks(prefix[2], port)
            cmd = trial_command(args)
            if model:
                cmd.extend(["--model", model])
            cmd.extend(
                ["--color", "never", "-c", "model_reasoning_effort=" + json.dumps(reasoning_effort)]
            )
            try:
                outcome = subprocess.run(
                    [*prefix, *cmd[1:], prompt],
                    cwd=workspace,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    timeout=SECONDS,
                    capture_output=True,
                    text=True,
                )
            except subprocess.TimeoutExpired as exc:
                print_settings(exc.stderr)
                print("Trial reached its time limit")
            else:
                print_settings(outcome.stderr)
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
    if action_notes and state["sequence"]:
        from record_notes import render

        print("Captioned video", render(folder))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", choices=tuple(MOTION_LIMITS), default="bottle")
    parser.add_argument(
        "--action-notes", action="store_true", help="Record a short agent caption per movement"
    )
    parser.add_argument(
        "--experience", help="Send a selected prior excerpt with RGB and sensor readings"
    )
    parser.add_argument("--model", help="Pin a Codex model for this run only")
    parser.add_argument(
        "--reasoning-effort", choices=("low", "medium", "high", "xhigh"), default="medium"
    )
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
        attempt(
            home,
            options.scene,
            experience=options.experience,
            model=options.model,
            reasoning_effort=options.reasoning_effort,
            action_notes=options.action_notes,
        )
