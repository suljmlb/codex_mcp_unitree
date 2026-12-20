"""Trusted setup only. Produce independent sensor, scene and optics variation."""

import math
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import numpy as np
from g1_demo.mac import scene
from g1_demo.mac.environments import catalog
from scipy.spatial.transform import Rotation
from skydive.fixtures import add_dial, add_drawer
from skydive.kitchen import add_bottle


def nominal_robot():
    """Use a different, fixed source for calibration. Strip everything except the mechanism."""
    pelvis = ET.parse(scene.DEFAULT_SCENE).find(".//body[@name='pelvis']")
    root = ET.fromstring('<mujoco><compiler angle="radian"/><worldbody/></mujoco>')
    for body in pelvis.iter("body"):
        body.attrib.pop("childclass", None)
        for child in list(body):
            if child.tag not in {"body", "joint", "freejoint", "inertial"}:
                body.remove(child)
    pelvis.set("pos", "0 0 0")
    root.find("worldbody").append(pelvis)
    return ET.tostring(root)


def streams(seed=None):
    if seed is None:
        seed = secrets.randbits(128)
    return seed, [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(3)]


def string(v):
    return " ".join(f"{x:.9g}" for x in v)


def shift(world, name, x, y):
    body = world.find(f"body[@name='{name}']")
    body.set("pos", string(np.fromstring(body.get("pos"), sep=" ") + [x, y, 0]))
    return body


def enclose_drawer(cabinet):
    # Keep the original lip height, width and handle clearance. The face
    # overlaps the frame by 2 mm on all sides with 1 mm running clearance.
    def panel(name, pos, size):
        cabinet.find(f".//geom[@name='drawer_{name}']").attrib.update(pos=pos, size=size)

    panel("front", ".20 0 .064", ".01 .144 .050")
    panel("case_bottom", "-.0155 0 .008", ".2045 .164 .008")
    for sign in (-1, 1):
        panel(f"case_side_{sign}", f"-.0155 {sign * 0.153} .099", ".2045 .011 .083")
        panel(f"tray_side_{sign}", f"0 {sign * 0.132} .069", ".17 .008 .041")
    # The thinner tray floor leaves 7 mm above the upright tin under the
    # fixed rail. The sliding side panels pass 2 mm below the rail.
    panel("tray_bottom", "0 0 .024", ".19 .14 .004")
    panel("tray_back", "-.18 0 .078", ".01 .14 .050")
    # A pale lining contrasts with both the wood front and the orange tin.
    for geom in cabinet.iter("geom"):
        if geom.get("name", "").startswith("drawer_tray_"):
            geom.set("rgba", ".78 .90 .96 1")
    top = cabinet.find("geom[@name='drawer_case_top']")
    rail = ET.SubElement(cabinet, "geom", top.attrib.copy())
    rail.attrib.update(name="drawer_case_rail", pos=".181 0 .147", size=".008 .142 .035")


