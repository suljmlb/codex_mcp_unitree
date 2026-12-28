"""Stationary arm tracking in local MuJoCo only. No physical transport."""

import json
import math
import sys
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))

import cv2
import mujoco as mj
import numpy as np
from can_arm import ANKLES, feet
from can_sim import NAMES, Arena
from gear_ros import orientation
from task_guard import REST_ARMS
from tracking import CASES, JOINTS, write_run
from vision import check


class NoDex3:
    """Remove both hands from the virtual plant, using the kit's proxy wrist inertia."""

    side = "left"
    removed = set(NAMES[29:])

    def trim(self, root, path):
        reference = ET.parse(path.with_name("g1_29dof_old.xml"))
        for side in ("left", "right"):
            query = f".//body[@name='{side}_wrist_yaw_link']"
            wrist = root.find(query)
            wrist.remove(wrist.find("inertial"))
            wrist.insert(0, reference.find(query).find("inertial"))
            for part in list(wrist):
                if part.tag == "body" or part.get("mesh") == side + "_hand_palm_link":
                    wrist.remove(part)
        for section in ("actuator", "sensor"):
            group = root.find(section)
            for item in list(group):
                if item.get("joint") in self.removed:
                    group.remove(item)
        check(len(root.find("actuator")) == 29, "Unexpected actuator layout")


def trajectory(case, base, t):
    # Smooth virtual reach, hold and return. The neutral elbow is bent.
    side, kind = CASES[case]
    i = 0 if side == "left" else 7
    goal = base.copy()
    if kind == "raise":
        goal[i + 1] = math.radians(94 if side == "left" else -94)
        goal[i + 3] = math.radians(77)
    else:
        for j in (0, 7):
            goal[j] = math.radians(-82)
            goal[j + 3] = math.radians(76)
    u = max(0, min(1, (t - 1) / 2, (7 - t) / 2))
    return base + (goal - base) * (u**3 * (10 - 15 * u + 6 * u * u))


def arena_for(tree):
    a = Arena(
        tree / "original",
        {"z": 0},
        None,
        table=False,
        rehearsal=NoDex3(),
        initial=[REST_ARMS.get(n, 0) for n in NAMES[15:29]],
    )
    check(tuple(a.driver.names) == tuple(j + "_joint" for j in JOINTS), "Wrong joint order")
    check(a.m.nu == 29 and a.m.nq == 36, "Expected free-base G1 with no hands")
    return a


def run(a, case):
    frames, rows = [], []
    origin = feet(a.d)
    side, kind = CASES[case]
    wrists = [a.d.body(s + "_wrist_yaw_link") for s in ("left", "right") if side in (s, "both")]
    start = np.array([w.xpos for w in wrists])
    for step in range(400):
        target = trajectory(case, a.base, step / 50)
        check(
            np.all(target >= a.driver.lo[15:]) and np.all(target <= a.driver.hi[15:]),
            "Invalid virtual target",
        )
        a.advance(upper=target)
        mj.mj_forward(a.m, a.d)
        check(not a.gear.walking and np.isfinite(a.d.qpos).all(), "Invalid simulation state")
        tilt = orientation(a.d.qpos[:7])[1]
        drift = np.linalg.norm((feet(a.d) - origin)[:, :2], axis=1).max()
        down = a.contacts()[0]
        delta = (np.array([w.xpos for w in wrists]) - start).mean(axis=0)
        rows.append(
            dict(
                t=(step + 1) / 50,
                ref=np.degrees(a.ctrl).round(5).tolist(),
                actual=np.degrees(a.d.qpos[a.q]).round(5).tolist(),
                tilt=round(tilt, 5),
                drift=round(1000 * drift, 4),
                contact=all(link in down for link in ANKLES),
                wrist=np.round(delta * 1000, 3).tolist(),
            )
        )
        if step % 3 == 0:
            frames.append(a.d.qpos.copy())
    return rows, frames


