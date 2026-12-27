"""Head-referenced, fixed-stance can planning on the pinned G1 mechanism.

All angles are radians. The base translation reported by the real G1 is
zero. Reconstruct the frame from both flat feet, the IMU and the joint
encoders. Never use simulated object state for planning on a live machine.
"""

import math
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np
from gear_ros import bounded
from one_arm import joints, rehearsal
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from task_guard import ACTIVE, PARK
from transfer import distance
from vision import check

MODEL = Path("decoupled_wbc/control/robot_model/model_data/g1/g1_29dof_with_hand.xml")
WRIST = "left_wrist_yaw_link"
ANKLES = ("left_ankle_roll_link", "right_ankle_roll_link")
# Measured in the wrist yaw link. Derived from the space between the
# unflexed thumb and index/middle collision meshes around a 66 mm can.
OFFSET = np.array([0.124, -0.060, 0.0])
# G1 gear_wbc MOTOR_KP in g1_29dof_gear_wbc.yaml, in named arm order.
ARM_KP = np.array([100.0, 100.0, 40.0, 40.0, 20.0, 20.0, 20.0])
# Left hand, thumb 0-2, index 0-1, middle 0-1. No right-hand sign remapping.
WRAP = np.deg2rad([0.0, 22.0, 65.0, -23.0, -85.0, -23.0, -85.0])


def feet(data):
    return np.array([data.body(name).xpos for name in ANKLES])


def camera_pose(data):
    # The nominal housing pose is a consistency check. The planar map itself
    # comes from the four printed corners, not a hardcoded focal length.
    torso = data.body("torso_link")
    r = torso.xmat.reshape(3, 3)
    origin = torso.xpos + r @ np.array([0.0576235, 0.01753, 0.41987])
    pitch = 0.8307767239493009
    c, s = math.cos(pitch), math.sin(pitch)
    return origin, r @ np.array([[0.0, -s, c], [-1.0, 0.0, 0.0], [0.0, -c, -s]])


def stance(model, names, state, *, size=43):
    """FK in the foot-centred frame, removing the IMU's arbitrary heading."""
    data = mj.MjData(model)
    check(len(names) == len(set(names)) == model.nu == size, "Motor layout mismatch")
    for name, value in zip(names, bounded(state["q"], model.nu)):
        data.joint(name).qpos[0] = value
    base = data.joint("floating_base_joint").qpos
    base[:3] = 0
    quat = bounded(state["floating_base_pose"], 7)[3:]
    check(0.98 < np.linalg.norm(quat) < 1.02, "Invalid IMU orientation")
    rotation = Rotation.from_quat(np.roll(quat, -1))
    base[3:] = np.roll(rotation.as_quat(), 1)
    mj.mj_forward(model, data)
    a, b = feet(data)
    heading = math.atan2(b[0] - a[0], a[1] - b[1])
    base[3:] = np.roll((Rotation.from_euler("z", -heading) * rotation).as_quat(), 1)
    mj.mj_forward(model, data)
    a, b = feet(data)
    check(
        0.16 < a[1] - b[1] < 0.35 and abs(a[2] - b[2]) < 0.009,
        "Verify flat, level and aligned feet",
    )
    for name in ANKLES:
        r = data.body(name).xmat.reshape(3, 3)
        check(
            r[2, 2] > 0.998 and r[0, 0] > 0.988, "Require parallel, planted feet facing the table"
        )
    # Contact spheres in the supplied model have z=-30 mm and radius 5 mm.
    base[:3] = -(a + b) / 2 + np.array([0.0, 0.0, 0.035])
    mj.mj_forward(model, data)
    return data


def state_row(driver, state):
    return {name: float(state["action"][driver.names.index(name)]) for name in driver.upper_names}


def require_park(driver, state):
    action = state_row(driver, state)
    spec = rehearsal(driver)
    check(
        all(
            abs(action[k] - v) < 0.008 for k, v in PARK.items() if not spec or k not in spec.removed
        ),
        "Return to the verified camera pose first",
    )
    hands = [driver.names.index(n) for n in driver.upper_names if "_hand_" in n]
    check(
        max(abs(float(state["action"][i])) for i in hands) < 0.008
        and max(abs(float(state["q"][i])) for i in hands) < 0.125,
        "All fitted hands must be open and unloaded",
    )


