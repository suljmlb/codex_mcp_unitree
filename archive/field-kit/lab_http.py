"""Loopback-only console, serving local assets and already-written trial data."""

import csv
import fcntl
import json
import math
import re
import threading
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from statistics import median
from types import SimpleNamespace

from course import CASES, RATE
from gear_ros import HEAD
from lab import BASE, CONFIG, LOCAL, RUNS, create_plan, read
from results import record_score

TRIAL = r"\d{8}T\d{6}\.\d{6}Z-(?:real|sim|synthetic)-(?:" + "|".join(CASES) + ")"
ASSETS = {
    "mark.svg": ("web/mark.svg", "image/svg+xml"),
    "": ("web/index.html", "text/html; charset=utf-8"),
    "style.css": ("web/style.css", "text/css; charset=utf-8"),
    "lab.js": ("web/lab.js", "text/javascript; charset=utf-8"),
    "live.js": ("web/live.js", "text/javascript; charset=utf-8"),
    "shared.js": ("web/shared.js", "text/javascript; charset=utf-8"),
    "sheet.pdf": ("output/pdf/g1-field-kit.pdf", "application/pdf"),
}
CASES_INFO = {
    k: dict(vars(c), duration=round(c.duration, 2), length=round(c.length, 3))
    for k, c in CASES.items()
}


def active():
    try:
        with (CONFIG / "trial").open() as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return f.read(120)
    except FileNotFoundError:
        pass
    return None


def summary(folder, current):
    if folder.is_symlink():
        raise FileNotFoundError()
    m = read(folder / "trial.json")
    if "setup" not in m:
        raise FileNotFoundError()
    state = m["status"]
    if state == "incomplete":
        state = m["stage"] if current == folder.name else "interrupted"
    return dict(
        id=folder.name,
        status=state,
        start=m["start_utc"],
        setup=m["setup"],
        reason=m.get("reason"),
        stats=m.get("stats"),
        duration=m["duration_s"],
    )


def history():
    current = active()
    items = []
    for path in sorted(RUNS.iterdir(), reverse=True):
        if re.fullmatch(TRIAL, path.name):
            try:
                items.append(summary(path, current))
            except (FileNotFoundError, KeyError, ValueError):
                continue
        if len(items) >= 50:
            break
    return items


class Trace:
    """Consume only full lines appended by the runner. Keep the control loop free of UI work."""

    def __init__(self):
        self.offset = 0
        self.header = None
        self.rows = []
        self.lock = threading.Lock()
        self.frame = None
        self.previous = None
        self.yaw = 0
        self.peak = 0
        self.gap = 0
        self.last = {}

    def update(self, path):
        with path.open("rb") as f:
            f.seek(self.offset)
            chunk = f.read(12_000_000)
        end = chunk.rfind(b"\n") + 1
        if not end:
            return
        for fields in csv.reader(chunk[:end].decode("utf-8").splitlines()):
            if self.header is None:
                self.header = fields
                continue
            row = dict(zip(self.header, fields))
            t, raw, angle, tilt, target, delta = (
                float(row[key])
                for key in ("t", "yaw", "angle", "tilt", "desired_yaw", "desired_delta")
            )
            if not all(map(math.isfinite, (t, raw, angle, tilt, target, delta))):
                raise ValueError("Invalid sample")
            if self.previous is not None:
                self.yaw += math.remainder(raw - self.previous, 360)
                self.gap = max(self.gap, t - self.rows[-1][0])
            self.previous = raw
            self.peak = max(self.peak, tilt)
            self.rows.append((t, self.yaw, angle, tilt, target, delta))
            self.last = row
            if row.get("head_file"):
                self.frame = row["head_file"]
        self.offset += end

    def snapshot(self, path):
        with self.lock:
            self.update(path)
            if not self.rows:
                return {}
            base = [
                row for row in self.rows[: RATE * 4] if 1 <= row[0] < 3
            ] or self.rows[:1]
            y0 = median(p[1] for p in base)
            a0 = median(p[2] for p in base)
            # Bound the plot payload. Use every sample for unwrapping, timing and peaks.
            subset = self.rows[:: max(1, math.ceil(len(self.rows) / 360))]
            if subset[-1] is not self.rows[-1]:
                subset.append(self.rows[-1])
            points = [
                [round(v, 4) for v in (t, y - y0, a - a0, tilt, target, delta)]
                for t, y, a, tilt, target, delta in subset
            ]
            return dict(
                points=points,
                n=len(self.rows),
                frame=self.frame,
                phase=self.last["phase"],
                peak=self.peak,
                gap=self.gap * 1000,
                v=float(self.last["requested_vx"]),
                w=float(self.last["requested_wz"]),
                age=max(0, time.time() - path.stat().st_mtime),
            )


