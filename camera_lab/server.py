"""Local G1 perception console. No motion, command entry or external web assets."""

import argparse
import contextlib
import hashlib
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
import benchmarks
import g1
import lite
import mcp_agent
import mcp_runtime
import station
import vision
from camera import Camera
from participant import configure_participant, participant_ready
from results import save
from vision import check

HERE = Path(__file__).resolve().parent
TRACKING = HERE.parent / "tracking_lab"
sys.path.insert(0, str(TRACKING))

PLAN = [
    *[("position", label) for label in benchmarks.POSITIONS],
    ("placement", "ON"),
    ("placement", "OFF"),
    ("placement", "OFF"),
    ("placement", "ABSENT"),
    ("mcp", None),
]
RUNS = vision.ROOT / "runs"
ROOT = RUNS / "camera-lab"


def inspect_live(feed, folder):
    python = mcp_runtime.runtime(lambda _: False)
    cmd = mcp_agent.command("codex", python, feed, folder, None, "inspect")
    # Use the kit's exact inspection prompt and tools, but never publish RGB
    # into the task controller's bridge.
    key = "mcp_servers.unitree-g1-lab.args="
    index = next(i for i, arg in enumerate(cmd) if arg.startswith(key))
    args = json.loads(cmd[index][len(key) :])
    args[args.index(str(mcp_runtime.SERVER))] = str(HERE / "inspect_mcp.py")
    cmd[index] = key + json.dumps(args)
    done = threading.Event()
    with contextlib.ExitStack() as cleanup:
        view = folder / "view"
        view.mkdir(mode=0o700)
        cleanup.callback(view.rmdir)
        cleanup.callback((view / "head.bin").unlink, missing_ok=True)

        def publish():
            last = 0
            while not done.wait(0.035):
                frame = feed.frame
                if feed.error or not frame:
                    break
                info, data = frame
                if info["seq"] != last:
                    vision.atomic(view / "head.bin", json.dumps(info).encode() + b"\n" + data)
                    last = info["seq"]

        worker = threading.Thread(target=publish, daemon=True)
        worker.start()
        try:
            code = mcp_agent.launch(cmd, feed, folder)
        finally:
            done.set()
            worker.join()

    mcp_agent.receipt(folder, False)
    images = [
        e["images"]["head"] for e in mcp_agent.events(folder) if e.get("images", {}).get("head")
    ]
    check(
        len(images) == 1 and re.fullmatch("[0-9a-f]{64}", images[0]), "Missing single-frame audit."
    )
    data = benchmarks.file_photo(folder / (images[0] + ".jpg"))
    check(hashlib.sha256(data).hexdigest() == images[0], "MCP frame changed.")
    report = folder / "report.txt"
    check(code == 0 and report.is_file() and report.read_text().strip(), "MCP report incomplete.")
    return data, report.read_text().strip()[:3000]


