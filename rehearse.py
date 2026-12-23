"""Optional validation using the earlier Mac simulation as an external test fixture only."""

import argparse
import csv
import math
import tempfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import numpy as np
import plant
import system0
import world
from dex3_controls import BenchController

from course import CASES, ELBOW, INDEX, RATE, reference


def empty_floor(task, rng, hands):
    root = world.scene_tree("bottle", rng, hands)
    room = root.find("worldbody")
    for child in list(room):
        if child.tag == "body" and child.get("name") != "pelvis":
            room.remove(child)
    ET.SubElement(room, "geom", type="plane", size="10 10 0.05", name="floor")
    for parent in root.iter("body"):
        for cam in parent.findall("camera"):
            if cam.get("name") != "ego":
                parent.remove(cam)
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "field.xml"
        ET.ElementTree(root).write(path)
        model = world.scene.load(path)
    return model, (0.0, 0.0, 0.0, 0.0)


def simulate(c, paths):
    with (
        patch.object(plant, "Worker", BenchController),
        patch.object(plant, "load", empty_floor),
    ):
        robot = plant.Plant("field", *world.streams(519129)[1][:2], "dex3")
    m = robot.model
    assert m.nu == 43 and m.ncam == 1 and m.cam(0).name == "ego" and not m.neq
    assert not m.opt.disableflags and np.allclose(m.opt.gravity, [0, 0, -9.81])
    controller = robot.worker.controller
    pose = robot.data.body("pelvis")
    origin = pose.xpos[:2].copy()
    theta = math.atan2(pose.xmat[3], pose.xmat[0])
    yaw0 = theta
    i = system0.NAMES.index(ELBOW[:-6])
    j = system0.DEX3_NAMES.index(INDEX[:-6])
    initial = controller.target[i]
    out = []
    for step in range(math.ceil(c.duration * RATE) + 1):
        ref = reference(c, step / RATE)
        controller.reference = lambda q, ref=ref: np.array([ref.vx, ref.vy, ref.wz])
        if c.joint == ELBOW:
            controller.target[i] = initial + math.radians(ref.delta_deg)
        if c.joint == INDEX:
            controller.hands[j] = math.radians(ref.delta_deg)
        robot.step()
        theta += math.remainder(
            math.atan2(pose.xmat[3], pose.xmat[0]) - theta, 2 * math.pi
        )
        x, y = pose.xpos[:2] - origin
        assert not robot.fallen and not robot.data.warning.number.any()
        co, si = math.cos(yaw0), math.sin(yaw0)
        angle = robot.reading[i] if c.joint == ELBOW else robot.reading[64 + j]
        out.append(
            [
                ref.t,
                co * x + si * y,
                -si * x + co * y,
                math.degrees(theta - yaw0),
                math.degrees(angle),
                math.degrees(math.acos(np.clip(pose.xmat[8], -1, 1))),
            ]
        )
    a = np.array(out)
    if c.length:
        for row in a[::5]:
            paths.writerow([c.name, *[round(float(v), 5) for v in row[:4]]])
    err = math.hypot(a[-1, 1] - ref.x, a[-1, 2] - ref.y)
    rmse = ""
    if c.joint:
        baseline = a[a[:, 0] < 2, 4].mean()
        rmse = round(
            np.mean(
                [(row[4] - baseline - reference(c, row[0]).delta_deg) ** 2 for row in a]
            )
            ** 0.5,
            3,
        )
    return [
        c.name,
        round(a[-1, 1], 4),
        round(a[-1, 2], 4),
        round(a[-1, 3], 2),
        round(err, 4),
        round(a[:, 5].max(), 3),
        rmse,
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, required=True, help="Fresh path for the CSV"
    )
    out = parser.parse_args().out
    with (
        out.open("x", newline="") as f,
        out.with_suffix(".paths.csv").open("x", newline="") as stream,
    ):
        paths = csv.writer(stream, lineterminator="\n")
        paths.writerow(["test", "t_s", "x_m", "y_m", "yaw_deg"])
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "test",
                "end_x_m",
                "end_y_m",
                "net_yaw_deg",
                "endpoint_error_m",
                "max_tilt_deg",
                "delta_rmse_deg",
            ]
        )
        for c in CASES.values():
            row = simulate(c, paths)
            print(row, flush=True)
            writer.writerow(row)
            f.flush()
