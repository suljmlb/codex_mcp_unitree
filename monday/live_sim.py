"""Isolated episode backend. No hardware, ROS nodes, target detectors or motor transport."""

import argparse
import secrets
import select
import time
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np
from can_benchmark import Rig
from can_sim import Arena
from episode_log import Tape, append
from live_channel import MAX_SECONDS, Peer, invitation
from live_control import decision
from live_motion import Arm
from results import save
from vision import ROOT, Feed, check


class Virtual:
    def __init__(self, vendor, arena, folder, camera, renderer, peer):
        self.arena = arena
        self.folder = folder
        self.renderer = renderer
        self.camera = camera
        self.camera.tape = Tape(folder)
        self.d = Rig(arena, None, self.observe)
        self.d.run("check")
        self.arm = Arm(vendor, self.d, self.d.snapshot_task()[1], 0.5)
        self.peer = peer
        self.started = time.monotonic()
        self.index = 0
        self.origin = arena.d.time
        self.peak = 0.0
        self.tilt = 0.0
        self.supported = None
        self.minimum_digits = 3
        self.freed = 0.0
        self.contacts = 0

    def watch(self):
        check(not (self.folder / "STOP").exists(), "Stop requested")
        check(time.monotonic() - self.started < MAX_SECONDS, "Session timeout")

    def observe(self, scene, *_, terminal=False):
        self.watch()
        if not terminal:
            self.peer.connected()
        self.index += 1
        if self.index % 5 == 0:
            self.capture()
        feet, digits, other, supported, _pressure, _palm = scene.contacts()
        check(len(feet) == 2 and not other, "Unexpected contact")
        can = scene.d.body("can")
        lift = float(can.xpos[2] - scene.bench["z"] - scene.bench["height"] / 2)
        self.peak = max(self.peak, lift)
        self.tilt = max(self.tilt, float(np.degrees(np.arccos(np.clip(can.xmat[8], -1.0, 1.0)))))
        if lift > 0.012:
            self.minimum_digits = min(self.minimum_digits, len(digits))
            self.contacts += 1
        self.freed = self.freed + 0.02 if not digits and supported else 0.0

    def capture(self):
        ok, payload = cv2.imencode(
            ".jpg", self.arena.render(self.renderer), [cv2.IMWRITE_JPEG_QUALITY, 90]
        )
        check(ok, "Render failed")
        self.camera.accept(time.time_ns(), payload.tobytes())

    def settle(self, steps):
        for _ in range(steps):
            self.arena.advance(self.arena.ctrl[15:])
            self.observe(self.arena)

    def fresh(self, peer):
        # Advance the physics before the next image. Do not use truth to select actions.
        for _ in range(12):
            self.arena.advance(self.arena.ctrl[15:])
            self.capture()
            if self.camera.count > peer.frame and self.camera.frame[0]["received"] >= self.last:
                return self.camera.capture()
        raise RuntimeError("Simulated image did not advance")

    def run(self, path, history, peer):
        if path.action == "release":
            self.supported = self.arena.contacts()[3]
        try:
            self.d.run("live", path)
            self.settle(70)
        finally:
            history.extend(self.d.history)
        self.last = time.monotonic()

    def score(self):
        s = self.arena
        margin = (
            np.array([0.097, 0.1405])
            - s.bench["radius"]
            - abs(s.d.body("can").xpos[:2] - s.bench["page"])
        )
        return dict(
            simulation=True,
            rehearsal=s.rehearsal.record() if s.rehearsal else None,
            motor_count=s.m.nu,
            peak_lift_mm=round(1000 * self.peak, 2),
            max_tilt_deg=round(self.tilt, 2),
            min_digits_when_raised=self.minimum_digits if self.contacts else None,
            supported_before_open=self.supported,
            margin_mm=round(float(min(margin)) * 1000, 2),
            clear_seconds=round(self.freed, 2),
            simulated_seconds=round(s.d.time - self.origin, 2),
        )

    def execute(self):
        self.last = time.monotonic()
        try:
            end = decision(
                self.peer,
                self.arm,
                self.d,
                self.run,
                self.folder,
                self.watch,
                self.fresh,
                lambda *_: None,
            )
            if end == "finish":
                # No operator or model signal here. Check stability after the last image.
                for _ in range(155):
                    self.arena.advance(self.arena.ctrl[15:])
                    self.observe(self.arena, terminal=True)
        finally:
            self.camera.tape.close()
            save(self.folder / "score.json", self.score())


def serve(vendor, root, rehearsal=None):
    # Scene generation only. Do not pass these values to either the model or IK.
    rng = secrets.SystemRandom()
    reverse = rng.choice((True, False))
    # Keep the initial can footprint off the paper. Either side can be green.
    page_y = rng.randint(155, 178) if reverse else rng.randint(-56, -35)
    can_y = rng.randint(-51, -30) if reverse else rng.randint(153, 194)
    bench = dict(
        page=[rng.randint(345, 385) / 1000, page_y / 1000],
        z=rng.randint(744, 780) / 1000,
        radius=0.033,
        height=0.122,
    )
    can = [rng.randint(318, 363) / 1000, can_y / 1000]
    if rehearsal:
        bench["page"][1] *= rehearsal.sign
        can[1] *= rehearsal.sign
    arena = Arena(vendor, bench, can, rehearsal=rehearsal)
    bridge = root / "virtual"
    feed = Feed("virtual", bridge)
    with (
        mj.Renderer(arena.m, 450, 800) as renderer,
        invitation(bridge, "sim", feed.session, "virtual", rehearsal=rehearsal) as (server, info),
    ):
        folder = root / "episodes" / info["run"]
        while True:
            check(
                time.monotonic() - info["start"] < 180 and not (folder / "STOP").exists(),
                "Invitation withdrawn",
            )
            if select.select([server], [], [], 0.2)[0]:
                conn, _ = server.accept()
                break
        with conn:
            peer = Peer(conn, info)
            try:
                Virtual(vendor, arena, folder, feed, renderer, peer).execute()
            except BaseException as exc:
                append(
                    folder / "operator.jsonl", name="Stopped", cue=str(exc) or type(exc).__name__
                )
                raise
            finally:
                save(
                    folder / "world.json",
                    dict(bench=bench, can=can, rehearsal=info.get("rehearsal")),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor", type=Path, default=Path("/original"))
    serve(parser.parse_args().vendor, ROOT / "runs")