class Lab:
    def __init__(self, camera, root=ROOT):
        self.camera = camera
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.busy = None
        self.job = None
        self.problem = ""
        self.login = False
        self.records = {}
        self.tracker = None
        for p in sorted(root.glob("*/result.json")):
            row = json.loads(p.read_text())
            if row["status"] == "running":
                row.update(status="failed", error="Interrupted. Preserved for review.")
                save(p, row)
            self.records[p.parent.name] = row
        self.revision = (
            subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True
            ).stdout.strip()
            or "unknown"
        )

    def tracking(self):
        with self.lock:
            if self.tracker is None:
                from dashboard import Tracker

                self.tracker = Tracker(self.camera, self.revision)
            return self.tracker

    def state(self):
        cam = self.camera
        cam.seen = time.monotonic()
        feed = cam.feed
        sync = False
        fresh = False
        skew = None
        if feed and cam.status in ("ssh", "replay") and not cam.stop.is_set():
            try:
                meta, _ = feed.capture()
                fresh = True
                if cam.status == "ssh":
                    skew = round(meta["stamp"] / 1e9 - time.time(), 2)
                    station.validate_frame(meta, "real", feed.session)
                    sync = True
            except RuntimeError:
                pass
        with self.lock:
            return dict(
                camera=cam.status,
                message=cam.message,
                fresh=fresh,
                sync=sync,
                offset=skew,
                frame=feed.count if feed else 0,
                seconds=max(0, int(cam.deadline - time.monotonic())) if cam.deadline else None,
                login=self.login,
                busy=self.busy,
                problem=self.problem,
                records=[r.copy() for r in self.records.values()][::-1],
            )

    def write(self, row):
        with self.lock:
            save(self.root / row["id"] / "result.json", row)
            self.records[row["id"]] = row.copy()

    def new(self, n):
        kind, expected = PLAN[n]
        uid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + secrets.token_hex(4)
        (self.root / uid).mkdir(mode=0o700)
        return dict(
            id=uid,
            trial=n,
            kind=kind,
            expected=expected,
            status="running",
            created=time.time(),
            revision=self.revision,
            source="ssh",
            image=False,
        )

    def image(self, uid):
        check(uid in self.records and self.records[uid]["image"], "No saved image.")
        data = benchmarks.file_photo(self.root / uid / "head.jpg")
        check(hashlib.sha256(data).hexdigest() == self.records[uid]["sha256"], "Image changed.")
        return data

    def store_photo(self, row, data):
        (self.root / row["id"] / "head.jpg").write_bytes(vision.jpeg(data))
        row.update(image=True, sha256=hashlib.sha256(data).hexdigest())

    def live(self):
        check(
            self.camera.status == "ssh" and not self.camera.stop.is_set() and self.camera.feed,
            "Connect the live G1 camera first. Practice never counts.",
        )
        return self.camera.feed

    def background(self, name, fn):
        self.busy, self.problem = name, ""

        def job():
            try:
                fn()
            except Exception as exc:
                self.problem = (
                    str(exc)
                    if isinstance(exc, RuntimeError)
                    else "Operation failed. Check the terminal."
                )
            finally:
                with self.lock:
                    self.busy = None

        self.job = threading.Thread(target=job, daemon=True)
        self.job.start()

    def signin(self):
        self.login = participant_ready()
        if self.login:
            return
        subprocess.run(
            [
                "gnome-terminal",
                "--wait",
                "--title=Vision Lab · Codex sign-in",
                "--",
                "env",
                "-u",
                "OPENAI_API_KEY",
                "-u",
                "CODEX_API_KEY",
                "CODEX_HOME=" + os.environ["CODEX_HOME"],
                "PATH=" + os.environ["PATH"],
                "codex",
                "login",
            ],
            timeout=300,
            check=True,
        )
        self.login = participant_ready()
        check(
            self.login, "Sign-in did not finish. Close the sign-in terminal after authentication."
        )

    def assess(self, row, feed=None):
        start = time.monotonic()
        try:
            if feed:
                folder = RUNS / "mcp" / row["audit"]
                folder.mkdir(parents=True, mode=0o700)
                data, report = inspect_live(feed, folder)
                self.store_photo(row, data)
                row.update(report=report)
            else:
                data = self.image(row["id"])
                if row["kind"] == "position":
                    result = benchmarks.assess(data, "Codex", row["expected"])
                else:
                    result = vision.classify(data, instruction=lite.PLACEMENT, labels=lite.LABELS)
                row.update(answer=result, correct=result["label"] == row["expected"])
            row["status"] = "complete"
        except Exception as exc:
            self.login = participant_ready()
            row.update(
                status="failed",
                error=str(exc)
                if isinstance(exc, RuntimeError)
                else "Analysis failed. Check participant access, network and camera.",
            )
            if not feed:
                row["correct"] = False
        finally:
            row["elapsed"] = round(time.monotonic() - start, 2)
            self.write(row)

    def action(self, req):
        with self.lock:
            action = req.get("action")
            if action == "close":
                self.camera.close()
                return {}
            check(not self.busy, "Wait for the current operation to finish.")
            self.problem = ""
            if action in ("ssh", "replay"):
                check(action == "replay" or req.get("permission") is True, "Confirm camera access.")
                self.camera.start(action)
                return {}
            if action == "login":
                self.background("login", self.signin)
                return {}
            n = req.get("trial")
            check(type(n) is int and 0 <= n < len(PLAN), "Select a trial.")
            check(req.get("permission") is True, "Permission required.")
            if action in ("capture", "score", "inspect"):
                check(self.login, "Connect your existing Codex account first.")
            if action in ("save", "capture") and n < 9:
                feed = self.live()
                meta, data = feed.capture()
                check(
                    all(
                        r.get("frame") != [feed.session, meta["seq"]] for r in self.records.values()
                    ),
                    "Wait for a new frame.",
                )
                row = self.new(n)
                row.update(frame=[feed.session, meta["seq"]], camera_ns=meta["stamp"])
                self.store_photo(row, data)
                if n < 5:
                    row["baseline"] = benchmarks.assess(data, "local color", row["expected"])
                row["status"] = "recorded"
                self.write(row)
                if action == "save":
                    return {"id": row["id"]}
                feed = None
            elif action == "inspect":
                check(n == 9, "Select the MCP trial.")
                feed = self.live()
                station.validate_frame(feed.capture()[0], "real", feed.session)
                check(
                    self.camera.deadline - time.monotonic() > 60,
                    "Reconnect for a full minute of camera time.",
                )
                row = self.new(n)
                row.update(audit=secrets.token_hex(16))
            elif action == "score":
                feed = None
                row = self.records.get(req.get("id"), {}).copy()
                check(
                    row.get("trial") == n and n < 9 and row["status"] == "recorded",
                    "Choose an unscored saved image.",
                )
            else:
                raise RuntimeError("Unknown operation.")
            row.update(status="running", analysis_revision=self.revision)
            self.write(row)
            self.background(row["id"], lambda: self.assess(row, feed))
            return {"id": row["id"]}


