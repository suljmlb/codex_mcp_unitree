"""Standalone G1 control worker. Input is one fixed sensor packet per 2 ms tick.

This process owns a nominal, robot-only kinematic tree and two SONIC-Gear ONNX
networks. It has no simulator handle, scene description, renderer or scorer.
"""

import math
import struct
import sys
from pathlib import Path

import mujoco as mj
import numpy as np
import onnxruntime as ort
from scipy.spatial.transform import Rotation

# opcode, side or arm joint, axis, frame, magnitude, q[29], dq[29], body
# gyro[3], accelerometer[3], two gripper motor positions and velocities.
INPUT = struct.Struct("<4Bd68f")
# status, walking, 15 lower torques, 14 arm targets, 14 arm feedforward
# torques, two gripper efforts, x/y/yaw/height, IMU attitude and heading error
OUTPUT = struct.Struct("<BB54f")
# Dex3 replaces two linear coordinates with 14 rotary encoders, in radians.
# Keep the 29-joint policy input and the Dex1 wire format unchanged.
DEX3_INPUT = struct.Struct("<4B7d92f")
DEX3_OUTPUT = struct.Struct("<BB66f")
IDLE, ACTIVE, REJECTED, FALL = range(4)
NONE, ARM, JOG, GRIP, TRAVEL, NEUTRAL, STOP, ZERO, FINGER, HAND = range(10)
SIDES = ("left", "right")
# Explicit channel names. The MuJoCo tree lists middle before index on both
# sides, while Unitree's XR example orders the right hand differently.
DEX3_NAMES = tuple(
    f"{side}_hand_{digit}_{i}"
    for side, digits in (
        ("left", ("thumb", "middle", "index")),
        ("right", ("thumb", "index", "middle")),
    )
    for digit in digits
    for i in range(3 if digit == "thumb" else 2)
)
LEGS = ("hip_pitch", "hip_roll", "hip_yaw", "knee", "ankle_pitch", "ankle_roll")
ARMS = (
    "shoulder_pitch",
    "shoulder_roll",
    "shoulder_yaw",
    "elbow",
    "wrist_roll",
    "wrist_pitch",
    "wrist_yaw",
)
NAMES = (
    tuple(f"{s}_{j}" for s in SIDES for j in LEGS)
    + ("waist_yaw", "waist_roll", "waist_pitch")
    + tuple(f"{s}_{j}" for s in SIDES for j in ARMS)
)
AXES = np.array([[1.0, 0, 0], [-1.0, 0, 0], [0, 1.0, 0], [0, -1.0, 0], [0, 0, 1.0], [0, 0, -1.0]])
REST = np.array([-0.1, 0, 0, 0.3, -0.2, 0] * 2 + [0, 0, 0], dtype=np.float32)
READY = np.array([0.13, 0.22, 0, -0.62, 0, 0.29, 0, 0.13, -0.22, 0, -0.62, 0, 0.29, 0])
KP = np.array([150, 150, 150, 200, 40, 40] * 2 + [250] * 3 + [100, 100, 60, 60, 30, 20, 20] * 2)
KD = np.array([2, 2, 2, 4, 2, 2] * 2 + [5] * 3 + [5, 5, 3, 3, 0.8, 0.8, 0.8] * 2)
DT = 0.002
DECIMATION = 10
PERIOD = DT * DECIMATION
SIDE_MEMORY_TICKS = int(60 / DT)
SIDE_MAX_CORRECTION = 0.05  # metres
GRIP_OFFSET = np.array([0.155, 0.0, 0.0])
OPEN = 0.0245
CLOSED = -0.020


def encode(fmt, command, sample):
    if fmt is DEX3_INPUT and command[0] != HAND:
        command = (*command, *([0.0] * 6))
    return fmt.pack(*command, *sample)


def arm_servo(target, feedforward, position, velocity):
    """Motor-side PD with zero desired speed and fixed per-joint gains."""
    return feedforward + KP[15:] * (target - position) - KD[15:] * velocity


