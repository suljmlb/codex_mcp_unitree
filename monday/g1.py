#!/usr/bin/env python3
"""G1 head camera, read-only checks and separate operator-controlled WBC client."""

import argparse
import contextlib
import fcntl
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from importlib.util import find_spec
from pathlib import Path

from vision import BRIDGE, LABELS, ROOT, Feed, check, select_feed, snapshot

RUNS = ROOT / "runs"


@contextlib.contextmanager
def exclusive(name):
    BRIDGE.mkdir(parents=True, exist_ok=True)
    with (BRIDGE / (name + ".lock")).open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another " + name + " session is open here") from None
        yield


def doctor():
    print(
        platform.system(), platform.machine(), "• Python", platform.python_version(), sys.executable
    )
    print("Network adapters", ", ".join(k for _, k in socket.if_nameindex()))
    print("Camera via SSH needs only ssh on this computer. Other checks depend on the chosen test.")
    for name in ("ssh", "codex", "ros2", "docker", "nvidia-smi", "git", "git-lfs"):
        print("  ", name, shutil.which(name) or "missing")
    if shutil.which("codex"):
        for params in (["--version"], ["login", "status"]):
            try:
                p = subprocess.run(["codex"] + params, capture_output=True, timeout=8, text=True)
                print(
                    "  ",
                    p.stdout.strip()
                    if len(params) == 1
                    else ("Codex signed in" if p.returncode == 0 else "Run codex login"),
                )
            except (OSError, subprocess.TimeoutExpired):
                print("  Codex status unavailable")
    for name in (
        "cv2",
        "pyrealsense2",
        "teleimager",
        "unitree_sdk2py",
        "rclpy",
        "decoupled_wbc",
        "onnxruntime",
    ):
        print("  ", name, "found" if find_spec(name) else "missing")
    for p in sorted(Path("/sys/class/video4linux").glob("video*/name")):
        print("  ", p.parent.name, p.read_text().strip())
    print(
        "Saved-frame demo available"
        if len(list((ROOT / "frames").glob("*.jpg"))) == 6
        else "Missing replay files"
    )


@contextlib.contextmanager
def camera_session(args, *, scratch=None):
    from preview import serve

    stop = threading.Event()
    name, frames = select_feed(args, stop)
    bridge = BRIDGE if scratch is None else scratch
    feed = Feed(name, bridge, publish=scratch is None)
    feed.menu = getattr(args, "menu", False)
    root = (RUNS if scratch is None else scratch) / "photos" / feed.session
    root.mkdir(parents=True)
    worker = threading.Thread(target=feed.run, args=(frames, stop), daemon=True)
    server = None
    link = bridge / "choice.json"
    head = bridge / "head.bin"
    for path in (head, link, bridge / "choice.jpg", bridge / "task.json", bridge / "task.jpg"):
        path.unlink(missing_ok=True)
    print("Source", name, "• Camera process has no robot command publisher.")
    if scratch is None:
        print("Photos", root)
    print("Connecting…", flush=True)
    worker.start()
    try:
        until = time.monotonic() + 35
        while feed.frame is None:
            check(not feed.error, feed.error)
            check(
                time.monotonic() < until,
                "No head image within 35 seconds. Check camera access and source.",
            )
            time.sleep(0.05)
        feed.capture()
        feed.status = "Camera connected. Choose a frame in the terminal."
        if not args.terminal_only and not args.once:
            try:
                server, _ = serve(feed, args.codex, not args.no_browser)
            except OSError as error:
                print("Preview unavailable.", error, "Camera still connected. Enter saves locally.")
        yield feed, root
    finally:
        stop.set()
        link.unlink(missing_ok=True)
        worker.join(timeout=3)
        head.unlink(missing_ok=True)
        (bridge / "choice.jpg").unlink(missing_ok=True)
        (bridge / "task.json").unlink(missing_ok=True)
        (bridge / "task.jpg").unlink(missing_ok=True)
        if server:
            server.shutdown()
            server.server_close()


