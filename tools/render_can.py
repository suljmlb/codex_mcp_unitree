"""Replay one held-out MCP selection. Head rendering and spectator view are evaluation only."""

import argparse
import sys
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "monday"))
from can_benchmark import benchmark  # noqa: E402
from results import save  # noqa: E402

OUT = PROJECT / "output/g1-can"
POINTS = [[271, 555], [505, 607]]
CAMERA = dict(fov=45.63110713061777, mount=[0.061, 0.015, 0.42987], pitch=0.841)
TRUTH = (0.345, 0.17)


class Film:
    def __init__(self, path):
        self.path = path
        self.frame = 0
        self.renderer = None
        self.samples = []
        self.mid = False

    def __call__(self, arena, t, phase):
        if t + 1e-5 < self.frame * 0.1:
            return
        if not self.renderer:
            self.renderer = mj.Renderer(arena.m, 450, 800)
            self.side = mj.Renderer(arena.m, 516, 516)
            self.cam = mj.MjvCamera()
            self.cam.lookat[:] = [0.18, 0.055, 0.907]
            self.cam.azimuth, self.cam.elevation, self.cam.distance = -146, -20, 1.24
            self.writer = cv2.VideoWriter(
                str(self.path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (1440, 810)
            )
            if not self.writer.isOpened():
                raise RuntimeError("No MP4 encoder")
        frame = np.full((810, 1440, 3), (34, 26, 18), np.uint8)
        white = (249, 246, 242)
        grey = (199, 185, 167)
        mint = (180, 235, 106)

        def title(x, y, s, size=0.65, color=white, weight=1):
            cv2.putText(
                frame, s, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, color, weight, cv2.LINE_AA
            )

        title(44, 51, "G1    /    HEAD RGB GRASP", 0.84, white, 2)
        title(955, 50, "MUJOCO SIMULATION     /     3x SPEED", 0.65, mint)
        title(44, 108, "01    Head camera", 0.65, grey)
        title(880, 108, "02    External view for scoring", 0.65, grey)
        frame[132:582, 44:844] = arena.render(self.renderer)
        self.side.update_scene(arena.d, camera=self.cam)
        frame[132:648, 880:1396] = self.side.render()[:, :, ::-1]
        if t < 2.8:
            for x, y in POINTS:
                cv2.drawMarker(
                    frame,
                    (44 + round(x * 0.8), 132 + round(y * 0.45)),
                    white,
                    cv2.MARKER_CROSS,
                    23,
                    2,
                    cv2.LINE_AA,
                )
        cv2.rectangle(frame, (44, 601), (843, 647), (54, 44, 33), -1)
        caption = (
            "Codex selections from one head photo"
            if t < 2.8
            else "Dex3 left hand     /     stationary balance     /     head RGB only"
        )
        title(63, 632, caption, 0.64, white)
        h = max(0.0, float(arena.d.body("can").xpos[2] - 0.821) * 1000)
        self.samples.append(h)
        labels = {
            "home": "Start",
            "approach": "Approach",
            "reach": "Reach",
            "close": "Grasp",
            "lift": "Lift",
            "carry": "Carry",
            "lower": "Lower",
            "support": "Check support",
            "release": "Release",
            "clear": "Withdraw",
            "return": "Return",
            "settle": "Verify placement",
        }
        title(44, 706, labels[phase], 0.96, white, 2)
        title(44, 750, f"{t:04.1f} s   /   simulated time", 0.6, grey)
        title(442, 702, "Can lift", 0.6, grey)
        title(442, 752, f"{h:02.0f} mm", 1.03, mint, 2)
        for height in (0, 25, 50):
            y = 760 - 2 * height
            cv2.line(frame, (680, y), (1395, y), (72, 61, 47), 1)
            title(633, y + 6, str(height), 0.47, grey)
        coords = np.array(
            [[680 + round(i * 1.53), round(760 - 2 * v)] for i, v in enumerate(self.samples)],
            np.int32,
        )
        cv2.polylines(frame, [coords], False, mint, 3, cv2.LINE_AA)
        cv2.circle(frame, tuple(coords[-1]), 4, mint, -1, cv2.LINE_AA)
        if phase == "carry" and not self.mid:
            cv2.imwrite(str(OUT / "lift.jpg"), frame)
            self.mid = True
        if phase == "settle" and t > 45.0:
            cv2.imwrite(str(OUT / "placed.jpg"), frame)
        self.writer.write(frame)
        self.frame += 1

    def close(self):
        if self.renderer:
            self.writer.release()
            self.renderer.close()
            self.side.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor", type=Path)
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    film = Film(args.video) if args.video else None
    try:
        record = benchmark(
            args.vendor, POINTS, OUT / "head.jpg", truth=TRUTH, camera=CAMERA, observer=film
        )
        save(OUT / "report.json", dict(record, truth=TRUTH, camera=CAMERA, mujoco=mj.__version__))
    finally:
        if film:
            film.close()
