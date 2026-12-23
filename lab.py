"""Local G1 lab console. The HTTP process never connects to ROS or starts a trial."""

import argparse
import csv
import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import field
from course import CASES, RATE, reference
from results import save, tracking

BASE = Path(__file__).resolve().parent
RUNS = BASE / "runs"
CONFIG = RUNS / ".lab"
MODES = ("demo", "sim", "real")
LOCAL = "127.0.0.1"
ID = r"[0-9a-f]{20}"
TOPIC = r"/[a-zA-Z_][a-zA-Z_0-9]*(?:/[a-zA-Z_][a-zA-Z_0-9]*)*"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def exclusive(name):
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CONFIG / name).open("a+") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError("A lab " + name + " is already active here.") from e
        yield stream


def validate(data):
    if not isinstance(data, dict) or set(data) != {
        "mode",
        "case",
        "head",
        "title",
        "description",
    }:
        raise ValueError("Supply all five setup fields.")
    if any(type(v) is not str for v in data.values()):
        raise ValueError("Invalid setup value.")
    if data["mode"] not in MODES or data["case"] not in CASES:
        raise ValueError("Unknown mode or benchmark.")
    if (
        len(data["head"]) > 180
        or not re.fullmatch(TOPIC, data["head"])
        or any(k in data["head"].lower() for k in ("wrist", "gripper", "hand_cam"))
    ):
        raise ValueError("Use an absolute ROS topic for the head RGB camera.")
    title, description = data["title"].strip(), data["description"].strip()
    if (
        len(title) > 80
        or len(description) > 1200
        or "\n" in title
        or any(not (v.isprintable() or v == "\n") for v in title + description)
    ):
        raise ValueError(
            "Use plain text, up to 80 characters for the name and 1200 for notes."
        )
    return dict(data, title=title or CASES[data["case"]].title, description=description)


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:20]


def create_plan(data):
    setup = validate(data)
    plan = dict(
        setup=setup,
        reference=vars(CASES[setup["case"]]),
        created=datetime.now(timezone.utc).isoformat(),
        version=1,
    )
    key = digest(plan)
    folder = CONFIG / "plans"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / (key + ".json")).open("x", encoding="utf-8") as f:
        json.dump(plan, f, indent=2)
    # Only a fixed script path, enumerated choices and an opaque ID enter the shell.
    cmd = shlex.join(
        ["python3", str(BASE / "lab.py"), "run", setup["mode"], setup["case"], key]
    )
    return {"id": key, "command": cmd}


def resolve_plan(key, mode, case):
    if not re.fullmatch(ID, key):
        raise ValueError("Invalid setup ID.")
    plan = read(CONFIG / "plans" / (key + ".json"))
    if digest(plan) != key or plan.get("version") != 1:
        raise ValueError("Saved setup changed. Generate a fresh command.")
    setup = validate(plan["setup"])
    if (mode, case) != (setup["mode"], setup["case"]) or plan["reference"] != vars(
        CASES[case]
    ):
        raise ValueError(
            "Mode, benchmark or reference changed. Generate a fresh command."
        )
    return setup


def url_for(service):
    return f"http://{LOCAL}:{service['port']}/{service['token']}/"