@contextmanager
def studio(a, case, output):
    side, kind = CASES[case]
    camera = mj.MjvCamera()
    mj.mjv_defaultCamera(camera)
    camera.lookat[:] = [0, 0, 0.68]
    camera.azimuth = 180 + (15 if kind == "raise" else 32) * (1 if side == "left" else -1)
    camera.elevation = -10
    camera.distance = 2.1
    opt = mj.MjvOption()
    opt.geomgroup[0] = 0
    opt.sitegroup[:] = 0
    # Appearance only. Draw the model's visual meshes and a neutral studio floor.
    a.m.geom("floor").group[0] = 2
    a.m.geom("floor").rgba[:] = [0.74, 0.79, 0.87, 1]
    a.m.geom("floor").size[:2] = [20, 20]
    a.m.vis.headlight.ambient[:] = [0.54, 0.56, 0.61]
    a.m.vis.headlight.diffuse[:] = [0.58, 0.58, 0.58]
    a.m.vis.headlight.specular[:] = [0.22, 0.22, 0.22]
    for i in range(a.m.ngeom):
        geom = a.m.geom(i)
        if geom.group[0] != 1:
            continue
        name = a.m.body(geom.bodyid[0]).name
        if (side == "both" or name.startswith(side + "_")) and any(
            w in name for w in ("shoulder", "elbow", "wrist")
        ):
            geom.rgba[:] = [0.27, 0.42, 0.98, 1]
        elif geom.rgba[0] > 0.5:
            geom.rgba[:] = [0.88, 0.9, 0.96, 1]
        else:
            geom.rgba[:] = [0.14, 0.17, 0.25, 1]
    with mj.Renderer(a.m, height=480, width=640) as renderer:

        def draw(data, index):
            renderer.update_scene(data, camera=camera, scene_option=opt)
            scene = renderer.scene
            mj.mjv_initGeom(
                scene.geoms[scene.ngeom],
                mj.mjtGeom.mjGEOM_BOX,
                np.array([0.02, 20.0, 6.0]),
                np.array([-4.0, 0.0, 3.0]),
                np.eye(3).ravel(),
                np.array([0.53, 0.60, 0.73, 1], dtype=np.float32),
            )
            scene.ngeom += 1
            for axis in (0, 1):
                for j in range(-18, 19):
                    pos = [0.0, 0.0, 0.0003]
                    pos[axis] = j * 0.25
                    size = [6.0, 6.0, 0.00025]
                    size[axis] = 0.0008
                    mj.mjv_initGeom(
                        scene.geoms[scene.ngeom],
                        mj.mjtGeom.mjGEOM_BOX,
                        np.array(size),
                        np.array(pos),
                        np.eye(3).ravel(),
                        np.array([0.56, 0.63, 0.76, 1], dtype=np.float32),
                    )
                    scene.ngeom += 1
            img = renderer.render()
            check(
                cv2.imwrite(
                    str(output / f"{index}.jpg"), img[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 91]
                ),
                "Cannot write simulation image",
            )

        yield draw


def render(a, case, frames, output):
    with studio(a, case, output) as draw:
        for index, pose in enumerate(frames):
            a.d.qpos[:] = pose
            mj.mj_forward(a.m, a.d)
            draw(a.d, index)


def simulate(tree, case, output, revision):
    a = arena_for(tree)
    rows, frames = run(a, case)
    render(a, case, frames, output)
    write_run(output, case, rows, "simulation", revision, build=tree.name, frames=len(frames))


if __name__ == "__main__":
    from native_worker import activate

    tree = Path(sys.argv[1]).resolve(strict=True)
    activate(tree)
    receipt = json.loads((tree / "simulation.json").read_text())
    check(receipt["build"] == tree.name and receipt["complete"], "Missing matching native checks")
    simulate(tree, sys.argv[2], Path(sys.argv[3]), sys.argv[4])
