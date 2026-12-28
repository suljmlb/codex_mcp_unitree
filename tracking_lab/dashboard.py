"""Loopback dashboard adapter. Simulate offline or record passive body data."""

import json
import os
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from tracking import CASES, JOINTS, save, write_run
from vision import ROOT, check

HERE = Path(__file__).resolve().parent
RUNS = ROOT / "runs/tracking-lab"
RECORD_SECONDS = 16


def runtime():
    from native_stage import LOCK, WORK, build, digest

    exe = WORK / ("python-" + digest(LOCK)[:16]) / "python/bin/python3.10"
    check(exe.is_file(), "Prepare the native CPU build first.")
    tree = build()
    receipt = json.loads((tree / "simulation.json").read_text())
    check(receipt["build"] == tree.name and receipt["complete"], "Missing native receipt.")
    return exe, tree


def worker(args):
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("HOME", "PATH", "LANG", "DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR")
    }
    env.update(MUJOCO_GL="egl", OPENBLAS_NUM_THREADS="1")
    if "SONIC_DEPLOY_DIR" in os.environ:
        env["SONIC_DEPLOY_DIR"] = os.environ["SONIC_DEPLOY_DIR"]
    return dict(args=args, env=env, stdin=subprocess.DEVNULL, cwd=HERE)