def serve(lab, port):
    base = "/" + secrets.token_urlsafe(24) + "/"
    static = {
        "": ("index.html", "text/html; charset=utf-8"),
        "app.js": ("app.js", "text/javascript"),
        "lab.css": ("lab.css", "text/css"),
        "tracking": (TRACKING / "index.html", "text/html; charset=utf-8"),
        "tracking.js": (TRACKING / "tracking.js", "text/javascript"),
        "tracking.css": (TRACKING / "tracking.css", "text/css"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, data, mime="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            for k, v in {
                "Content-Type": mime,
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
            }.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def route(self):
            return (
                self.path.split("?")[0][len(base) :]
                if self.headers.get("Host") == host and self.path.startswith(base)
                else None
            )

        def do_GET(self):
            path = self.route()
            if path in static:
                filename, mime = static[path]
                if (HERE / filename).is_file():
                    return self.reply(200, (HERE / filename).read_bytes(), mime)
                return self.reply(404, {})
            if path == "state":
                return self.reply(200, lab.state())
            try:
                if path and path.startswith("track/"):
                    data, mime = lab.tracking().read(path[6:])
                    return self.reply(200, data, mime)
                if path == "frame" and lab.camera.feed:
                    return self.reply(200, lab.camera.feed.capture()[1], "image/jpeg")
                if path and path.startswith("photo/"):
                    return self.reply(200, lab.image(path[6:]), "image/jpeg")
            except (RuntimeError, OSError, AttributeError, ImportError, ValueError):
                pass
            self.reply(404, {})

        def do_POST(self):
            if (
                self.route() not in ("action", "track")
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.reply(403, {})
            try:
                size = int(self.headers.get("Content-Length", 0))
                check(0 < size <= 2048, "Invalid request length.")
                req = json.loads(self.rfile.read(size))
                check(isinstance(req, dict), "Invalid request.")
                self.reply(
                    200, lab.tracking().action(req) if self.route() == "track" else lab.action(req)
                )
            except (ValueError, TypeError, RuntimeError, OSError) as exc:
                self.reply(
                    400,
                    {
                        "error": str(exc)
                        if isinstance(exc, RuntimeError)
                        else "Check local storage and connection."
                    },
                )

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = "127.0.0.1:" + str(server.server_port)
    return server, "http://" + host + base


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", help="Lab-confirmed SSH user@IPv4 address")
    parser.add_argument("--interface", default="enp6s0")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument(
        "--open", action="store_true", help="Open this private dashboard on the desktop"
    )
    args = parser.parse_args()
    if args.host:
        check(re.fullmatch(r"[a-z_][a-z0-9_-]*@[0-9.]+", args.host), "Expected user@IPv4.")
    os.umask(0o077)
    with g1.exclusive("camera-lab"):
        configure_participant()
        lab = Lab(Camera(args.host, args.interface))
        lab.login = participant_ready()
        server, url = serve(lab, args.port)
        print(url, flush=True)
        print(
            "G1 Vision Lab is running. Disconnect the camera before closing. Ctrl+C exits.",
            flush=True,
        )
        vision.atomic(ROOT / "dashboard.url", url.encode())
        if args.open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        signal.signal(signal.SIGHUP, signal.default_int_handler)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            if lab.tracker:
                lab.tracker.close()
            lab.camera.close()
            if lab.camera.worker:
                lab.camera.worker.join(15)
            if lab.job and lab.job.is_alive():
                print("Finishing the pending participant request…", flush=True)
                lab.job.join()
            (ROOT / "dashboard.url").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