def scene_tree(task, rng):
    rooms = catalog()
    source = rooms["countertop-transfer-seed0"].scene
    root = ET.parse(source).getroot()
    for k in ("meshdir", "texturedir"):
        compiler = root.find("compiler")
        compiler.set(k, str(source.parent / compiler.get(k, ".")))
    # Opposite slide axes give symmetric finger motion when the two joint
    # coordinates match. Couple each hand internally, leaving contacts free.
    equality = ET.SubElement(root, "equality")
    for side in ("left", "right"):
        ET.SubElement(
            equality,
            "joint",
            name=f"{side}_dex1_linkage",
            joint1=f"{side}_dex1_finger_joint_1",
            joint2=f"{side}_dex1_finger_joint_2",
            polycoef="0 1 0 0 0",
            solref="0.004 1",
        )
    world = root.find("worldbody")
    world.remove(world.find("body[@name='transfer_block']"))
    mat = world.find("body[@name='transfer_mat']")
    if task in ("bottle", "navigation"):
        add_bottle(root, world)
        if task == "navigation":
            # Across the aisle, out of view at spawn. Keep the whole A4 sheet on
            # the clear front strip of the counter, away from the sink and toaster.
            world.remove(mat)
            shift(world, "toaster_main_group_main", -0.30, 0)
            paper = ET.SubElement(
                world,
                "body",
                name="green_paper",
                pos=string([rng.uniform(2.32, 2.78), rng.uniform(-0.53, -0.47), 0.9201]),
            )
            ET.SubElement(
                paper,
                "geom",
                name="green_a4",
                type="box",
                group="2",
                size="0.1485 0.105 0.0001",
                rgba="0.035 0.84 0.12 1",
            )
            bottle = shift(world, "bottle", rng.uniform(0.01, 0.06), rng.uniform(-0.01, 0.02))
        else:
            # The mat and container have disjoint initial footprints on the island.
            mat.set("pos", string([rng.uniform(2.63, 2.81), rng.uniform(-2.36, -2.26), 0.922]))
            bottle = shift(world, "bottle", rng.uniform(-0.055, 0.05), rng.uniform(-0.066, 0.027))
        root.find(".//material[@name='tangerine']").set(
            "rgba", string([0.96, rng.uniform(0.18, 0.57), 0.06, 1])
        )
        # Vary vessel diameter while keeping its visual and collision parts aligned.
        scale = rng.uniform(0.89, 1.11)
        for geom in bottle.findall("geom[@type='cylinder']"):
            size = np.fromstring(geom.get("size"), sep=" ")
            geom.set("size", string([size[0] * scale, size[1]]))
        root.find(".//mesh[@name='bottle_taper']").set("scale", string([scale, scale, 1]))
        obj = bottle.find("geom[@name='bottle_barrel']")
    elif task == "drawer":
        world.remove(mat)
        add_drawer(world, rooms["drawer-opening-seed0"].scene)
        cabinet = shift(
            world, "practice_drawer_cabinet", rng.uniform(-0.02, 0.04), rng.uniform(-0.03, 0.015)
        )
        enclose_drawer(cabinet)
        obj = shift(world, "tin", rng.uniform(-0.05, 0.012), rng.uniform(-0.075, 0.025)).find(
            "geom"
        )
    elif task == "dial":
        world.remove(mat)
        add_dial(world)
        shift(world, "dial_unit", rng.uniform(-0.055, 0.16), rng.uniform(-0.06, 0.01))
        obj = world.find(".//geom[@name='dial_grip']")
        world.find(".//joint[@name='dial_angle']").set("damping", str(rng.uniform(0.009, 0.022)))
    else:
        raise ValueError("Unsupported fixture")
    obj.set("friction", string([rng.uniform(0.75, 1.35), 0.008, 0.0003]))
    obj.set("mass", str(float(obj.get("mass")) * rng.uniform(0.78, 1.24)))
    for light in world.iter("light"):
        light.set("diffuse", string(rng.uniform(0.18, 0.46, 3)))
        light.set("ambient", string(rng.uniform(0.2, 0.36, 3)))
        light.set("dir", string([*rng.uniform(-0.35, 0.35, 2), -1]))
    for camera in world.iter("camera"):
        if camera.get("name") not in ("ego", "left_wrist_rgb", "right_wrist_rgb"):
            continue
        camera.set(
            "pos", string(np.fromstring(camera.get("pos"), sep=" ") + rng.normal(0, 0.002, 3))
        )
        camera.set("fovy", str(float(camera.get("fovy")) + rng.uniform(-1.5, 1.5)))
        pose = Rotation.from_rotvec(rng.normal(0, 0.012, 3))
        camera.set(
            "xyaxes",
            string(pose.apply(np.fromstring(camera.get("xyaxes"), sep=" ").reshape(2, 3)).ravel()),
        )
    # No pose or orientation sensors exist in this plant.
    sensors = root.find("sensor")
    sensors.clear()
    for kind in ("gyro", "accelerometer"):
        ET.SubElement(sensors, kind, name=kind, site="imu_in_pelvis")
    return root


def load(task, rng):
    root = scene_tree(task, rng)
    with TemporaryDirectory() as tmp:
        filename = Path(tmp) / "world.xml"
        ET.ElementTree(root).write(filename)
        model = scene.load(filename)
    model.vis.quality.offsamples = 2
    spawn = (
        2.703 + rng.uniform(-0.025, 0.025),
        -1.811 + rng.uniform(0.0, 0.018),
        -math.pi / 2 + rng.uniform(-0.06, 0.06),
        0.0,
    )
    return model, spawn
