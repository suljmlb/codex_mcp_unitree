"""Offline synthetic sensors and secret canaries. Never enabled by the production CLI."""

import asyncio
import base64
import io
import logging
import secrets
import sys
from pathlib import Path

from mcp.server.stdio import stdio_server
from PIL import Image, ImageDraw, ImageFont

from unitree_g1_mcp.audit import Audit
from unitree_g1_mcp.contracts import CAMERAS, JOINTS
from unitree_g1_mcp.observations import State
from unitree_g1_mcp.server import build
from unitree_g1_mcp.session import Session

SECRET = "CANARY_private_849156"


def cards(answers):
    result = {}
    for name, bg, value in zip(CAMERAS, ["#18417B", "#923930", "#196145"], answers, strict=True):
        img = Image.new("RGB", (640, 360), bg)
        draw = ImageDraw.Draw(img)
        draw.text(
            (320, 165), str(value), fill="white", anchor="mm", font=ImageFont.load_default(115)
        )
        f = io.BytesIO()
        img.save(f, "JPEG", comment=SECRET.encode())
        result[name] = f.getvalue()
    return result


class Fake:
    def __init__(self):
        self.raw = {
            "sequence": 0,
            "stopGeneration": 0,
            "time": 1,
            "episode": 1,
            "benchmark": "bottle",
            "busy": False,
            "active": None,
            "paused": False,
            "lastCommand": None,
            "result": {"status": "ready", "message": SECRET, "output": [SECRET]},
            "cameraError": "",
            "historyError": "",
            "fault": "",
            "fallen": False,
            "recording": {"status": "recording", "frames": 0, "name": SECRET},
            "task": SECRET,
            "tips": SECRET,
            "completion": None,
            "pose": [SECRET],
            "pelvis": SECRET,
            "angles": dict.fromkeys(JOINTS, 0.0),
            "hands": {s: {"gap": 95, "xyz": SECRET, "force": SECRET} for s in ("left", "right")},
            "odometry": {"x": 0, "y": 0, "heading": 0, "debug": SECRET},
        }
        self.pics = cards([1234, 5678, 9012])
        self.posts = []
        self.reads = 0
        self.delay = False
        self.dropped = False
        self.sent = asyncio.Event()
        self.empty = 0
        self.corrupt_after = False
        self.old = False
        self.wrong_episode = False
        self.jump = False
        self.recording = "empty"

    async def state(self):
        self.reads += 1
        self.raw["time"] = round(self.raw["time"] + 0.02, 3)
        return State.read(self.raw)

    async def cameras(self):
        if self.empty:
            self.empty -= 1
            return {}
        stamp = 0 if self.old else self.raw["time"]
        return {
            "episode": 2 if self.wrong_episode else 1,
            "time": stamp,
            "debug": SECRET,
            "images": {k: base64.b64encode(v).decode() for k, v in self.pics.items()},
        }

    async def interrupt(self):
        active = self.raw["busy"]
        return await self.submit({"type": "stop"}, None), active

    async def submit(self, payload, before):
        self.posts.append(payload)
        kind = payload["type"]
        if kind == "stop":
            self.raw["stopGeneration"] += 1
            if self.raw["busy"]:
                self.raw["result"]["status"] = "stopped"
                self.raw.update(busy=False, active=None)
            return self.raw["sequence"]
        self.raw["sequence"] += 1
        self.sent.set()
        if self.dropped:
            raise RuntimeError(SECRET)
        if self.corrupt_after:
            self.pics["head"] = b"bad"
        self.raw.update(busy=self.delay, active=kind if self.delay else None, lastCommand=kind)
        self.raw["result"]["status"] = "running" if self.delay else "ok"
        if kind == "grip":
            self.raw["hands"][payload["side"]]["gap"] = 6 if payload["closure"] else 95
        if kind == "done":
            self.raw.update(
                paused=True, completion={"declaredDone": True, "passed": False, "checks": SECRET}
            )
            self.raw["recording"]["status"] = self.recording
        return self.raw["sequence"] + int(self.jump)

    async def history(self, offset):
        rows = [
            dict(
                self.raw,
                id=i,
                changed=["left_gripper", SECRET],
                gaps={"left": 6, "right": 95},
                action="Close left gripper" if i % 2 else SECRET,
                note=SECRET,
            )
            for i in range(20, 0, -1)
        ]
        return {"episode": 1, "count": 20, "rows": rows[offset : offset + 12]}

    async def photos(self, key):
        return self.pics


async def serve(root):
    backend = Fake()
    answers = secrets.SystemRandom().sample(range(1000, 10000), 3)
    backend.pics = cards(answers)
    (root / "expected").write_text(" ".join(map(str, answers)))
    app = build(Session(backend, Audit(root / "audit")))
    async with stdio_server() as (read, write):
        await app.run(read, write, app.create_initialization_options())


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(serve(Path(sys.argv[1])))
