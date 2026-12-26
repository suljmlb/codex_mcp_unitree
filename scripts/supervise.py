"""Trusted operator entry point. Runs only in the original simulator environment."""

import argparse
import json
import os
import secrets
import select
import signal
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path

from dex3 import Dex3Deck, Dex3TrialDeck, StandingDeck, StandingPreview
from grasp_deck import BalancingGraspDeck, GraspDeck
from sensor_deck import SensorDeck
from skydive.server import WEB, handler

from unitree_g1_mcp import grasp
from unitree_g1_mcp.hand import CONDITIONS
from unitree_g1_mcp.tasks import TASKS

ROOT = Path(__file__).resolve().parents[1] / "runs"
MOTIONS = {"grip", "arm", "jog", "travel", "neutral", "done"}


def protected_handler(deck, port, key, viewer, max_motions=None):
    origin = f"http://127.0.0.1:{port}"
    three = Path(os.environ["G1_THREE"])
    files = {
        "/": (WEB / "index.html", "text/html; charset=utf-8"),
        "/style.css": (WEB / "style.css", "text/css"),
    }
    for file in [WEB / name for name in ("app.js", "pose.js", "reference.js", "episode.js")] + [
        three / "three.js",
        three / "three-core.js",
    ]:
        files["/" + file.name] = file, "text/javascript"
    dex3 = deck.hands == "dex3"
    preview = dex3 and not getattr(deck, "condition", None)
    allowed = {"arm", "jog", "travel", "hand", "done"} if dex3 else MOTIONS
    if deck.whole_body:
        allowed.discard("travel")
    if isinstance(deck, GraspDeck):
        allowed = {"hand"}
    if dex3:
        files["/"] = Path(__file__).with_name("dex3.html"), "text/html; charset=utf-8"
        files["/dex3.js"] = Path(__file__).with_name("dex3.js"), "text/javascript"

    # All writers enter this critical section, including the operator's Stop.
    admission = threading.Lock()
    generation = 0
    cookie = f"observer_{port}"

    class Guard(handler(deck, files, origin)):
        def denied(self):
            self.close_connection = True
            self.send({}, status=403)

        def bridge(self):
            return not preview and self.headers.get("Authorization") == "Bearer " + key

        def observer(self):
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
            return cookie in cookies and cookies[cookie].value == viewer

        def do_GET(self):
            if not self.local():
                return self.denied()
            if self.path == "/watch/" + viewer:
                self.send_response(303)
                self.send_header(
                    "Set-Cookie", f"{cookie}={viewer}; Path=/; HttpOnly; SameSite=Strict"
                )
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.bridge() and self.path.startswith("/g1/"):
                if self.path == "/g1/state":
                    with admission:
                        state = deck.public_state(generation)
                        if max_motions is not None:
                            state["remainingMotions"] = max(0, max_motions - state["sequence"])
                    return self.send(state)
                if self.path.split("?", 1)[0] not in ("/g1/history", "/g1/photo", "/g1/cameras"):
                    return self.denied()
                self.path = self.path.replace("/g1/", "/api/", 1)
            elif not self.observer():
                return self.denied()
            elif dex3:
                if self.path == "/":
                    page = files["/"][0].read_text()
                    if not preview:
                        page = page.replace("Stop check", "Stop")
                        page = page.replace(
                            "Press Return in the simulator terminal to test each joint in turn.",
                            "Bottle trial · Observation and Stop only",
                        )
                        page = page.replace("Unscored · No planner connected", "Dex3 study")
                    if deck.whole_body:
                        page = "\n".join(
                            line
                            for line in page.splitlines()
                            if 'id="left_wrist"' not in line and 'id="right_wrist"' not in line
                        )
                        page = page.replace(
                            "Wrist mounts are provisional", "Head RGB only"
                        ).replace(
                            "grid-template-columns:1fr 1fr 1fr", "grid-template-columns:1fr 1fr"
                        )
                    if isinstance(deck, GraspDeck):
                        page = page.replace("Bottle trial", "Grasp test").replace(
                            "Dex3 study", "Dex3 grasp"
                        )
                    return self.send(page.encode(), files["/"][1])
                if self.path == "/api/state":
                    if not preview:
                        return self.send(deck.read())
                    with deck.lock:
                        state = dict(
                            **deck.state,
                            checking=deck.action,
                            result=deck.result,
                            fault=bool(deck.fault),
                            cameraError=bool(deck.camera_error),
                            recording=deck.memory.movie.info(),
                        )
                    return self.send(state)
                if self.path not in (
                    "/",
                    "/dex3.js",
                    "/pose.js",
                    "/three.js",
                    "/three-core.js",
                    "/api/geometry",
                    "/api/cameras",
                ):
                    return self.denied()
                return super().do_GET()
            elif self.path == "/":
                # The HTTP guard enforces access. Make the observer UI match it.
                page = (
                    (WEB / "index.html").read_text().replace(">Skydive</div>", ">G1 observer</div>")
                )
                page = page.replace("<textarea ", "<textarea readonly ").replace(
                    "data-motion", "inert data-motion"
                )
                for name in ("benchmark", "reset", "pause", "done", "record", "codeTab"):
                    page = page.replace(f'id="{name}"', f'inert id="{name}"')
                return self.send(page.encode(), "text/html; charset=utf-8")
            elif self.path == "/app.js":
                js = (WEB / "app.js").read_text()
                for expr in ("hand.force", "h.force", "s.feet[0]", "s.feet[1]"):
                    js = js.replace(expr + ".toFixed(1)+' N'", "'unavailable'")
                return self.send(js.encode(), "text/javascript")
            elif self.path == "/style.css":
                css = (WEB / "style.css").read_bytes()
                return self.send(
                    css + b"\n[inert]{opacity:.38!important} #stop{font-weight:700}", "text/css"
                )
            super().do_GET()

        def do_POST(self):
            nonlocal generation
            trusted = self.path == "/g1/action" and self.bridge()
            if not (
                self.local()
                and self.headers.get("Origin") == origin
                and self.headers.get_content_type() == "application/json"
                and (trusted or (self.path == "/api/action" and self.observer()))
            ):
                return self.denied()
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 2048:
                    return self.denied()
                job = json.loads(self.rfile.read(length))
                if not isinstance(job, dict):
                    return self.denied()
                with admission:
                    active = deck.busy
                    if job == {"type": "stop"}:
                        generation += 1
                    elif not (
                        trusted
                        and job.get("type") in allowed
                        and (
                            max_motions is None
                            or deck.sequence < max_motions
                            or job["type"] == "done"
                        )
                        and int(self.headers["X-Sequence"]) == deck.sequence
                        and int(self.headers["X-Generation"]) == generation
                        and time.monotonic()
                        <= float(self.headers["X-Expires"])
                        <= time.monotonic() + 3
                        and deck.episode == 1
                        and not deck.camera_error
                        and (job["type"] == "done" or deck.memory.movie.status == "recording")
                    ):
                        return self.denied()
                    sequence = deck.submit(job)
            except (ValueError, TypeError, KeyError, RecursionError):
                return self.denied()
            self.send({"sequence": sequence, "wasActive": active})

    return Guard


