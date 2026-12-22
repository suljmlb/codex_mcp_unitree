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


def stage(folder):
    shutil.copyfile(wire.__file__, folder / "system0.py")
    (folder / "kinematics.xml").write_bytes(nominal_robot())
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
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="g1-controller-")
        folder = Path(self.tmp.name).resolve()
        stage(folder)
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
        self.proc.stdin.write(wire.INPUT.pack(*command, *sample))
        self.proc.stdin.flush()
        deadline = time.monotonic() + self.timeout
        reply = bytearray()
        while len(reply) < wire.OUTPUT.size:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.proc.stdout], [], [], remaining)[0]:
                raise TimeoutError("System 0 stalled")
            part = os.read(self.proc.stdout.fileno(), wire.OUTPUT.size - len(reply))
            if not part:
                raise RuntimeError("System 0 disconnected")
            reply.extend(part)
        self.timeout = 1.0
        status, walking, *values = wire.OUTPUT.unpack(reply)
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
    """The only plant-to-controller input. One noisy motor coordinate per Dex1."""

    def __init__(self, model, rng):
        self.rng = rng
        self.addr = np.array([model.joint(n + "_joint").qposadr[0] for n in wire.NAMES])
        self.vel = np.array([model.joint(n + "_joint").dofadr[0] for n in wire.NAMES])
        hands = Dex1Hands(model)
        self.hand_q = np.stack(list(hands.qpos.values()))
        self.hand_v = np.stack(list(hands.qvel.values()))
        self.bias = rng.normal(
            0, np.repeat([0.00045, 0, 0.00035, 0.028, 0.00012, 0], [29, 29, 3, 3, 2, 2])
        )
        self.sigma = np.repeat([0.00009, 0.004, 0.002, 0.08, 0.00006, 0.0008], [29, 29, 3, 3, 2, 2])
        self.quantum = np.repeat(
            [0.0001, 0.001, 0.0001, 0.01, 0.0001, 0.0005], [29, 29, 3, 3, 2, 2]
        )
        self.pending = None

    def sample(self, d):
        raw = np.concatenate(
            (
                d.qpos[self.addr],
                d.qvel[self.vel],
                d.sensor("gyro").data,
                d.sensor("accelerometer").data,
                d.qpos[self.hand_q].mean(axis=1),
                d.qvel[self.hand_v].mean(axis=1),
            )
        )
        current = (
            np.rint((raw + self.bias + self.rng.standard_normal(68) * self.sigma) / self.quantum)
            * self.quantum
        ).astype(np.float32)
        if not np.isfinite(current).all():
            raise ValueError("Invalid sensor sample")
        result = self.pending if self.pending is not None else current
        self.pending = current
        return result

    def arm_effort(self, target, feedforward):
        # A drive sees its own noisy encoder before that sample travels to
        # the host. Keep the one-tick telemetry delay for the worker and MCP.
        local = self.pending
        return wire.arm_servo(target, feedforward, local[15:29], local[44:58])


class Plant:
    def __init__(self, task, layout, sensing):
        m, spawn = load(task, layout)
        self.model = m
        self.data = d = mj.MjData(m)
        self.sensors = s = Transducers(m, sensing)
        self.act = np.array([m.actuator(n + "_joint").id for n in wire.NAMES])
        hands = Dex1Hands(m)
        self.hand_act = np.stack(list(hands.actuators.values()))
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
        place(m, d, setup, *spawn, hands)
        self.evaluator = NavigationEvaluator(m) if task == "navigation" else Evaluator(task, m)
        self.calls = 0
        self.fallen = False
        self.on_step = None
        self.stopping = False
        self.worker = Worker()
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
            self.estimate = v[45:53]
            self.heading_error = math.degrees(v[53])
            if status == wire.FALL:
                self.fallen = True
                raise RobotFell("Estimated loss of balance")
            d.ctrl[self.act[:15]] = v[:15]
            d.ctrl[self.act[15:]] = self.sensors.arm_effort(v[15:29], v[29:43])
            d.ctrl[self.hand_act] = v[43:45, None]
            np.clip(d.ctrl, m.actuator_ctrlrange[:, 0], m.actuator_ctrlrange[:, 1], out=d.ctrl)
            mj.mj_step(m, d)
            mj.mj_forward(m, d)
            self.evaluator.observe(d)
        self.calls += 1
        if self.on_step:
            self.on_step()
        return status

    def execute(self, job):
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
        return dict(
            time=round((self.calls - self.started) * wire.PERIOD, 3),
            angles=dict(
                zip(wire.NAMES, np.rad2deg(enc[:29].astype(float)).round(3).tolist(), strict=True)
            ),
            odometry=dict(
                x=round(float(x), 5), y=round(float(y), 5), heading=round(math.degrees(yaw), 3)
            ),
            headingErrorDeg=round(self.heading_error, 3),
            hands={
                s: dict(gap=round(float(np.clip(46 + 2000 * enc[64 + i], 6, 95))))
                for i, s in enumerate(wire.SIDES)
            },
            mode="walk" if self.walking else "balance",
            fallen=self.fallen,
        )
