"""Camera laptop console. Only the task terminal can start physical movement."""

import json
import secrets
import select
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone

from benchmarks import ask
from gait import DESCRIPTIONS
from gait_report import Monitor
from live_launcher import dashboard
from mcp_link import SOURCES
from results import save
from vision import ROOT, check


def retire(server):
    time.sleep(6)
    server.shutdown()
    server.server_close()


def monitor(feed):
    check(feed and feed.source in SOURCES, "Open the live head feed first")
    feed.capture()
    bridge = feed.directory
    marker = bridge / "routes-monitor.json"
    info = dict(session=feed.session, id=secrets.token_hex(16))
    save(marker, info)
    print("Recording enabled for operator courses. Choose routes after check on the task panel.")
    print("Enter here requests abort and closes this monitor. Keep the independent stop available.")
    current = None
    try:
        while True:
            marker.touch(exist_ok=True)
            feed.capture()
            if select.select([sys.stdin], [], [], 0.08)[0]:
                sys.stdin.readline()
                return
            path = bridge / "routes-request.json"
            if not path.is_file():
                continue
            req = json.loads(path.read_bytes())
            if req["monitor"] != info or req["run"] == current:
                continue
            from mcp_link import handle

            current = handle(req["run"])
            folder = ROOT / "runs/routes" / current
            meta = json.loads((folder / "trial.json").read_bytes())
            if meta["status"] != "running":
                continue
            check(
                meta["session"] == feed.session
                and meta["mode"] == "real"
                and meta["course"] in DESCRIPTIONS,
                "Wrong route request",
            )
            episode = Monitor(folder, "real")
            feed.tape = episode.tape
            server = None
            status = "Interrupted"
            try:
                server, _ = dashboard(episode)
                # Operator checks this heartbeat both before and during motion.
                pulse = folder / "recording"
                deadline = time.monotonic() + 90
                while True:
                    feed.capture()
                    marker.touch()
                    pulse.touch()
                    meta = json.loads((folder / "trial.json").read_bytes())
                    if meta["status"] != "running":
                        status = meta["status"]
                        break
                    check(time.monotonic() < deadline, "Course deadline")
                    if select.select([sys.stdin], [], [], 0.08)[0]:
                        sys.stdin.readline()
                        return
            finally:
                if status == "Interrupted":
                    episode.stop()
                    until = time.monotonic() + 2.0
                    while time.monotonic() < until:
                        if json.loads((folder / "trial.json").read_bytes())["status"] != "running":
                            break
                        time.sleep(0.05)
                feed.tape = None
                episode.finish(status)
                print("Recorded", folder / "replay.html")
                if server:
                    threading.Thread(target=retire, args=(server,), daemon=True).start()
    finally:
        marker.unlink(missing_ok=True)


def menu(feed):
    print("One operator-supervised course at a time. No Codex login, target marker or upload.")
    for title in DESCRIPTIONS.values():
        print(" •", title)
    key = ask(
        "1 Run isolated physics suite   2 Monitor physical trials   3 Review runs", ("1", "2", "3")
    )
    if key == "1":
        import os

        import laptop

        if os.getenv("G1_NATIVE_TREE"):
            from pathlib import Path

            from native_check import courses

            courses(Path(os.environ["G1_NATIVE_TREE"]))
            return
        tree, image = laptop.prepared()
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        folder = ROOT / "runs/route-sim" / name
        folder.mkdir(parents=True)
        print("Simulation reports", folder, flush=True)
        cmd = laptop.docker(
            tree, image, "courses", ["/kit/gait_sim.py", "--output", "/kit/runs/virtual/" + name]
        )
        subprocess.run(cmd, check=True)
        print("Choose b then 3 to replay.")
    elif key == "2":
        ask(
            "With lab permission type record to store head images and tracking locally", ("record",)
        )
        monitor(feed)
    else:
        files = sorted(
            [
                *(ROOT / "runs/routes").glob("*/replay.html"),
                *(ROOT / "runs/route-sim").glob("*/*/replay.html"),
            ],
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
        check(files, "No saved courses in this copy")
        for i, f in enumerate(files, 1):
            data = json.loads((f.parent / "trial.json").read_text())
            print(i, data["mode"], data["course"], data["status"], f.parent)
        choice = ask("Select replay", [str(n + 1) for n in range(len(files))])
        page = files[int(choice) - 1]
        print(page)
        webbrowser.open(page.as_uri())