class Planner:
    def __init__(self, vendor, driver, state, *, measured=True):
        spec = rehearsal(driver)
        arm, hand, self.sign = joints(driver)
        self.wrist = spec.side + "_wrist_yaw_link" if spec else WRIST
        self.offset = OFFSET * [1, self.sign, 1]
        if spec:
            check(not measured, "Reduced geometry is for interactive simulation only")
            root = ET.parse(vendor / MODEL).getroot()
            spec.trim(root, vendor / MODEL)
            self.m = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        else:
            self.m = mj.MjModel.from_xml_path(str(vendor / MODEL))
            check(self.m.nu == 43, "Need 43 named motors")
        self.d = stance(self.m, driver.names, state, size=43 - len(spec.removed) if spec else 43)
        self.camera = camera_pose(self.d) if measured else None
        self.q = np.array([self.m.joint(n).qposadr[0] for n in arm])
        self.dof = np.array([self.m.joint(n).dofadr[0] for n in arm])
        self.limits = np.array(
            [(driver.lo[driver.names.index(n)], driver.hi[driver.names.index(n)]) for n in arm]
        ).T
        self.driver = driver
        self.start = state_row(driver, state)
        self.measured = [float(state["q"][driver.names.index(n)]) for n in arm + hand]
        self.initial = self.d.qpos.copy()

    def inverse(self, point, rotation, prior):
        """Seven-joint IK with a small continuity cost and strict Cartesian residual."""
        model, data = self.m, self.d
        wrist = data.body(self.wrist)

        def residual(angles):
            data.qpos[self.q] = angles
            mj.mj_kinematics(model, data)
            r = wrist.xmat.reshape(3, 3)
            return np.r_[
                wrist.xpos + r @ self.offset - point,
                0.14 * (r - rotation).ravel(),
                0.003 * (angles - prior),
            ]

        lo, hi = self.limits
        lower = lo + 0.01
        upper = hi - 0.01
        if self.sign == 1:
            lower[1] = max(lower[1], 0.204)
        else:
            upper[1] = min(upper[1], -0.204)
        solution = least_squares(
            residual, np.clip(prior, lower, upper), bounds=(lower, upper), gtol=1e-9, max_nfev=80
        )
        error = residual(solution.x)
        check(
            solution.success
            and np.linalg.norm(error[:3]) < 0.0015
            and np.linalg.norm(error[3:12]) < 0.003,
            "No accurate wrist solution at this placement",
        )
        mj.mj_forward(model, data)
        # The shipped WBC sends positions with no arm feed-forward torque.
        # Predict quasi-static sag from the pinned inertias, then simulate
        # the resulting *commands*, including lower-body balancing and lag.
        target = solution.x + data.qfrc_bias[self.dof] / ARM_KP
        check(
            np.all((lo + 0.001 <= target) & (target <= hi - 0.001)),
            "Gravity correction outside arm limits",
        )
        return solution.x, target

    def solve(self, bench, scene, landing, fixture, effort_cap, yaw_deg=12.0, grasp_offset=0.0):
        check(not rehearsal(self.driver), "Reduced model cannot use measured transfers")
        check(0 <= grasp_offset <= 0.020, "Excessive grasp height")
        check(5 <= yaw_deg <= 15 and 0 < effort_cap <= 1.4, "Invalid grasp setting")
        drop = np.asarray(landing)
        check(
            drop.shape == (2,)
            and np.all(np.isfinite(drop))
            and np.all(abs(drop - bench["page"]) <= [0.042, 0.082]),
            "Need a landing well inside the A4 sheet",
        )
        check(
            0.324 <= drop[0] <= 0.376 and -0.025 <= drop[1] <= 0.060,
            "Landing outside validated arm workspace",
        )
        check(
            0.105 < scene["pick"][1] - drop[1] < 0.23, "Insufficient separation or excessive carry"
        )
        self.d.qpos[:] = self.initial
        pickup = np.r_[scene["pick"], bench["z"] + bench["height"] / 2 + grasp_offset]
        # Small allowance for the nominal torso shift during a one-arm reach.
        # Every new proposed path must also pass the full free-body simulation.
        pickup = pickup + np.array([0.004, -0.005, 0])
        lower = np.r_[drop, pickup[2] - 0.0055]
        rotation = Rotation.from_euler("z", yaw_deg, degrees=True).as_matrix()
        side = 0.095 * rotation[:, 1]
        lift = np.array([0, 0, 0.052])
        poses = {}

        def save(name, goal, measured):
            poses[name] = dict(
                goal=list(map(float, goal)), measured=list(map(float, measured)), effort=[0.0] * 7
            )

        start = np.array([self.start[n] for n in ACTIVE])
        save("home", start, self.measured)
        prior = np.array(self.measured[:7])
        for name, point in [
            ("approach", pickup + side),
            ("reach", pickup),
            ("lift", pickup + lift),
            ("carry", lower + lift),
            ("lower", lower),
            ("clear", lower + side),
        ]:
            prior, arm = self.inverse(point, rotation, prior)
            save(name, np.r_[arm, start[7:]], np.r_[prior, self.measured[7:]])
            if name == "reach":
                # The contact simulation replaces the predicted closure.
                save("closed", np.r_[arm, WRAP], np.r_[prior, WRAP])
        check(
            distance(poses["home"]["goal"][:7], poses["approach"]["goal"][:7]) < 1.75,
            "Excessive initial movement",
        )
        return dict(
            source="rgb-simulation",
            bench=bench,
            scene=scene,
            landing=drop.tolist(),
            yaw_deg=yaw_deg,
            grasp_offset=grasp_offset,
            fixture=fixture,
            poses=poses,
            camera=self.driver.session,
            epoch=self.driver.epoch,
            hand_effort_cap=effort_cap,
        )
