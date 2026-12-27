"""Free-base, free-object G1 test arena. No ROS, SDK, motor I/O or model calls.

Reuses the project's System 0 Balance/Walk ONNX runner, the packaged vendor
robot and its upper-body interpolator. Robot and can have no welds or supports.
A simulation result can reject a proposed motion. It cannot authorize one.
"""

import importlib.util
import math
import os
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np
from can_arm import ANKLES, ARM_KP, MODEL, feet
from guard_check import real_interpolation
from prepare import POLICY
from task_guard import ACTIVE, PARK
from transfer import Transfer
from vision import ROOT, check


def policy_module():
    path = ROOT / "system0.py"
    if not path.is_file():
        path = ROOT.parent / "scripts/system0.py"
    spec = importlib.util.spec_from_file_location("g1_standing_policy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S0 = policy_module()
NAMES = tuple(n + "_joint" for n in S0.NAMES + S0.DEX3_NAMES)
INDEX = np.array([NAMES.index(k) for k in ACTIVE])
# Match the packaged gear_wbc body gains and G1ThreeFingerHand sender rather
# than the stronger finger servos in the historical bottle simulation.
KP = np.r_[S0.KP[:15], ARM_KP, ARM_KP, ([2.0] + [1.0] * 6) * 2]
KD = np.r_[S0.KD[:15], ([5.0, 5.0, 2.0, 2.0, 2.0, 2.0, 2.0]) * 2, ([0.5] + [0.2] * 6) * 2]


def numbers(values):
    return " ".join(str(float(v)) for v in values)


def arena(
    vendor,
    bench,
    pick,
    *,
    friction=0.6,
    loss=0.1,
    mass=0.014,
    empty=False,
    table=True,
    mount=(0.0576235, 0.01753, 0.41987),
    pitch=0.8307767239493009,
    fov=42.0,
    rehearsal=None,
):
    root = ET.parse(vendor / MODEL).getroot()
    if rehearsal:
        rehearsal.trim(root, vendor / MODEL)
    room = root.find("worldbody")
    root.find("compiler").set("meshdir", str((vendor / MODEL).resolve().parent / "meshes"))
    finger = root.find("default/default[@class='finger_motor']/joint")
    finger.set("frictionloss", str(loss))
    ET.SubElement(
        root, "option", timestep=".002", integrator="implicitfast", cone="elliptic", impratio="10"
    )
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", offwidth="960", offheight="720")
    ET.SubElement(
        visual, "headlight", ambient=".7 .7 .7", diffuse=".4 .4 .4", specular=".05 .05 .05"
    )
    torso = room.find(".//body[@name='torso_link']")
    ET.SubElement(
        torso,
        "camera",
        name="head",
        pos=numbers(mount),
        xyaxes=numbers([0, -1, 0, math.sin(pitch), 0, math.cos(pitch)]),
        fovy=str(fov),
    )

    def geom(parent, **kw):
        return ET.SubElement(parent, "geom", **kw)

    geom(room, name="floor", type="plane", size="2 2 .01", rgba=".35 .35 .35 1")
    z = bench["z"]
    if table:
        edge = bench["page"][0] - 0.13
        geom(
            room,
            name="table",
            type="box",
            pos=numbers([edge + 0.35, 0, z - 0.025]),
            size=".35 .5 .025",
            solref=".006 1",
            rgba=".65 .6 .6 1",
        )
        for dz, size, color in [
            (0.0001, ".105 .1485 .0001", "1 1 1 1"),
            (0.0003, ".097 .1405 .0001", ".01 .6 .10 1"),
        ]:
            geom(
                room,
                type="box",
                pos=numbers([*bench["page"], z + dz]),
                size=size,
                rgba=color,
                contype="0",
                conaffinity="0",
            )
    if table and not empty:
        r, h = bench["radius"], bench["height"]
        can = ET.SubElement(room, "body", pos=numbers([*pick, z + h / 2]), name="can")
        ET.SubElement(can, "freejoint", name="can_free")
        inertia = mass * (r * r / 2 + h * h / 12)
        ET.SubElement(
            can,
            "inertial",
            pos="0 0 0",
            mass=str(mass),
            diaginertia=numbers([inertia, inertia, mass * r * r]),
        )
        geom(
            can,
            name="can",
            type="cylinder",
            size=numbers([r, h / 2]),
            mass=str(mass),
            solref=".006 1",
            priority="1",
            friction=f"{friction} .002 .0001",
            condim="4",
            rgba=".85 .025 .01 1",
        )
        for sign in (-1, 1):
            geom(
                can,
                type="cylinder",
                pos=numbers([0, 0, sign * (h / 2 - 0.0019)]),
                size=numbers([r + 0.0001, 0.002]),
                rgba=".74 .74 .74 1",
                contype="0",
                conaffinity="0",
            )
        geom(
            can,
            type="cylinder",
            size=numbers([r + 0.0001, 0.004]),
            rgba=".98 .98 .98 1",
            contype="0",
            conaffinity="0",
        )
    model = mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    check(
        model.nu == (43 - len(rehearsal.removed) if rehearsal else 43)
        and model.ncam == 1
        and model.neq == model.nmocap == model.opt.disableflags == 0
        and model.opt.gravity[2] == -9.81
        and not model.body_gravcomp.any()
        and model.joint("floating_base_joint").type[0] == mj.mjtJoint.mjJNT_FREE,
        "Unexpected physics constraints",
    )
    return model


def driver(model, rehearsal=None):
    names = tuple(n for n in NAMES if not rehearsal or n not in rehearsal.removed)
    indices = [model.joint(n).id for n in names]
    lo, hi = model.jnt_range[indices].T.copy()
    if "left_shoulder_roll_joint" in names:
        lo[names.index("left_shoulder_roll_joint")] = 0.19
    if "right_shoulder_roll_joint" in names:
        hi[names.index("right_shoulder_roll_joint")] = -0.19
    return SimpleNamespace(
        rehearsal=rehearsal,
        names=names,
        upper_names=names[15:],
        upper=list(range(15, len(names))),
        lo=lo,
        hi=hi,
        epoch="virtual-wbc",
        session="virtual-head",
        mode="sim",
        with_hands=rehearsal is None,
    )


class Arena:
    def __init__(self, vendor, bench, pick, *, initial=None, **kwargs):
        self.bench = bench
        self.vendor = Path(vendor)
        m = self.m = arena(self.vendor, bench, pick, **kwargs)
        d = self.d = mj.MjData(m)
        self.rehearsal = kwargs.get("rehearsal")
        self.driver = driver(m, self.rehearsal)
        self.side = self.rehearsal.side if self.rehearsal else "left"
        names = self.driver.names
        self.full_indices = np.array([NAMES.index(n) for n in names])
        self.kp, self.kd = KP[self.full_indices], KD[self.full_indices]
        if os.getenv("G1_NATIVE_TREE"):
            from native_engine import PhysicsPolicy

            self.gear = PhysicsPolicy(self)
        else:
            self.gear = S0.SonicGear(self.vendor / POLICY)
        ids = np.array([m.joint(n).id for n in names])
        self.q = m.jnt_qposadr[ids]
        self.v = m.jnt_dofadr[ids]
        self.act = np.array([m.actuator(n[:-6]).id for n in names])
        check(np.array_equal(m.actuator_trnid[self.act, 0], ids), "Motor layout mismatch")
        self.ctrl = np.r_[S0.REST, [PARK.get(n, 0.0) for n in names[15:]]]
        if initial is not None:
            self.ctrl[15:] = initial
        d.qpos[self.q] = self.ctrl
        mj.mj_forward(m, d)
        d.qpos[:3] += np.array([0.0043, -0.001, 0.035]) - feet(d).mean(axis=0)
        mj.mj_forward(m, d)
        self.pelvis = d.body("pelvis")
        self.clock = SimpleNamespace(monotonic=lambda: 9.0)
        self.interp = real_interpolation(self.vendor, self.clock, self.ctrl[15:])
        self.effort = np.zeros(len(names))
        for _ in range(160):
            self.advance()
        self.origin = feet(d)
        self.yaw = math.atan2(self.pelvis.xmat[3], self.pelvis.xmat[0])
        self.base = self.ctrl[15:].copy()
        check(
            np.max(abs(self.origin.mean(axis=0) - [0, 0, 0.035])) < 0.003,
            "Unstable simulated start",
        )

    def state(self):
        return dict(
            q=self.d.qpos[self.q].copy(),
            dq=self.d.qvel[self.v].copy(),
            action=self.ctrl.copy(),
            tau_est=self.effort.copy(),
            floating_base_pose=self.d.qpos[:7].copy(),
        )

    def policy_inputs(self):
        # Only the fixed-width ONNX input has nominal slots for absent joints.
        # The plant, actuator commands, guards and records use actual simulated joints.
        q = self.d.qpos[self.q]
        dq = self.d.qvel[self.v]
        if not self.rehearsal:
            return q, dq
        full = np.array([PARK.get(n, 0.0) for n in NAMES])
        velocity = np.zeros(43)
        full[self.full_indices], velocity[self.full_indices] = q, dq
        return full, velocity

    def advance(self, upper=None, *, navigation=None):
        d = self.d
        if upper is not None:
            t = 10 + d.time
            self.clock.monotonic = lambda: t
            self.interp.set_goal(
                dict(
                    target_time=t + 0.04,
                    target_upper_body_pose=upper,
                    interpolation_garbage_collection_time=t - 0.04,
                )
            )
            self.ctrl[15:] = self.interp.get_action(t)["target_upper_body_pose"]
        q, dq = self.policy_inputs()
        self.ctrl[:15] = self.gear.act(
            q[:29],
            dq[:29],
            d.qvel[3:6],
            self.pelvis.xmat[6:9],
            [0.0, 0.0, 0.0] if navigation is None else navigation,
        )
        self.integrate()
        check(navigation is not None or not self.gear.walking, "Unexpected navigation")

    def integrate(self):
        m, d = self.m, self.d
        for _ in range(10):
            self.effort = self.kp * (self.ctrl - d.qpos[self.q]) - self.kd * d.qvel[self.v]
            d.ctrl[self.act] = self.effort
            mj.mj_step(m, d)
        check(
            self.pelvis.xmat[8] > math.cos(math.radians(10)) and not d.warning.number.any(),
            "Unstable simulated stance",
        )

    def render(self, renderer):
        renderer.update_scene(self.d, camera="head")
        return renderer.render()[:, :, ::-1].copy()

    def path(self, profile):
        check(not self.rehearsal, "Reduced model is live simulation only")
        return Transfer(
            self.driver,
            dict(profile, epoch=self.driver.epoch, camera=self.driver.session),
            self.base.tolist(),
        )

    def contacts(self):
        other = set()
        digits = set()
        feet_down = set()
        support = False
        pressure = palm = 0.0
        for i, con in enumerate(self.d.contact):
            names = {
                self.m.geom(j).name or self.m.body(self.m.geom_bodyid[j]).name for j in con.geom
            }
            if "floor" in names and names.intersection(ANKLES):
                feet_down.update(names.intersection(ANKLES))
            elif names == {"table", "can"}:
                support = True
                f = np.zeros(6)
                mj.mj_contactForce(self.m, self.d, i, f)
                pressure += abs(f[0])
            elif "can" in names:
                part = next(iter(names - {"can"}))
                if part == self.side + "_wrist_yaw_link" and any(
                    self.m.geom_type[j] == mj.mjtGeom.mjGEOM_MESH
                    and self.m.mesh(self.m.geom_dataid[j]).name == self.side + "_hand_palm_link"
                    for j in con.geom
                ):
                    f = np.zeros(6)
                    mj.mj_contactForce(self.m, self.d, i, f)
                    palm += abs(float(f[0]))
                elif part.startswith(self.side + "_hand_"):
                    digits.add(part.split("_")[2])
                else:
                    other.add(part)
            else:
                other.add("+".join(sorted(names)))
        return feet_down, digits, other, support, pressure, palm

    def replay(self, path, *, loaded, observer=None, settle=3.1, wait=1.5):
        """Measure at 50 Hz including the same lag, grip and clearance checks as the client."""
        bench = self.bench
        maxerr = {}
        start = self.d.time
        trace = []
        contacts = []
        wrong = set()
        hand_samples = []
        closure = []
        lower = []
        phases = []
        min_lift = 1.0
        max_lift = -1.0
        palm = tilt = drift = pressure = effort = yaw = hand_lag = echo = reopen = 0.0
        waiting_supported = True
        min_digits = 3
        table_at_release = False
        cleared = True
        plant = True
        current = None
        can = self.d.body("can") if loaded else None
        pause = 0.0
        for i in range(math.ceil((path.duration + settle + (wait if loaded else 0)) * 50)):
            t = i / 50 - pause
            phase, goal, held = path.sample(t)
            if loaded and phase == "lower" and held >= 0.4 and pause < wait:
                pause = round(pause + 0.02, 2)
            target = np.asarray(goal)
            yaw = max(
                yaw,
                abs(math.degrees(math.atan2(self.pelvis.xmat[3], self.pelvis.xmat[0]) - self.yaw)),
            )
            actual = self.d.qpos[self.q[15:]]
            e = np.maximum(abs(target - self.ctrl[15:]), abs(target - actual))
            maxerr[phase] = max(maxerr.get(phase, 0), float(max(e[:14])))
            hand_lag = max(hand_lag, float(max(e[14:])))
            echo = max(echo, float(max(abs(target - self.ctrl[15:]))))
            q_hand = self.d.qpos[self.q[INDEX[7:]]]
            if phase == "release" and held > 0.6:
                reopen = max(
                    reopen, float(max(abs(q_hand - path.profile["poses"]["home"]["measured"][7:])))
                )
            if phase == "close" and held >= 0.40:
                closure.append(q_hand)
            if phase == "lower" and len(lower) < 10:
                lower.append(q_hand)
            if phase in ("lift", "carry", "lower") or (phase == "close" and held >= 0.65):
                hand_samples.append(q_hand)
                phases.append(phase)
            effort = max(effort, float(max(abs(self.effort[29:]))))
            feet_down, digits, wrong_now, support, force, palm_force = self.contacts()
            palm = max(palm, palm_force)
            wrong.update(wrong_now)
            plant = plant and len(feet_down) == 2
            drift = max(drift, float(np.max(np.linalg.norm(feet(self.d) - self.origin, axis=1))))
            if loaded:
                up = math.degrees(math.acos(np.clip(can.xmat[-1], -1, 1)))
                tilt = max(tilt, up)
                lift = can.xpos[2] - bench["z"] - bench["height"] / 2
                max_lift = max(max_lift, float(lift))
                if phase == "carry":
                    min_lift = min(min_lift, float(lift))
                if phase in ("lift", "carry", "lower"):
                    min_digits = min(
                        min_digits, len(digits.intersection({"thumb", "middle", "index"}))
                    )
                    if "thumb" not in digits or not digits.intersection({"middle", "index"}):
                        contacts.append(i)
                if phase == "release" and current != "release":
                    table_at_release = support
                if phase == "lower" and held >= 0.40:
                    pressure = max(pressure, float(force))
                    waiting_supported = waiting_supported and support
                if t >= path.duration:
                    cleared = cleared and not digits and support
            if observer:
                observer(self, i / 50, phase, held)
            if i % 5 == 0:
                trace.append([i / 50, phase, *list(map(float, can.xpos))] if loaded else [t, phase])
            current = phase
            self.advance(goal)
        check(abs(self.d.time - start - len(range(i + 1)) * 0.02) < 1e-5, "Physics clock drift")
        self.phases = phases
        result = dict(
            lower_rad=np.median(lower, axis=0).tolist() if lower else [],
            duration_s=path.duration,
            arm_error_rad=maxerr,
            echo_rad=echo,
            hand_error_rad=hand_lag,
            yaw_deg=yaw,
            reopen_rad=reopen,
            closure_rad=np.median(closure, axis=0).tolist() if closure else [],
            peak_finger_effort_nm=effort,
            feet_planted=plant,
            foot_drift_m=drift,
            unexpected_contacts=sorted(wrong),
        )
        if loaded:
            result.update(
                min_carry_m=min_lift,
                peak_lift_m=max_lift,
                max_can_tilt_deg=tilt,
                min_digits=min_digits,
                contact_gaps=len(contacts),
                supported_release=table_at_release and waiting_supported,
                peak_palm_n=palm,
                peak_support_n=pressure,
                final_xyz=can.xpos.tolist(),
                clear_and_stable=cleared,
            )
        return result, np.asarray(hand_samples), trace
