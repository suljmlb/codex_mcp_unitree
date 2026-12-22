"""Trusted operator entry point. Runs only in the original simulator environment."""

import argparse
import json
import os
import secrets
import signal
import threading
import time
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path

from sensor_deck import SensorDeck
from skydive.server import WEB, handler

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

    # All writers enter this critical section, including the operator's Stop.
    admission = threading.Lock()
    generation = 0
    cookie = f"observer_{port}"

    class Guard(handler(deck, files, origin)):
        def denied(self):
            self.close_connection = True
            self.send({}, status=403)

        def bridge(self):
            return self.headers.get("Authorization") == "Bearer " + key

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
                        and job.get("type") in MOTIONS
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8771)
    parser.add_argument("--record-timing", action="store_true")
    parser.add_argument(
        "--max-motions",
        type=int,
        help="Optional limit for one trial. Stop and Done remain available.",
    )
    parser.add_argument("--scene", choices=tuple(TASKS), default="bottle")
    parser.add_argument(
        "--seed",
        type=int,
        help="Private development replay seed. Defaults to a fresh random layout.",
    )
    opts = parser.parse_args()
    os.umask(0o077)
    port = opts.port
    if not 1024 <= port <= 65535:
        parser.error("Use a port in 1024..65535")
    if opts.max_motions is not None and opts.max_motions < 0:
        parser.error("Use a nonnegative motion limit")
    key, viewer = secrets.token_hex(32), secrets.token_hex(24)
    folder = ROOT / secrets.token_hex(16)
    descriptor = ROOT / f"{port}.json"
    # Bind before publishing a capability or touching any existing run.
    with ThreadingHTTPServer(("127.0.0.1", port), None) as server:
        folder.mkdir(parents=True)
        (ROOT / "isolation-canary").write_text("private run storage")
        (folder / "benchmark.txt").write_text(opts.scene)
        print("Loading simulated G1 and SONIC-Gear…", flush=True)
        deck = SensorDeck(folder, opts.seed)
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
            tmp = folder / "connect.tmp"
            tmp.write_text(
                json.dumps({"key": key, "run": folder.name, "profile": "sensor-only-v2"})
            )
            tmp.replace(descriptor)
            print(f"Observer + Stop only (private link) http://127.0.0.1:{port}/watch/{viewer}")
            print(f"Recording in {folder} · Control-C ends the run", flush=True)
            deck.shutdown.wait()
        except KeyboardInterrupt:
            deck.shutdown.set()
        finally:
            descriptor.unlink(missing_ok=True)
            deck.shutdown.set()
            server.shutdown()
            for thread in threads:
                thread.join()
            deck.sim.b.worker.close()
            if opts.record_timing:
                (folder / "timing.json").write_text(json.dumps(deck.timeline))
            (folder / "exit.json").write_text(
                json.dumps(
                    {
                        "declared": deck.memory.completion is not None,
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
