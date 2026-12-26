"""Isolated Dex3 simulations. Only --pilot and --live send sensor data to Codex."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import socket
import subprocess
from datetime import datetime
from pathlib import Path

from actor import ROOT
from trial import SECONDS, attempt, check_login

from unitree_g1_mcp import grasp
from unitree_g1_mcp.contracts import CAMERAS, HEAD_ONLY
from unitree_g1_mcp.dex3_study import instructions
from unitree_g1_mcp.hand import CONDITIONS, JOINTS

MODEL = "gpt-6.3-astra"
EFFORT = "high"
SEEDS = (3201607, 9287312, 6941006, 5703487, 1158017)
PILOT = (41922031, "illustrated")
GRASP_PILOT = (519101, "illustrated")
GRASP_SEEDS = (519102, 519103, 519104, 519105, 519106)
CLI = Path(
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
)


def schedule(seeds=SEEDS):
    """Counterbalance order. Each condition occupies each ordinal position once."""
    return [(seed, c) for i, seed in enumerate(seeds) for c in (*CONDITIONS[i:], *CONDITIONS[:i])]


def preflight():
    # The ChatGPT bundle's shell wrapper cannot run in the restricted actor.
    installed = shutil.which("codex")
    wrapper = CLI.parents[3] / "bin" / "codex"
    if CLI.is_file() and (not installed or Path(installed).resolve() == wrapper.resolve()):
        os.environ["PATH"] = str(CLI.parent) + os.pathsep + os.environ["PATH"]
    if not shutil.which("codex"):
        raise SystemExit("Codex CLI unavailable")
    problems = []
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
    except OSError as exc:
        problems.append(f"Simulator socket unavailable ({exc})")
    try:
        home = check_login()
    except (OSError, subprocess.CalledProcessError) as exc:
        problems.append(f"Isolated CLI login check could not complete ({type(exc).__name__})")
    if problems:
        raise SystemExit("\n".join(problems + ["No trial started."]))
    return home


def run_one(home, seed, condition, *, pilot=False, grasp_only=False, whole_body=False):
    scene = "grasp" if grasp_only else "bottle"
    folder, status, fields = attempt(
        home,
        scene,
        model=MODEL,
        reasoning_effort=EFFORT,
        condition=condition,
        seed=seed,
        show_observer=pilot,
        whole_body=whole_body,
    )
    meta = json.loads((folder / "private.json").read_text())
    if (meta["seed"], meta["condition"], meta["scene"]) != (seed, condition, scene):
        raise RuntimeError("Simulator setup mismatch")
    if bool(meta.get("whole_body")) != whole_body or (
        whole_body and meta.get("cameras") != list(HEAD_ONLY)
    ):
        raise RuntimeError("Whole-body mode mismatch")
    final = json.loads((folder / "exit.json").read_text())
    metrics = json.loads((folder / "metrics.json").read_text())
    verified = (
        fields.get("model") == MODEL
        and fields.get("reasoning effort", fields.get("reasoning")) == EFFORT
    )
    summary = dict(
        seed=seed,
        condition=condition,
        run=folder.name,
        cli_status=status,
        settings_verified=verified,
        motions=final["sequence"] - int(final["declared"]),
        declared=final["declared"],
        fallen=final["fallen"],
        fault=final["fault"],
        recording=final["recording"],
        **metrics,
    )
    if grasp_only:
        summary.pop("declared")
    return summary


def pilot_checks(row, logs, *, whole_body=False):
    """Check only this pilot's private transcript after the isolated process exits."""
    expected, pictures = instructions(PILOT[1])
    hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in pictures.items()}
    checks = dict(
        model_settings=row["settings_verified"],
        audit_matched=False,
        pose_examples=False,
        cameras_and_encoders=False,
        hand_commands_completed=0,
    )
    for log in logs:
        try:
            events = [json.loads(line) for line in log.read_text().splitlines()]
        except (OSError, ValueError):
            continue
        if (
            not events
            or events[-1].get("event") != "disconnect"
            or events[-1].get("run") != row["run"]
        ):
            continue
        checks["audit_matched"] = True
        for event in events:
            if event["event"] == "terminal":
                receipt = event["receipt"]
                if (
                    receipt["kind"] == "set_hand"
                    and receipt["execution"] == "completed"
                    and set(receipt.get("measured_deg", {})) == set(JOINTS)
                ):
                    checks["hand_commands_completed"] += 1
            if event["event"] != "response":
                continue
            data = event["data"]
            images = event.get("images", {})
            if data.get("source") == "hand_reference" and images == hashes:
                checks["pose_examples"] = data["hand"].get("poses_deg") == expected["poses_deg"]
            if data.get("source") == "live" and set(images) == set(
                HEAD_ONLY if whole_body else CAMERAS
            ):
                fingers = data.get("fingers_deg", {})
                if all(set(fingers.get(side, {})) == set(JOINTS) for side in ("left", "right")):
                    checks["cameras_and_encoders"] = True
        break
    recordings = ROOT / "runs" / row["run"] / "recordings"
    checks["recording_saved"] = row["recording"] == "saved" and any(
        movie.stat().st_size > 0 for movie in recordings.glob("*.mp4")
    )
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--grasp-only",
        action="store_true",
        help="Start with the open right hand aligned, then score one fixed lift and hold",
    )
    parser.add_argument(
        "--whole-body",
        action="store_true",
        help="Head RGB only, active balance during planner waits, no navigation.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--pilot",
        action="store_true",
        help="Run one illustrated Dex3 trial on a separate layout with the existing Codex account",
    )
    mode.add_argument(
        "--check", action="store_true", help="Only check the isolated CLI login and local socket"
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Run 25 simulator trials with the existing Codex account",
    )
    args = parser.parse_args()
    os.umask(0o077)
    home = preflight()
    if args.check:
        print("Local socket and isolated Codex login checks passed. No trial started.")
        return
    group = "pilot" if args.pilot else "live"
    if args.grasp_only:
        group = "grasp-" + group
        cases = [GRASP_PILOT] if args.pilot else schedule(GRASP_SEEDS)
    else:
        cases = [PILOT] if args.pilot else schedule()
    if args.whole_body:
        group = "standing-" + group
    folder = ROOT / "runs" / datetime.now().astimezone().strftime(f"dex3-{group}-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    protocol = dict(
        model=MODEL,
        effort=EFFORT,
        experience=False,
        captions=False,
        whole_body=args.whole_body,
        cameras=HEAD_ONLY if args.whole_body else CAMERAS,
        scene="grasp" if args.grasp_only else "bottle",
        motions=1 if args.grasp_only else 100,
        seconds=grasp.TRIAL_SECONDS if args.grasp_only else SECONDS,
        cases=cases,
    )
    if args.grasp_only:
        protocol.update(
            lift_request_cm=grasp.LIFT_CM,
            minimum_height_cm=grasp.MIN_HEIGHT_CM,
            hold_seconds=grasp.HOLD_SECONDS,
        )
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2))
    print(folder, flush=True)
    with (folder / "summary.csv").open("x") as output:
        for i, (seed, condition) in enumerate(cases, 1):
            print(f"{i}/{len(cases)} {condition}", flush=True)
            if args.grasp_only:
                print(
                    "Grasp only · active balance throughout deliberation."
                    if args.whole_body
                    else "Grasp only · the scene stays still until one right-hand target arrives.",
                    flush=True,
                )
            if args.pilot:
                audit = ROOT / "runs" / "audit"
                previous = set(audit.glob("*/events.jsonl"))
            options = {}
            if args.grasp_only:
                options["grasp_only"] = True
            if args.whole_body:
                options["whole_body"] = True
            row = run_one(home, seed, condition, pilot=args.pilot, **options)
            if i == 1:
                writer = csv.DictWriter(output, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)
            output.flush()
            if args.pilot:
                checks = pilot_checks(
                    row, set(audit.glob("*/events.jsonl")) - previous, whole_body=args.whole_body
                )
                (folder / "pilot-checks.json").write_text(json.dumps(checks, indent=2))
                print("Pilot checks", json.dumps(checks), flush=True)
                if args.grasp_only:
                    print("Episode folder", ROOT / "runs" / row["run"], flush=True)
                    if row["test_completed"]:
                        verdict = "PASS" if row["passed"] else "FAIL"
                        print(
                            f"Grasp test {verdict} · minimum lift {row['min_lift_cm']:.2f} cm · minimum fingers in contact {row['min_digits']} · hold window {row['hold_seconds']:.2f} s",
                            flush=True,
                        )
                    else:
                        print("Grasp test incomplete. No completed lift and hold.", flush=True)
                else:
                    print(
                        "Bottle task", "passed" if row["passed"] else "no passing Done", flush=True
                    )
                if not all(checks.values()):
                    print(
                        "Some pilot checks remain unconfirmed. Review the pilot before the batch."
                    )
            if row["cli_status"] == "cli_error" or row["fault"] or not row["settings_verified"]:
                raise SystemExit(
                    "Study interrupted. Review the last trial and CLI settings before continuing."
                )


if __name__ == "__main__":
    main()