def camera(args):
    with camera_session(args) as (feed, root):
        if args.once:
            snapshot(feed, root)
            print(feed.status)
            return
        if args.codex:
            print(
                "c + Enter sends ONE photo to Codex. Optional: c left, c right, c absent or c uncertain for a scored trial."
            )
        right = total = 0
        while True:
            key = (
                input("Enter saves • " + ("c asks Codex • " if args.codex else "") + "q quits > ")
                .strip()
                .lower()
                .split()
            )
            if key == ["q"]:
                return
            check(not feed.error, feed.error)
            ask = bool(key)
            expected = key[1].upper() if len(key) == 2 else None
            if ask and (
                not args.codex
                or key[0] != "c"
                or len(key) > 2
                or (expected and expected not in LABELS)
            ):
                print("Unknown option. No request made.")
                continue
            if expected:
                total += 1
            try:
                snapshot(feed, root, ask, expected=expected)
            except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
                feed.status = "No proposal. " + str(exc)
                print(feed.status)
                if expected:
                    print(f"Correct {right}/{total} attempts including failures")
                continue
            if ask:
                result = feed.result
                print(result["label"], result["cue"], result["age_s"], "s")
                if expected:
                    right += int(result["correct"])
                    print(f"Correct {right}/{total} attempts including failures")
            print(feed.status)


def main(argv=None):
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd")
    menu = sub.add_parser("menu", help="Choose the lab setup and benchmark interactively (default)")
    menu.add_argument(
        "--no-browser",
        action="store_true",
        help="Show the local preview address without opening a browser",
    )
    menu.add_argument("--terminal-only", action="store_true", help="Skip preview server")
    sub.add_parser("doctor", help="List local tools without connecting to the robot")
    for cmd in ["demo", "camera"]:
        cam = sub.add_parser(cmd, help="Replay recorded RGB" if cmd == "demo" else "Read head RGB")
        if cmd == "camera":
            group = cam.add_mutually_exclusive_group()
            group.add_argument("--ssh", metavar="USER@HOST")
            group.add_argument("--tele", metavar="HOST", help="TeleImager head server")
            group.add_argument("--ros", metavar="TOPIC", help="Raw ROS 2 head color image")
            group.add_argument("--compressed", metavar="TOPIC", help="ROS 2 head color JPEG")
            cam.add_argument(
                "--device", default="auto", help="Local or SSH device: auto, rs, or video number"
            )
            cam.add_argument("--port", type=int, default=55555, help="TeleImager color port")
        cam.add_argument(
            "--codex", action="store_true", help="Allow manual one-photo Codex requests"
        )
        vis = cam.add_mutually_exclusive_group()
        vis.add_argument(
            "--no-browser", action="store_true", help="Print the local preview URL only"
        )
        vis.add_argument(
            "--terminal-only", action="store_true", help="Do not run the preview server"
        )
        vis.add_argument("--once", action="store_true", help="Save one photo locally, then exit")
    probe = sub.add_parser("probe", help="Receive Unitree state only")
    probe.add_argument("--interface", required=True)
    probe.add_argument("--report-dir", type=Path, default=RUNS, help="Store the passive check here")
    probe.add_argument(
        "--body-only", action="store_true", help="Only listen for body data. No hands required."
    )
    st = sub.add_parser("station", help="Attach to an existing NVIDIA controller")
    st.add_argument("--mode", choices=["sim", "real"], required=True)
    st.add_argument(
        "--allow-motion", action="store_true", help="Permit individually confirmed trials"
    )
    args = p.parse_args(argv)
    if not args.cmd:
        args = p.parse_args(["menu"])
    if args.cmd == "menu":
        from launcher import run

        return run(args, RUNS, exclusive, camera_session)
    if args.cmd == "doctor":
        doctor()
    elif args.cmd == "probe":
        from probe import probe

        args.report_dir.mkdir(exist_ok=True)
        probe(
            args.interface,
            args.report_dir / ("probe-" + secrets.token_hex(5) + ".json"),
            body_only=args.body_only,
        )
    elif args.cmd == "station":
        from station import station

        with exclusive("station"):
            station(args, RUNS / "trials")
    else:
        with exclusive("camera"):
            camera(args)


if __name__ == "__main__":

    def interrupt(*_):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except (KeyboardInterrupt, EOFError, Exception) as exc:
        print("Stopped.", str(exc) or type(exc).__name__, file=sys.stderr)
        sys.exit(1)