class SonicGear:
    """Six observations of 86 features, using the previous tick's command."""

    def __init__(self, folder):
        self.history = np.zeros((6, 86), dtype=np.float32)
        self.action = np.zeros(15, dtype=np.float32)
        self.cmd = np.zeros(3)
        self.walking = False
        ort.disable_telemetry_events()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1
        self.policies = [
            ort.InferenceSession(
                str(folder / f"GR00T-WholeBodyControl-{mode}.onnx"),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            for mode in ("Balance", "Walk")
        ]

    def act(self, q, dq, gyro, up, command):
        self.history[:-1] = self.history[1:]
        row = self.history[-1]
        row[:3] = self.cmd * [2, 2, 0.5]
        row[3] = 0.74
        row[7:10] = gyro * 0.5
        row[10:13] = -up
        row[13:42] = q
        row[13:28] -= REST
        row[42:71] = dq.astype(np.float32) * np.float32(0.05)
        row[71:] = self.action
        self.cmd = np.clip(np.asarray(command, dtype=np.float32), -1, 1)
        self.walking = bool(np.linalg.norm(self.cmd) >= 0.05)
        net = self.policies[int(self.walking)]
        self.action = net.run(None, {net.get_inputs()[0].name: self.history.reshape(1, -1)})[
            0
        ].ravel()[:15]
        return self.action * 0.25 + REST


class Kinematics:
    """Encoder FK in an estimated level frame. Never integrate the robot model as a world."""

    def __init__(self, path):
        m = self.model = mj.MjModel.from_xml_path(str(path))
        if (m.nq, m.nv) not in ((40, 39), (50, 49)) or any(
            (m.ngeom, m.ncam, m.nsensor, m.nu, m.neq)
        ):
            raise ValueError("Expected a bare G1 kinematic tree")
        self.dex3 = m.nq == 50
        self.data = mj.MjData(m)
        joints = np.array([m.joint(j + "_joint").id for j in NAMES])
        self.addr = m.jnt_qposadr[joints]
        self.dofs = m.jnt_dofadr[joints]
        self.limits = m.jnt_range[joints]
        if self.dex3:
            ids = [m.joint(name + "_joint").id for name in DEX3_NAMES]
            self.fingers = m.jnt_qposadr[ids]
            self.finger_dofs = m.jnt_dofadr[ids]
            self.finger_limits = m.jnt_range[ids]
            self.effort_limits = m.jnt_actfrcrange[ids].T
        else:
            self.fingers = np.array(
                [m.joint(f"{s}_dex1_finger_joint_{i}").qposadr[0] for s in SIDES for i in (1, 2)]
            )
        self.ankles = [m.body(s + "_ankle_roll_link").id for s in SIDES]
        self.wrists = [m.body(s + "_wrist_yaw_link").id for s in SIDES]
        self.soles = np.array(
            [
                [-0.05, 0.025, -0.035],
                [-0.05, -0.025, -0.035],
                [0.12, 0.03, -0.035],
                [0.12, -0.03, -0.035],
            ]
        )
        self.quat = np.array([1.0, 0, 0, 0])
        self.xy = np.zeros(2)
        self.previous = None
        self.height = 0.75
        self.yaw = 0.0
        self.gravity = np.zeros(m.nv)
        self.ticks = 0

    def sense(self, q, gyro, accel, motors):
        # Attitude starts from two level soles. A slow accelerometer correction
        # bounds roll/pitch drift, while yaw remains unobservable and drifts.
        m, d = self.model, self.data
        d.qpos[self.addr] = q
        d.qpos[self.fingers] = motors if self.dex3 else np.repeat(motors, 2)
        if not self.ticks:
            d.qpos[:7] = [0, 0, 0, 1, 0, 0, 0]
            mj.mj_kinematics(m, d)
            up = d.xmat[self.ankles].reshape(2, 3, 3)[:, :, 2].mean(axis=0)
            up /= np.linalg.norm(up)
            lateral = np.cross(up, [1.0, 0, 0])
            lateral /= np.linalg.norm(lateral)
            mj.mju_mat2Quat(self.quat, np.stack([np.cross(lateral, up), lateral, up]).ravel())
        else:
            body_rate = (gyro + self.last_gyro) * 0.5
            g = np.linalg.norm(accel)
            if abs(g - 9.81) < 1.2:
                body_rate += 0.18 * np.cross(accel / g, self.rotation[2])
            mj.mju_quatIntegrate(self.quat, body_rate, DT)
            mj.mju_normalize4(self.quat)
        self.last_gyro = gyro.copy()
        self.rotation = Rotation.from_quat(self.quat, scalar_first=True).as_matrix()
        self.yaw = math.atan2(self.rotation[1, 0], self.rotation[0, 0])
        if self.ticks % 5 == 0:
            d.qpos[:3] = 0
            d.qpos[3:7] = self.quat
            mj.mj_kinematics(m, d)
            feet = d.xmat[self.ankles].reshape(2, 3, 3)
            points = (d.xpos[self.ankles, None, :] + self.soles @ feet.transpose(0, 2, 1)).reshape(
                -1, 3
            )
            self.height = -points[:, 2].min()
            if self.previous is not None:
                z = (points[:, 2] + self.previous[:, 2]) * 0.5
                weights = np.exp((z.min() - z) / 0.002)
                self.xy += np.average((self.previous - points)[:, :2], axis=0, weights=weights)
            self.previous = points
            d.qpos[:3] = [*self.xy, self.height]
            mj.mj_kinematics(m, d)
            mj.mj_comPos(m, d)
            # Static gravity of the nominal unloaded mechanism only, dq=ddq=0.
            mj.mj_rne(m, d, 0, self.gravity)
        self.ticks += 1

    def wrist(self, side):
        d = self.data
        body = self.wrists[side]
        r = Rotation.from_matrix(d.xmat[body].reshape(3, 3))
        # There is no agreed Dex3 grasp centre. Use the wrist joint itself.
        point = d.xpos[body].copy() if self.dex3 else d.xpos[body] + r.apply(GRIP_OFFSET)
        return point, r

    def solve(self, side, seed, goal, orientation):
        m, d = self.model, self.data
        js = slice(15 + side * 7, 22 + side * 7)
        lo, hi = self.limits[js].T.copy()
        hi[0] = min(0.5, hi[0])
        jp, jr = np.zeros((2, 3, m.nv))
        original = d.qpos[self.addr[js]].copy()
        target = seed.copy()
        for _ in range(4):
            d.qpos[self.addr[js]] = target
            mj.mj_kinematics(m, d)
            mj.mj_comPos(m, d)
            p, r = self.wrist(side)
            error = np.r_[goal - p, 0.25 * (orientation * r.inv()).as_rotvec()]
            if np.linalg.norm(error) < 0.0006:
                break
            mj.mj_jac(m, d, jp, jr, p, self.wrists[side])
            jac = np.vstack([jp, 0.25 * jr])[:, self.dofs[js]]
            delta = jac.T @ np.linalg.solve(jac @ jac.T + 0.006 * np.eye(6), error)
            target = np.clip(target + np.clip(delta, -0.16, 0.16), lo, hi)
        d.qpos[self.addr[js]] = original
        mj.mj_kinematics(m, d)
        return target


class Controller:
    def __init__(self, folder):
        self.fk = Kinematics(folder / "kinematics.xml")
        self.gear = SonicGear(folder)
        self.target = np.r_[REST, READY]
        self.input, self.output = (DEX3_INPUT, DEX3_OUTPUT) if self.fk.dex3 else (INPUT, OUTPUT)
        self.hands = np.zeros(14) if self.fk.dex3 else np.full(2, OPEN)
        self.kind = NONE
        self.ticks = 0
        self.home = np.zeros(3)
        self.status = IDLE
        self.side_until = -1
        self.heading_target = None

    def plan_travel(self, axis, value):
        self.xy = self.fk.xy.copy()
        self.yaw = self.fk.yaw
        self.lateral = axis in (2, 3)
        self.angle = math.radians(value) * AXES[axis, 2]
        self.shift = Rotation.from_euler("z", self.yaw).apply(AXES[axis])[:2] * (value * 0.01)
        if self.lateral:
            # Keep one inertial reference across a series of sidesteps, even if
            # the agent checks the cameras or moves an arm between steps.
            if self.ticks > self.side_until:
                self.side_yaw = self.yaw
                self.side_endpoint = self.xy.copy()
            self.side_until = self.ticks + SIDE_MEMORY_TICKS
            self.yaw = self.side_yaw
            direction = Rotation.from_euler("z", self.yaw).apply(AXES[axis])[:2]
            self.side_endpoint += direction * (value * 0.01)
            # Bound accumulated position corrections so a short request cannot
            # be cancelled or reversed by a previous shortfall.
            miss = self.side_endpoint - self.xy - self.shift
            limit = min(SIDE_MAX_CORRECTION, value * 0.005)
            self.shift += miss * min(1.0, limit / max(1e-8, np.linalg.norm(miss)))
        else:
            self.side_until = -1
        self.heading_target = self.yaw + self.angle
        self.seconds = (abs(self.angle) / 0.46 if axis >= 4 else value / 16) + 0.25

    def begin(self, kind, index, axis, frame, value, q):
        if kind in (STOP, ZERO):
            self.side_until = -1
            self.heading_target = None
        if kind == ZERO:
            self.home = np.r_[self.fk.xy, self.fk.yaw]
            return
        if kind == STOP:
            self.kind = NONE
            self.target[15:] = q[15:]
            if self.fk.dex3:
                self.hands = np.clip(self.fk.data.qpos[self.fk.fingers], *self.fk.finger_limits.T)
            self.status = IDLE
            return
        if self.kind != NONE:
            raise ValueError("Overlapping command")
        self.start = self.target.copy()
        self.initial_grip = self.hands.copy()
        self.index = index
        self.kind = kind
        self.progress = 0.0
        self.elapsed = 0.0
        self.status = ACTIVE
        self.value = value
        if kind == ARM and index < 2 and axis < 6 and frame < 2 and 0.1 <= value <= 25:
            self.p, self.r = self.fk.wrist(index)
            axes = self.r if frame else Rotation.from_euler("z", self.fk.yaw)
            self.shift = axes.apply(AXES[axis]) * (value * 0.01)
            self.seconds = max(0.35, value / 8)
        elif kind == JOG and index < 14 and 0 < abs(value) <= 15:
            self.goal = q[15 + index] + math.radians(value)
            lo, hi = self.fk.limits[15 + index]
            if not lo <= self.goal <= hi:
                self.kind, self.status = NONE, REJECTED
            self.seconds = max(0.2, abs(value) / 50)
        elif kind == HAND and self.fk.dex3 and index < 2:
            self.channels = slice(7 * index, 7 * index + 7)
            lo, hi = self.fk.finger_limits[self.channels].T
            if not ((lo <= value) & (value <= hi)).all():
                self.kind, self.status = NONE, REJECTED
            self.seconds = max(0.4, np.max(np.abs(self.hands[self.channels] - value)) / 1.6)
        elif kind == FINGER and self.fk.dex3 and index < len(self.hands):
            # One absolute encoder target for isolated simulation checks.
            lo, hi = self.fk.finger_limits[index]
            if not lo <= value <= hi:
                self.kind, self.status = NONE, REJECTED
            self.seconds = max(0.35, abs(value - self.hands[index]))
        elif kind == GRIP and not self.fk.dex3 and index < 2 and value in (0, 1):
            self.seconds = 0.4
        elif kind == TRAVEL and axis < 6 and 5 <= value <= (100 if axis < 4 else 180):
            self.plan_travel(axis, value)
        elif kind == NEUTRAL and not self.fk.dex3:
            self.seconds = max(1.4, np.max(np.abs(self.start[15:] - READY)))
        else:
            raise ValueError("Invalid objective")

    def reference(self, q):
        cmd = np.zeros(3)
        k = self.kind
        if k == NONE:
            return cmd
        self.elapsed += PERIOD
        scale = 1.0
        u = min(1.0, (self.progress + PERIOD) / self.seconds)
        blend = u * u * (3 - 2 * u)
        i = self.index
        settle = 0.25
        if k == ARM:
            js = slice(15 + 7 * i, 22 + 7 * i)
            current, r = self.fk.wrist(i)
            point = self.p + blend * self.shift
            # Stop at sustained tracking error, regardless of its cause.
            if (
                np.linalg.norm(point - current) > 0.03
                or (r * self.r.inv()).magnitude() > 0.14
                or self.elapsed > 3 * self.seconds + 1
            ):
                self.target[js] = q[js]
                self.kind, self.status = NONE, REJECTED
                return cmd
            delta = self.fk.solve(i, self.target[js], point, self.r) - self.target[js]
            scale = min(1.0, 1.15 * PERIOD / max(1e-8, np.abs(delta).max()))
            self.target[js] += delta * scale
            settle = 0.36
        elif k == JOG:
            self.target[15 + i] = (1 - blend) * self.start[15 + i] + blend * self.goal
        elif k == GRIP:
            goal = CLOSED if self.value else OPEN
            self.hands[i] = (1 - blend) * self.initial_grip[i] + blend * goal
        elif k == FINGER:
            self.hands[i] = (1 - blend) * self.initial_grip[i] + blend * self.value
        elif k == HAND:
            self.hands[self.channels] = (1 - blend) * self.initial_grip[
                self.channels
            ] + blend * self.value
        elif k == NEUTRAL:
            self.target[15:] = (1 - blend) * self.start[15:] + blend * READY
            self.hands = (1 - blend) * self.initial_grip + blend * OPEN
            settle = 0.5
        elif k == TRAVEL:
            error = self.xy + u * self.shift - self.fk.xy
            yaw = math.remainder(self.yaw + u * self.angle - self.fk.yaw, math.tau)
            # Continue feedback further into the settling phase of a sidestep.
            # Leave time for quiet balance before returning the final estimate.
            active = self.elapsed < self.seconds + 0.85
            if active and np.linalg.norm(error) >= 0.025:
                c, s = math.cos(self.fk.yaw), math.sin(self.fk.yaw)
                cmd[:2] = np.array([[c, s], [-s, c]]) @ np.clip(3 * error, -0.4, 0.4)
            settling = self.lateral and self.elapsed < self.seconds + 1.25
            if (active and abs(yaw) >= 0.035) or (settling and abs(yaw) >= math.radians(3)):
                cmd[2] = np.clip(1.8 * yaw, -0.6, 0.6)
            settle = 1.7
        self.progress += PERIOD * scale
        if self.progress >= self.seconds + settle:
            self.kind, self.status = NONE, IDLE
        return cmd

    def tick(self, packet):
        op, index, axis, frame, value, *values = self.input.unpack(packet)
        vals = np.asarray(values)
        if not np.isfinite(vals).all() or not math.isfinite(value):
            raise ValueError("Invalid sensor packet")
        if self.fk.dex3:
            if op == HAND:
                value = np.r_[value, vals[:6]]
            elif np.any(vals[:6]):
                raise ValueError("Invalid command padding")
            vals = vals[6:]
        q, dq = vals[:29], vals[29:58]
        gyro, accel = vals[58:61], vals[61:64]
        split = 64 + len(self.hands)
        motors, vel = vals[64:split], vals[split:]
        fk = self.fk
        fk.sense(q, gyro, accel, motors)
        if self.ticks % DECIMATION == 0:
            if op:
                self.begin(op, index, axis, frame, value, q)
            cmd = self.reference(q)
            lower = self.gear.act(q, dq, gyro, fk.rotation[2], cmd)
            if self.kind == TRAVEL:
                lower[12:] += 0.6 * (self.start[12:15] - lower[12:])
            self.target[:15] = lower
        elif op:
            raise ValueError("Command outside policy tick")
        self.ticks += 1
        lower_effort = KP[:15] * (self.target[:15] - q[:15]) - KD[:15] * dq[:15]
        arm_gravity = fk.gravity[fk.dofs[15:]]
        if fk.dex3:
            # Simulation gains only. The nominal mechanism supplies unloaded gravity.
            effort = fk.gravity[fk.finger_dofs] + 8 * (self.hands - motors) - 0.5 * vel
            hand_effort = np.clip(effort, *fk.effort_limits)
        else:
            hand_effort = np.clip(2000 * (self.hands - motors) - 15 * vel, -20, 20)
        c, s = math.cos(self.home[2]), math.sin(self.home[2])
        xy = np.array([[c, s], [-s, c]]) @ (fk.xy - self.home[:2])
        heading = math.remainder(fk.yaw - self.home[2], math.tau)
        heading_error = (
            0.0
            if self.heading_target is None
            else math.remainder(fk.yaw - self.heading_target, math.tau)
        )
        state = FALL if fk.rotation[2, 2] < 0.35 or fk.height < 0.35 else self.status
        return self.output.pack(
            state,
            self.gear.walking,
            *lower_effort,
            *self.target[15:],
            *arm_gravity,
            *hand_effort,
            *xy,
            heading,
            fk.height,
            *fk.quat,
            heading_error,
        )


def main():
    controller = Controller(Path(__file__).parent)
    while packet := sys.stdin.buffer.read(controller.input.size):
        sys.stdout.buffer.write(controller.tick(packet))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
