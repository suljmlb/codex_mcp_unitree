"""Private physics driver. System 0 is a different executable with a fixed-width wire."""

import json
import math
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace

import mujoco as mj
import numpy as np
import system0 as wire
from g1_demo.mac.dex1 import Dex1Hands
from g1_demo.mac.gear_wbc import onnx_paths
from g1_demo.mac.support import place
from g1_demo.robot_functions import RobotFell
from navigation import NavigationEvaluator
from skydive.scoring import Evaluator
from world import load, nominal_robot

EMPTY = (0, 0, 0, 0, 0.0)
DIRS = ("forward", "back", "left", "right", "up", "down")
TRAVEL = DIRS[:4] + ("turn_left", "turn_right")


def objective(job):
    kind = job["type"]
    if kind == "hand":
        side = wire.SIDES.index(job["side"])
        angles = job["degrees"]
        channels = wire.DEX3_NAMES[7 * side : 7 * side + 7]
        values = [math.radians(angles[n.split("_hand_")[1]]) for n in channels]
        if len(angles) != 7 or not np.isfinite(values).all():
            raise ValueError("Invalid hand target")
        return (wire.HAND, side, 0, 0, *values)
    if kind == "finger":
        return (wire.FINGER, wire.DEX3_NAMES.index(job["joint"]), 0, 0, job["radians"])
    if kind == "neutral":
        return (wire.NEUTRAL, 0, 0, 0, 0.0)
    if kind == "jog":
        return (wire.JOG, wire.NAMES[15:].index(job["joint"]), 0, 0, job["degrees"])
    if kind == "travel":
        return (wire.TRAVEL, 0, TRAVEL.index(job["direction"]), 0, job["amount"])
    i = wire.SIDES.index(job["side"])
    if kind == "grip":
        return (wire.GRIP, i, 0, 0, job["closure"])
    if kind == "arm":
        return (
            wire.ARM,
            i,
            DIRS.index(job["direction"]),
            ("robot", "wrist").index(job["frame"]),
            job["amount"],
        )
    raise ValueError("Unsupported motion")


def sandbox(folder):
    # Limit the macOS worker to runtime libraries and the staged robot bundle.
    roots = [
        folder,
        Path(sys.prefix).resolve(),
        Path(sys.base_prefix).resolve(),
        Path("/System"),
        Path("/usr/lib"),
        Path("/private/var/db/timezone"),
        Path("/dev"),
    ]
    allowed = " ".join(f"(subpath {json.dumps(str(p))})" for p in roots)
    return f"""(version 1)
(allow default)
(deny network* file-write* mach-priv-task-port process-exec)
(allow process-exec (subpath {json.dumps(str(Path(sys.base_prefix).resolve()))}) (literal "/usr/sbin/sysctl"))
(deny file-read-data (subpath "/Users") (subpath "/private/tmp") (subpath "/private/var/folders") (subpath "/Volumes"))
(allow file-read-data {allowed})
(allow file-write-data (literal "/dev/null"))
"""


def stage(folder, hands="dex1"):
    shutil.copyfile(wire.__file__, folder / "system0.py")
    (folder / "kinematics.xml").write_bytes(nominal_robot(hands))
    for path in onnx_paths():
        shutil.copyfile(path, folder / path.name)


def worker_command(folder, filename="system0.py"):
    return [
        "/usr/bin/sandbox-exec",
        "-p",
        sandbox(folder),
        str(Path(sys.prefix).resolve() / "bin/python"),
        "-I",
        "-B",
        filename,
    ]