def preview_terminal(deck):
    if sys.stdin.isatty():
        print("Dex3 simulation only · Press Return here to check all 14 joints.", flush=True)
        while not deck.shutdown.is_set():
            if select.select([sys.stdin], [], [], 0.25)[0]:
                line = sys.stdin.readline()
                if not line:
                    break
                if not line.strip() and not deck.start_check():
                    print("Joint check unavailable or already running.", flush=True)
    deck.shutdown.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8771)
    parser.add_argument("--record-timing", action="store_true")
    parser.add_argument(
        "--max-motions",
        type=int,
        help="Optional limit for one trial. Stop and Done remain available.",
    )
    parser.add_argument("--scene", choices=(*TASKS, "grasp"), default="bottle")
    parser.add_argument(
        "--hands",
        choices=("dex1", "dex3"),
        default="dex1",
        help="Dex1 benchmark (default) or Dex3 joint check. Add --dex3-condition for a study.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="Private development replay seed. Defaults to a fresh random layout.",
    )
    parser.add_argument(
        "--dex3-condition", choices=CONDITIONS, help="Enable the isolated Dex3 bottle study"
    )
    parser.add_argument(
        "--whole-body",
        action="store_true",
        help="Continuous Dex3 balance with head RGB only and no navigation",
    )
    opts = parser.parse_args()
    if opts.whole_body and (opts.hands != "dex3" or opts.scene not in ("bottle", "grasp")):
        parser.error("--whole-body requires --hands dex3 and the bottle or grasp scene")
    os.umask(0o077)
    port = opts.port
    if not 1024 <= port <= 65535:
        parser.error("Use a port in 1024..65535")
    if opts.max_motions is not None and opts.max_motions < 0:
        parser.error("Use a nonnegative motion limit")
    if opts.scene == "grasp":
        if not opts.dex3_condition or opts.max_motions not in (None, 1):
            parser.error("A grasp trial requires --dex3-condition and one motion")
        opts.max_motions = 1
    if opts.dex3_condition and (
        opts.hands != "dex3" or opts.scene not in ("bottle", "grasp") or opts.record_timing
    ):
        parser.error(
            "Dex3 trials require --hands dex3 and the bottle or grasp scene without captions"
        )
    preview = opts.hands == "dex3" and not opts.dex3_condition
    if preview and (opts.max_motions is not None or opts.record_timing):
        parser.error("Motion budgets and caption timing are unavailable during the joint check")
    key, viewer = secrets.token_hex(32), secrets.token_hex(24)
    folder = ROOT / secrets.token_hex(16)
    descriptor = ROOT / f"{port}.json"
    # Bind before publishing a capability or touching any existing run.
    with ThreadingHTTPServer(("127.0.0.1", port), None) as server:
        folder.mkdir(parents=True)
        (ROOT / "isolation-canary").write_text("private run storage")
        (folder / "benchmark.txt").write_text(opts.scene)
        print("Loading simulated G1 and SONIC-Gear…", flush=True)
        if opts.dex3_condition:
            trial = GraspDeck if opts.scene == "grasp" else Dex3TrialDeck
            if opts.whole_body:
                trial = BalancingGraspDeck if opts.scene == "grasp" else StandingDeck
            deck = trial(folder, opts.seed, opts.dex3_condition)
            profile = grasp.profile(opts.dex3_condition, opts.scene == "grasp", opts.whole_body)
        else:
            view = StandingPreview if opts.whole_body else Dex3Deck
            deck = (view if preview else SensorDeck)(folder, opts.seed)
            profile = "sensor-only-v2"
        if opts.record_timing:
            deck.timeline = {"moves": [], "frames": []}
        server.RequestHandlerClass = protected_handler(deck, port, key, viewer, opts.max_motions)
        threads = [
            threading.Thread(target=fn, daemon=True)
            for fn in (deck.control_loop, deck.cameras, server.serve_forever)
        ]
        for thread in threads:
            thread.start()
        signal.signal(signal.SIGTERM, lambda *_: deck.shutdown.set())
        try:
            if not preview:
                tmp = folder / "connect.tmp"
                tmp.write_text(json.dumps({"key": key, "run": folder.name, "profile": profile}))
                tmp.replace(descriptor)
            print(f"Observer + Stop only (private link) http://127.0.0.1:{port}/watch/{viewer}")
            print(f"Recording in {folder} · Control-C ends the run", flush=True)
            if preview:
                preview_terminal(deck)
            else:
                deck.shutdown.wait()
        except KeyboardInterrupt:
            deck.shutdown.set()
        finally:
            if not preview:
                descriptor.unlink(missing_ok=True)
            deck.shutdown.set()
            server.shutdown()
            for thread in threads:
                thread.join()
            deck.sim.b.worker.close()
            if opts.dex3_condition:
                (folder / "metrics.json").write_text(json.dumps(deck.private_metrics()))
            if opts.scene == "grasp":
                (folder / "grasp-trace.json").write_text(
                    json.dumps(deck.private_trace(), allow_nan=False)
                )
            if opts.record_timing:
                (folder / "timing.json").write_text(json.dumps(deck.timeline))
            (folder / "exit.json").write_text(
                json.dumps(
                    {
                        "declared": opts.scene != "grasp" and deck.memory.completion is not None,
                        "sequence": deck.sequence,
                        "recording": deck.memory.movie.status,
                        "fallen": deck.state["fallen"],
                        "fault": bool(deck.fault),
                        "time": deck.state["time"],
                    }
                )
            )


if __name__ == "__main__":
    main()
