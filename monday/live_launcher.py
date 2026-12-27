"""Camera terminal owner of one Codex process, recording and local episode viewer."""

import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import benchmarks as bench
import mcp_agent
from episode_log import Episode, rows
from live_channel import READY, offer
from mcp_link import SOURCES
from vision import ROOT, check


def dashboard(episode, browser=True):
    base = "/" + secrets.token_urlsafe(24) + "/"
    page = (ROOT / getattr(episode, "template", "episode.html")).read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def deliver(self, body, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != host or not self.path.startswith(base):
                return self.send_error(403)
            path = self.path[len(base) :]
            if not path:
                return self.deliver(page, "text/html; charset=utf-8")
            if path == "data":
                return self.deliver(json.dumps(episode.data()).encode(), "application/json")
            if re.fullmatch(r"(?:frames/[0-9]{8,12}|[0-9a-f]{64})\.jpg", path):
                f = episode.folder / path
                if f.is_file() and not f.is_symlink():
                    return self.deliver(f.read_bytes(), "image/jpeg")
            self.send_error(404)

        def do_POST(self):
            if (
                self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.path != base + "stop"
                or self.headers.get("X-Episode-Stop") != "1"
            ):
                return self.send_error(403)
            episode.stop("Browser button")
            self.deliver(b"stop requested", "text/plain")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = "127.0.0.1:" + str(server.server_port)
    url = "http://" + host + base
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Live episode", url, flush=True)
    if browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    return server, url


def run(python, feed, info, worker=None, browser=True):
    cli = shutil.which("codex")
    check(cli, "Sign in with L then 2")
    folder = ROOT / "runs/episodes" / info["run"]
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)
    ep = Episode(folder, info["mode"], info.get("rehearsal"))
    print("Recording •", folder, flush=True)
    status = "Interrupted. Verify the outcome with the operator."
    server = None
    try:
        if info["mode"] == "real":
            feed.tape = ep.tape
        server, _ = dashboard(ep, browser)
        cmd = mcp_agent.command(cli, python, feed, folder, info["ticket"], info["mode"])
        (folder / "prompt.txt").write_text(cmd[-1])
        rc = mcp_agent.launch(cmd, feed, folder, ep, worker)
        if worker:
            check(worker.wait(timeout=10) == 0, "Simulator stopped. Inspect the episode.")
        events = list(rows(folder / "events.jsonl"))
        ended = any(e["event"] == "response" and e["data"].get("ended") for e in events)
        check(ended and rc == 0, "Missing terminal receipt. Verify physical state.")
        status = (
            "Stopped by agent"
            if any(e.get("tool") == "stop" and e["event"] == "request" for e in events)
            else "Finished • score independently"
        )
        print(status, flush=True)
        if info["mode"] == "real" and status.startswith("Finished"):
            # Continue local video through the independent stability check.
            # The model and command session have ended. No images are sent.
            until = time.monotonic() + 3.1
            while time.monotonic() < until and not (folder / "STOP").exists():
                try:
                    feed.capture()
                except RuntimeError:
                    status = "Interrupted during final observation. Verify independently."
                    raise
                time.sleep(0.05)
    finally:
        if status.startswith("Interrupted"):
            ep.stop()
            # Let the operator or simulator flush an interrupted trace before
            # embedding the timeline. Stop has already been requested.
            until = time.monotonic() + 2
            while (folder / "operator.jsonl").exists() and time.monotonic() < until:
                if any(e["name"] in ("Stopped", "Ended") for e in rows(folder / "operator.jsonl")):
                    break
                time.sleep(0.05)
        if info["mode"] == "real":
            feed.tape = None
        ep.finish(status)
        print("Saved", folder / "replay.html", flush=True)
        if server:
            # Keep the last live page readable long enough to switch to replay.
            def retire():
                time.sleep(8)
                server.shutdown()
                server.server_close()

            threading.Thread(target=retire, daemon=True).start()


def start(python, feed, simulation, rehearsal=None):
    if rehearsal is not None:
        from one_arm import Rehearsal

        check(
            simulation and os.getenv("G1_NATIVE_TREE") and type(rehearsal) is Rehearsal,
            "Reduced layouts require native simulation",
        )
        print("Simulation only •", rehearsal.label)
    if not simulation:
        check(feed and feed.source in SOURCES, "Open the live head camera first")
        feed.capture()
        try:
            info = offer(feed.directory, "real", feed.session)
        except FileNotFoundError:
            raise RuntimeError("Operator must select live in the task panel first.") from None
        check(info["source"] == feed.source, "Wrong head camera")
        print(
            "Real G1. The local session records all head frames and decisions. Codex receives up to 40 head photos and may request repeated left-hand movements. Keep the operator at the stop."
        )
        bench.ask(
            "With lab permission, type c to record, share images and authorize this episode", ("c",)
        )
        check(info == offer(feed.directory, "real", feed.session), "Invitation changed")
        run(python, feed, info)
        return

    import laptop

    native = os.getenv("G1_NATIVE_TREE")
    if native:
        from native import command

        args = command(sys.executable, Path(native), "virtual")
        if rehearsal:
            args.extend([rehearsal.side, rehearsal.missing])
    else:
        tree, image = laptop.prepared()
        args = laptop.docker(tree, image, "virtual", ["/kit/live_sim.py"])
    bridge = ROOT / "runs/virtual"
    bridge.mkdir(parents=True, exist_ok=True)
    (ROOT / "runs/episodes").mkdir(exist_ok=True)
    bench.ask("Type c to share up to 40 simulated head photos with one live Codex session", ("c",))
    started = time.monotonic()
    with subprocess.Popen(args) as worker:
        try:
            while True:
                check(
                    worker.poll() is None and time.monotonic() - started < 65,
                    "Simulation could not open. Check the MuJoCo graphics backend.",
                )
                if (bridge / READY).exists():
                    info = offer(bridge, "sim")
                    if info["start"] >= started:
                        check(
                            info.get("rehearsal") == (rehearsal.record() if rehearsal else None),
                            "Wrong simulation layout",
                        )
                        break
                time.sleep(0.1)
            dummy = SimpleNamespace(source="virtual", session=info["session"], error=None)
            run(python, dummy, info, worker)
        finally:
            if worker.poll() is None:
                worker.terminate()