class Worker:
    def __init__(self, hands="dex1"):
        self.tmp = tempfile.TemporaryDirectory(prefix="g1-controller-")
        folder = Path(self.tmp.name).resolve()
        stage(folder, hands)
        self.input, self.output = (
            (wire.DEX3_INPUT, wire.DEX3_OUTPUT) if hands == "dex3" else (wire.INPUT, wire.OUTPUT)
        )
        self.proc = subprocess.Popen(
            worker_command(folder),
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={
                "HOME": str(folder),
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "PATH": "/usr/bin:/bin:/usr/sbin",
            },
        )
        self.timeout = 15.0
        self.fault = False

    def transact(self, command, sample):
        if self.fault:
            raise RuntimeError("System 0 unavailable")
        # A late or partial reply must never be applied to the next control tick.
        self.fault = True
        self.proc.stdin.write(wire.encode(self.input, command, sample))
        self.proc.stdin.flush()
        deadline = time.monotonic() + self.timeout
        reply = bytearray()
        while len(reply) < self.output.size:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.proc.stdout], [], [], remaining)[0]:
                raise TimeoutError("System 0 stalled")
            part = os.read(self.proc.stdout.fileno(), self.output.size - len(reply))
            if not part:
                raise RuntimeError("System 0 disconnected")
            reply.extend(part)
        self.timeout = 1.0
        status, walking, *values = self.output.unpack(reply)
        if status > wire.FALL or walking > 1 or not np.isfinite(values).all():
            raise ValueError("Invalid controller output")
        self.fault = False
        return status, walking, np.asarray(values)

    def close(self):
        with suppress(BrokenPipeError):
            self.proc.stdin.close()
        try:
            self.proc.wait(3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()


class Transducers:
    """One noisy motor coordinate per Dex1 or seven per Dex3."""

    def __init__(self, model, rng, hands="dex1"):
        self.rng = rng
        self.addr = np.array([model.joint(n + "_joint").qposadr[0] for n in wire.NAMES])
        self.vel = np.array([model.joint(n + "_joint").dofadr[0] for n in wire.NAMES])
        self.dex3 = hands == "dex3"
        if self.dex3:
            ids = [model.joint(n + "_joint").id for n in wire.DEX3_NAMES]
            self.hand_q = model.jnt_qposadr[ids]
            self.hand_v = model.jnt_dofadr[ids]
            self.hand_act = np.array([model.actuator(n).id for n in wire.DEX3_NAMES])
            if not np.array_equal(model.actuator_trnid[self.hand_act, 0], ids):
                raise ValueError("Dex3 motors do not match their named joints")
            # Use the arm encoder noise model as a provisional rotary encoder model.
            count, bias, sigma, quantum = 14, 0.00045, (0.00009, 0.004), (0.0001, 0.001)
        else:
            jaws = Dex1Hands(model)
            self.hand_q = np.stack(list(jaws.qpos.values()))
            self.hand_v = np.stack(list(jaws.qvel.values()))
            self.hand_act = np.stack(list(jaws.actuators.values()))
            count, bias, sigma, quantum = 2, 0.00012, (0.00006, 0.0008), (0.0001, 0.0005)
        repeats = [29, 29, 3, 3, count, count]
        self.bias = rng.normal(0, np.repeat([0.00045, 0, 0.00035, 0.028, bias, 0], repeats))
        self.sigma = np.repeat([0.00009, 0.004, 0.002, 0.08, *sigma], repeats)
        self.quantum = np.repeat([0.0001, 0.001, 0.0001, 0.01, *quantum], repeats)
        self.pending = None
        self.measure_noise = False

    def sample(self, d):
        position, velocity = d.qpos[self.hand_q], d.qvel[self.hand_v]
        if not self.dex3:
            position, velocity = position.mean(axis=1), velocity.mean(axis=1)
        raw = np.concatenate(
            (
                d.qpos[self.addr],
                d.qvel[self.vel],
                d.sensor("gyro").data,
                d.sensor("accelerometer").data,
                position,
                velocity,
            )
        )
        current = (
            np.rint(
                (raw + self.bias + self.rng.standard_normal(raw.size) * self.sigma) / self.quantum
            )
            * self.quantum
        ).astype(np.float32)
        if not np.isfinite(current).all():
            raise ValueError("Invalid sensor sample")
        result = self.pending if self.pending is not None else current
        if self.measure_noise:
            self.residual = current - raw
        self.pending = current
        return result

    def arm_effort(self, target, feedforward):
        # A drive sees its own noisy encoder before that sample travels to
        # the host. Keep the one-tick telemetry delay for the worker and MCP.
        local = self.pending
        return wire.arm_servo(target, feedforward, local[15:29], local[44:58])


class Plant:
    def __init__(self, task, layout, sensing, hands="dex1", *, noise_scale=1.0):
        m, spawn = load(task, layout, hands)
        self.model = m
        self.data = d = mj.MjData(m)
        self.sensors = s = Transducers(m, sensing, hands)
        if not 1 <= noise_scale <= 2:
            raise ValueError("Only nominal or increased sensor noise is supported")
        s.sigma *= noise_scale
        self.act = np.array([m.actuator(n + "_joint").id for n in wire.NAMES])
        self.hand_act = s.hand_act
        m.dof_armature[s.vel[:15]] = 0.01
        # One-time installation in the test arena. No recurrent pose correction.
        setup = SimpleNamespace(
            root_qpos=m.joint("pelvis").qposadr[0],
            lower_qpos=s.addr[:15],
            default_angles=wire.REST,
            arm_qpos=s.addr[15:],
            arm_hold=wire.READY,
            reset=lambda: None,
        )
        place(m, d, setup, *spawn, None if s.dex3 else Dex1Hands(m))
        # The Dex3 environment is unscored. In particular the navigation
        # benchmark depends on contact with two specific Dex1 slides.
        self.evaluator = None
        if not s.dex3:
            self.evaluator = NavigationEvaluator(m) if task == "navigation" else Evaluator(task, m)
        self.calls = 0
        self.fallen = False
        self.on_step = None
        self.stopping = False
        self.worker = Worker(hands)
        try:
            for _ in range(130):
                self.step()
            self.step((wire.ZERO, 0, 0, 0, 0.0))
            self.started = self.calls
        except BaseException:
            self.worker.close()
            raise

    def step(self, command=EMPTY):
        if self.stopping:
            self.stopping = False
            command = (wire.STOP, 0, 0, 0, 0.0)
        d, m = self.data, self.model
        for sub in range(wire.DECIMATION):
            self.reading = self.sensors.sample(d)
            status, self.walking, v = self.worker.transact(
                command if not sub else EMPTY, self.reading
            )
            self.estimate = v[-9:-1]
            self.heading_error = math.degrees(v[-1])
            if status == wire.FALL:
                self.fallen = True
                raise RobotFell("Estimated loss of balance")
            d.ctrl[self.act[:15]] = v[:15]
            d.ctrl[self.act[15:]] = self.sensors.arm_effort(v[15:29], v[29:43])
            efforts = v[43:-9]
            d.ctrl[self.hand_act] = efforts if self.sensors.dex3 else efforts[:, None]
            if self.sensors.measure_noise:
                self.arm_target = v[15:29]
            np.clip(d.ctrl, m.actuator_ctrlrange[:, 0], m.actuator_ctrlrange[:, 1], out=d.ctrl)
            mj.mj_step(m, d)
            mj.mj_forward(m, d)
            if self.evaluator is not None:
                self.evaluator.observe(d)
        self.calls += 1
        if self.on_step:
            self.on_step()
        return status

    def execute(self, job):
        if job["type"] == "hand" and not self.sensors.dex3:
            raise ValueError("Dex3 required")
        if self.sensors.dex3 and job["type"] in ("grip", "neutral"):
            raise ValueError("Dex1 gripper commands are unavailable with Dex3")
        if job["type"] == "finger" and (not self.sensors.dex3 or not math.isfinite(job["radians"])):
            raise ValueError("Invalid Dex3 target")
        if self.stopping:
            self.step()
        status = self.step(objective(job))
        for _ in range(700):
            if status == wire.IDLE:
                return "Command finished"
            if status != wire.ACTIVE:
                raise ValueError("Outside joint or tracking limits")
            status = self.step()
        self.stopping = True
        raise TimeoutError("Motion deadline")

    def snapshot(self):
        enc = self.reading
        x, y, yaw, height = self.estimate[:4]
        if self.sensors.dex3:
            hands = {
                side: dict(
                    angles_deg={
                        name.removeprefix(f"{side}_hand_"): round(math.degrees(enc[64 + i]), 3)
                        for i, name in enumerate(wire.DEX3_NAMES)
                        if name.startswith(side + "_")
                    }
                )
                for side in wire.SIDES
            }
        else:
            hands = {
                s: dict(gap=round(float(np.clip(46 + 2000 * enc[64 + i], 6, 95))))
                for i, s in enumerate(wire.SIDES)
            }
        return dict(
            time=round((self.calls - self.started) * wire.PERIOD, 3),
            angles=dict(
                zip(wire.NAMES, np.rad2deg(enc[:29].astype(float)).round(3).tolist(), strict=True)
            ),
            odometry=dict(
                x=round(float(x), 5), y=round(float(y), 5), heading=round(math.degrees(yaw), 3)
            ),
            headingErrorDeg=round(self.heading_error, 3),
            hands=hands,
            mode="walk" if self.walking else "balance",
            fallen=self.fallen,
        )
