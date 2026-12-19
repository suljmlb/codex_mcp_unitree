"""Private scoring for the carry across the aisle. No output to either controller."""

import math

import mujoco as mj
import numpy as np
from g1_demo.mac.support import visual_option
from skydive.scoring import Evaluator


class NavigationEvaluator(Evaluator):
    def __init__(self, model):
        super().__init__("navigation", model)
        self.paper = model.geom("green_a4").id
        self.barrel = model.geom("bottle_barrel").id
        self.bottle = set(np.flatnonzero(model.geom_bodyid == model.body("bottle").id))
        self.fingers = [
            {model.body(f"{side}_dex1_finger_link_{i}").id for i in (1, 2)}
            for side in ("left", "right")
        ]
        self.visible_groups = visual_option().geomgroup.copy()
        self.cameras = [
            (cam.id, math.tan(math.radians(cam.fovy[0]) / 2))
            for cam in (model.camera(n) for n in ("ego", "left_wrist_rgb", "right_wrist_rgb"))
        ]
        self.picked = self.sighted = self.carried = False
        self.carrying = False
        self.distance_at_sighting = None
        self.next_sample = 0.0

    def in_view(self, data):
        # Geometric evidence that a camera could see the sheet. A rendering
        # frustum alone would also count a sheet hidden behind the hand.
        hit = np.empty(1, dtype=np.int32)
        for camera, slope in self.cameras:
            origin = data.cam_xpos[camera]
            ray = data.geom_xpos[self.paper] - origin
            x, y, z = data.cam_xmat[camera].reshape(3, 3).T @ ray
            if z >= 0 or abs(x) > -z * slope * 640 / 360 or abs(y) > -z * slope:
                continue
            mj.mj_ray(self.model, data, origin, ray, self.visible_groups, 1, -1, hit)
            if hit[0] == self.paper:
                return True
        return False

    def observe(self, data):
        if self.carried or data.time < self.next_sample:
            return
        self.next_sample = data.time + 0.02
        pos = data.geom_xpos[self.barrel]
        start = self.model.body("bottle").pos
        if not self.carrying and (
            pos[2] < start[2] + 0.03 or np.linalg.norm(pos[:2] - start[:2]) > 0.3
        ):
            return
        contacts = set()
        for a, b in data.contact.geom:
            if a in self.bottle:
                contacts.add(self.model.geom_bodyid[b])
            if b in self.bottle:
                contacts.add(self.model.geom_bodyid[a])
        if not any(pair <= contacts for pair in self.fingers):
            # Ignore brief contact chatter. A lost grasp cannot earn walk credit.
            if self.carrying and data.time - self.last_grasp > 0.1:
                self.carrying = False
                self.distance_at_sighting = None
            return
        self.picked = self.carrying = True
        self.last_grasp = data.time
        distance = np.linalg.norm(data.body("pelvis").xpos[:2] - data.geom_xpos[self.paper, :2])
        if self.distance_at_sighting is None:
            if self.in_view(data):
                self.sighted = True
                self.distance_at_sighting = distance
        elif self.distance_at_sighting - distance >= 0.4:
            self.carried = True

    def result(self, data):
        barrel = data.geom(self.barrel)
        radius, half_height, _ = self.model.geom_size[self.barrel]
        axis = barrel.xmat.reshape(3, 3)[:, 2]
        base = barrel.xpos - half_height * axis
        paper = data.geom(self.paper)
        offset = paper.xmat.reshape(3, 3).T @ (base - paper.xpos)
        inside = np.all(np.abs(offset[:2]) + radius <= self.model.geom_size[self.paper, :2])
        supported = any({a, b} == {self.barrel, self.paper} for a, b in data.contact.geom)
        velocity = data.joint("bottle_free").qvel
        checks = {
            "Bottle grasped and lifted at pickup": self.picked,
            "Paper in camera view while holding the bottle": self.sighted,
            "Robot moved at least 40 cm closer while carrying the bottle": self.carried,
            "Whole bottle base supported on the paper": inside and supported,
            "Bottle upright and released": axis[2] > 0.985
            and not self.touching_robot(data, self.bottle),
            "Bottle at rest": np.linalg.norm(velocity[:3]) < 0.01
            and np.linalg.norm(velocity[3:]) < 0.1,
        }
        return dict(passed=all(checks.values()), checks={k: bool(v) for k, v in checks.items()})