class Tracker:
    def __init__(self, camera, revision, root=RUNS):
        self.camera, self.revision, self.root = camera, revision, root
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.busy = self.sample = self.reader = self.job = None
        self.last = 0
        self.message = ""
        self.quit = threading.Event()
        self.runs = {}
        for p in sorted(root.glob("*/result.json")):
            row = json.loads(p.read_text())
            if row["status"] == "running":
                row.update(status="interrupted")
                save(p.parent, p.name, row)
            self.runs[p.parent.name] = row

    def fresh(self):
        if self.sample and 0 <= time.monotonic() - self.sample["received"] < 0.25:
            return self.sample

    def listen(self):
        try:
            exe, tree = runtime()
            args = [exe, "-I", "-B", HERE / "observe.py", tree, self.camera.interface]
            with subprocess.Popen(**worker(args), stdout=subprocess.PIPE) as p:
                import select

                try:
                    while not self.quit.is_set() and (
                        time.monotonic() - self.last < 15 or self.busy
                    ):
                        if not select.select([p.stdout], [], [], 0.5)[0]:
                            continue
                        line = p.stdout.readline()
                        check(line, "No telemetry. Check the wired G1 interface.")
                        if line.startswith(b"{"):
                            self.sample = json.loads(line)
                finally:
                    p.terminate()
                    p.wait(3)
        except Exception:
            self.message = "Body reader unavailable. Check the native runtime and wired link."
        finally:
            self.sample = None

    def close(self):
        self.quit.set()
        with self.lock:
            if self.busy and self.runs[self.busy].get("interactive"):
                self.control({"id": self.busy, "action": "sim-stop"})
        for thread in (self.reader, self.job):
            if thread:
                thread.join(3)

    def progress(self):
        if not self.busy:
            return None
        run = self.runs[self.busy]
        if run["source"] != "simulation" or not run.get("interactive"):
            return None
        folder = self.root / self.busy
        command = json.loads((folder / "command.json").read_text())
        path = folder / "live.json"
        live = json.loads(path.read_text()) if path.exists() else {"phase": "loading"}
        if "heartbeat" in live and time.monotonic() - live["heartbeat"] > 1:
            live["phase"] = "unknown"
        return dict(id=self.busy, command=command, **live)

    def control(self, req):
        live = self.progress()
        check(live and live["id"] == req.get("id"), "No matching interactive simulation.")
        command = live["command"]
        action = req["action"]
        if action == "sim-stop":
            if command["action"] == action:
                return command
        else:
            expected = "running" if action == "sim-pause" else "paused"
            check(
                live["phase"] == expected
                and command["action"] != "sim-stop"
                and req.get("seq") == live.get("ack") == command["seq"],
                "Simulation state changed. Check the current status.",
            )
        command = dict(action=action, seq=command["seq"] + 1)
        save(self.root / self.busy, "command.json", command)
        return command

    def read(self, path):
        if path == "state":
            self.camera.seen = time.monotonic()
            with self.lock:
                return dict(
                    sample=self.fresh(),
                    message=self.message,
                    busy=self.busy,
                    simulation=self.progress(),
                    joints=JOINTS,
                    runs=list(self.runs.values())[::-1],
                ), "application/json"
        uid, _, name = path.partition("/")
        check(uid in self.runs and re.fullmatch(r"[a-zA-Z0-9_-]+", uid), "Unknown attempt")
        mime = {"trace.csv": "text/csv", "trace.json": "application/json"}
        if re.fullmatch(r"\d{1,3}\.jpg", name):
            mime[name] = "image/jpeg"
        check(name in mime, "Unknown file")
        return (self.root / uid / name).read_bytes(), mime[name]

    def action(self, req):
        with self.lock:
            action = req.get("action")
            if action in ("sim-stop", "sim-pause", "sim-resume"):
                return self.control(req)
            if action == "watch":
                check(
                    self.camera.host and not os.getenv("CYCLONEDDS_URI"),
                    "Use the wired lab launcher.",
                )
                self.last = time.monotonic()
                if not self.reader or not self.reader.is_alive():
                    self.message = ""
                    self.reader = threading.Thread(target=self.listen, daemon=True)
                    self.reader.start()
                return {}
            check(action in ("simulation", "passive"), "Unknown tracking action.")
            case = req.get("case")
            check(case in CASES and not self.busy, "Select an idle trial.")
            if action == "passive":
                check(
                    req.get("permission") is True and self.fresh(),
                    "Fresh body data and local recording approval required.",
                )
            uid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(4)
            folder = self.root / uid
            folder.mkdir(mode=0o700)
            revision = (
                subprocess.run(
                    ["git", "rev-parse", "--short", "HEAD"],
                    cwd=HERE,
                    capture_output=True,
                    text=True,
                ).stdout.strip()
                or self.revision
            )
            row = dict(
                id=uid,
                case=case,
                source=action,
                status="running",
                created=time.time(),
                revision=revision,
            )
            if action == "simulation":
                row.update(controller="GEAR-SONIC v1.1")
                if req.get("interactive") is True:
                    row.update(interactive=True)
                    save(folder, "command.json", dict(seq=0, action="sim-start"))
            save(folder, "result.json", row)
            self.busy = uid
            self.runs[uid] = row
            self.job = threading.Thread(target=self.execute, args=(folder, row.copy()), daemon=True)
            self.job.start()
            return {"id": uid}

    def execute(self, folder, row):
        try:
            if row["source"] == "simulation":
                exe, tree = runtime()
                args = [
                    exe,
                    "-I",
                    "-B",
                    HERE / "sonic_sim.py",
                    tree,
                    row["case"],
                    folder,
                    row["revision"],
                ]
                if row.get("interactive"):
                    args.append("--interactive")
                with (folder / "simulation.log").open("wb") as log:
                    subprocess.run(
                        **worker(args),
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        timeout=120,
                        check=True,
                    )
            else:
                self.record(folder, row)
            row = json.loads((folder / "result.json").read_text())
        except Exception as e:
            row.update(
                status="interrupted",
                error=str(e)
                if isinstance(e, RuntimeError)
                else "Run interrupted. Review the local files.",
            )
            save(folder, "result.json", row)
        finally:
            with self.lock:
                self.runs[row["id"]] = row
                self.busy = None

    def record(self, folder, row):
        rows = []
        with (folder / "received.jsonl").open("w", buffering=1) as stream:
            start = time.monotonic()
            while time.monotonic() - start < RECORD_SECONDS:
                s = self.fresh()
                check(s and not self.quit.is_set(), "Body signal lost. Partial data retained.")
                if not rows or s["tick"] != rows[-1]["tick"]:
                    stream.write(json.dumps(s) + "\n")
                    if not rows:
                        first = s
                    check(
                        s["mode"] == first["mode"]
                        and s["pr"] == first["pr"]
                        and (not rows or s["tick"] > rows[-1]["tick"]),
                        "State mode or tick changed.",
                    )
                    rows.append(
                        dict(
                            **s,
                            t=round(s["received"] - first["received"], 6),
                            ref=None,
                            contact=None,
                            drift=None,
                            wrist=[None] * 3,
                        )
                    )
                self.quit.wait(0.006)
        check(len(rows) > 2 and rows[-1]["t"] >= RECORD_SECONDS - 0.3, "Incomplete recording.")
        write_run(folder, row["case"], rows, "passive", row["revision"], frames=0)