def show(url, enabled):
    print("Open", url, flush=True)
    if not enabled:
        return
    if sys.platform.startswith("linux"):
        # Do not give a text browser access to the operator's terminal on a headless host.
        if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            return
        opener = shutil.which("xdg-open")
        if opener:
            try:
                subprocess.Popen(
                    [opener, url],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return
            except OSError:
                pass
    Thread(target=webbrowser.open_new_tab, args=(url,), daemon=True).start()


def get_service():
    try:
        service = read(CONFIG / "server.json")
        if (
            not re.fullmatch("[0-9a-f]{32}", service["token"])
            or not 0 < int(service["port"]) < 65536
        ):
            raise ValueError()
        conn = http.client.HTTPConnection(LOCAL, int(service["port"]), timeout=2)
        try:
            conn.request("GET", "/" + service["token"] + "/ping")
            response = conn.getresponse()
            if response.status != 200 or response.read(16) != b"g1-lab":
                raise ValueError()
        finally:
            conn.close()
        return service
    except (OSError, KeyError, TypeError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError(
            "Start python3 lab.py in the first terminal and leave it running."
        ) from exc


def synthetic(c, folder, meta, *, clock=time.monotonic, sleep=time.sleep):
    """Wall-clock demo for the UI. No ROS imports, camera, hardware or simulated physics."""
    meta["stage"] = "running"
    save(folder / "trial.json", meta)
    rows = []
    start = clock()
    with (folder / "samples.csv").open("x", newline="") as f:
        for i in range(math.ceil(c.duration * RATE) + 1):
            t = i / RATE
            sleep(max(0, start + t - clock()))
            target = reference(c, t)
            delayed = reference(c, max(0, t - 0.1))
            # Deterministic fixture with mild lag and yaw wraparound.
            yaw = 178 + delayed.yaw_deg * 0.955 + 0.6 * math.sin(t * 2.15)
            tilt = (
                1.2 + 0.4 * math.sin(t * 3.1) + delayed.vx * (19 + 8 * math.cos(t * 10))
            )
            angle = -15 + 0.93 * delayed.delta_deg + 0.1 * math.sin(t * 5)
            row = field.table_row(c, t, math.remainder(yaw, 360), tilt, angle)
            row.update(phase=target.phase, goal_sent=0)
            if not rows:
                out = csv.DictWriter(f, fieldnames=list(row))
                out.writeheader()
            out.writerow(row)
            if i % 5 == 0:
                f.flush()
            rows.append({k: row[k] for k in ("t", "yaw", "tilt", "angle")})
    meta.update(status="complete", stats=tracking(c, rows))
    save(folder / "trial.json", meta)


def run(args):
    setup = resolve_plan(args.id, args.mode, args.case)
    service = get_service()
    with exclusive("trial") as lock:
        c = CASES[args.case]
        mode = setup["mode"]
        print(f"{mode.upper()} / {c.title} / {setup['title']}\n{setup['description']}")
        if mode != "demo":
            print("Head RGB", setup["head"])
        folder, meta = field.folder_for(
            RUNS, c, "synthetic" if mode == "demo" else mode
        )
        meta.update(operation="run", setup=setup, plan_id=args.id, stage="opening")
        try:
            lock.seek(0)
            lock.truncate()
            lock.write(folder.name)
            lock.flush()
            save(folder / "trial.json", meta)
            show(
                url_for(service) + "live/" + folder.name,
                service["browser"] and not args.no_browser,
            )
            if mode == "demo":
                print(
                    "Synthetic demo. Ctrl-C interrupts. No robot connection.",
                    flush=True,
                )
                synthetic(c, folder, meta)
                print(json.dumps(meta["stats"], indent=2))
            else:
                options = SimpleNamespace(
                    mode=mode, case=c.name, command="run", head=setup["head"], root=RUNS
                )
                field.live(options, (folder, meta))
        except (Exception, KeyboardInterrupt) as exc:
            if meta["status"] == "incomplete":
                meta.update(status="aborted", reason=str(exc) or type(exc).__name__)
                save(folder / "trial.json", meta)
            raise


def serve(port, browser):
    from lab_http import Server

    with exclusive("server"):
        with Server((LOCAL, port)) as httpd:
            service = dict(
                port=httpd.server_port, token=secrets.token_hex(16), browser=browser
            )
            httpd.token = service["token"]
            save(CONFIG / "server.json", service)
            print(
                "G1 Motion Lab  |  Local setup and monitoring. Keep this terminal open."
            )
            show(url_for(service), browser)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                (CONFIG / "server.json").unlink(missing_ok=True)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Loopback port, 0 selects an available port",
    )
    p.add_argument(
        "--no-browser",
        action="store_true",
        help="Print URLs only, including new monitors",
    )
    launch = p.add_subparsers(dest="command").add_parser(
        "run", help="Use the exact command from the console"
    )
    launch.add_argument("mode", choices=MODES)
    launch.add_argument("case", choices=CASES)
    launch.add_argument("id")
    launch.add_argument("--no-browser", action="store_true", default=argparse.SUPPRESS)
    args = p.parse_args()

    def abort(*_):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, abort)
    if args.command == "run":
        run(args)
    else:
        serve(args.port, not args.no_browser)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("Stopped. " + (str(exc) or type(exc).__name__))