@lru_cache(maxsize=6)
def trace(folder):
    return Trace()


def report(folder):
    result = summary(folder, active())
    if (folder / "samples.csv").exists():
        result.update(trace(folder).snapshot(folder / "samples.csv"))
    if not result.get("frame") and (folder / "preview.jpg").is_file():
        result["frame"] = "preview.jpg"
    if (folder / "score.json").is_file():
        result["tape"] = read(folder / "score.json")["tape"]
    return result


def save_tape(folder, data):
    trial = summary(folder, active())
    if trial["status"] != "complete":
        raise ValueError("A completed trial is required.")
    if type(data) is not dict or set(data) != {"feet", "gates", "intervention"}:
        raise ValueError("Supply feet, gate count and intervention status.")
    feet = data["feet"]
    gates = data["gates"]
    if (
        type(feet) is not list
        or len(feet) != 4
        or any(type(v) not in (int, float) or not -10000 <= v <= 10000 for v in feet)
        or type(data["intervention"]) is not bool
        or (gates is not None and type(gates) is not int)
    ):
        raise ValueError("Check the four signed coordinates and gate count.")
    args = SimpleNamespace(**data, x=None, y=None, heading=None, offsets=None)
    return record_score(folder, args)["tape"]


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address):
        super().__init__(address, Handler)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(5)
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not echo capability URLs or notes.

    def reply(self, status, body, content_type="text/plain; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'; style-src 'self' 'unsafe-inline'",
        )
        self.end_headers()
        self.wfile.write(body)

    def respond(self, data, status=200):
        self.reply(
            status,
            json.dumps(data, allow_nan=False, separators=(",", ":")).encode(),
            "application/json",
        )

    def route(self):
        host = f"{LOCAL}:{self.server.server_port}"
        prefix = "/" + self.server.token + "/"
        if (
            self.headers.get("Host") != host
            or not self.path.startswith(prefix)
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
        ):
            return self.reply(403, b"Local session required")
        path = self.path[len(prefix) :]
        if self.command == "POST":
            score = re.fullmatch("api/tape/(" + TRIAL + ")", path)
            if path != "api/plans" and not score:
                return self.reply(404, b"No such endpoint")
            if (
                self.headers.get("Origin") != "http://" + host
                or self.headers.get_content_type() != "application/json"
            ):
                return self.reply(403, b"Same-origin JSON required")
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 16384:
                raise ValueError("Invalid body size")
            data = json.loads(self.rfile.read(n))
            if score:
                return self.respond(save_tape(RUNS / score.group(1), data), 201)
            return self.respond(create_plan(data), 201)
        if path in ASSETS:
            asset, mime = ASSETS[path]
            return self.reply(200, (BASE / asset).read_bytes(), mime)
        if path == "ping":
            return self.reply(200, b"g1-lab")
        if path == "api/setup":
            return self.respond(dict(cases=CASES_INFO, head=HEAD, rate=RATE))
        if path == "api/history":
            return self.respond(history())
        if re.fullmatch("live/" + TRIAL, path):
            return self.reply(200, (BASE / "web/live.html").read_bytes(), ASSETS[""][1])
        match = re.fullmatch("api/trials/(" + TRIAL + ")", path)
        if match:
            return self.respond(report(RUNS / match.group(1)))
        match = re.fullmatch(
            "api/images/(" + TRIAL + r")/(preview\.jpg|head/\d{5}\.jpg)", path
        )
        if match:
            folder = RUNS / match.group(1)
            target = folder / match.group(2)
            if (
                folder.is_symlink()
                or target.resolve() != target
                or not (folder / "trial.json").is_file()
            ):
                raise FileNotFoundError()
            return self.reply(200, target.read_bytes(), "image/jpeg")
        self.reply(404, b"Unknown page")

    def do_GET(self):
        try:
            self.route()
        except (ConnectionError, TimeoutError):
            pass
        except FileNotFoundError:
            self.respond({"error": "Run or asset unavailable."}, 404)
        except (ValueError, KeyError, RecursionError, csv.Error) as e:
            self.respond({"error": str(e) or "Invalid data."}, 400)
        except OSError:
            self.respond(
                {"error": "Storage unavailable. Check permissions and free space."}, 500
            )

    do_POST = do_GET
