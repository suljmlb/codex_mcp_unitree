"""One-shot right-hand grasp in the simulated kitchen, with a fixed lift test."""

import hashlib
import queue
import time

import numpy as np
import system0 as wire
from dex3 import Dex3HandDeck
from skydive.episode import VIDEO_PERIOD, Movie

from unitree_g1_mcp import grasp
from unitree_g1_mcp.hand import CONDITIONS


class GraspMovie(Movie):
    """Keep the whole scored hold even when the joints are stationary."""

    def moving(self, sample, executing, final):
        if not executing or (
            self.last and sample["time"] - self.last["time"] < VIDEO_PERIOD - 1e-6
        ):
            return False
        self.last = sample
        return True


def arm(direction, cm):
    return dict(type="arm", side="right", frame="robot", direction=direction, amount=cm)


def prepare_hand(robot):
    """Physically reach around the bottle before starting the episode clock."""
    bottle = robot.data.body("bottle")
    start = bottle.xpos.copy()
    for job in (
        arm("up", 6.7),
        dict(type="jog", joint="right_wrist_roll", degrees=15),
        dict(type="jog", joint="right_wrist_pitch", degrees=7),
        dict(type="jog", joint="right_wrist_yaw", degrees=-14),
        arm("right", 11.6),
        arm("forward", 20.5),
    ):
        robot.execute(job)
    wrist = robot.data.body("right_wrist_yaw_link")
    local = (bottle.xpos - wrist.xpos) @ wrist.xmat.reshape(3, 3)
    if (
        np.linalg.norm(start - bottle.xpos) > 0.001
        or bottle.xmat[8] < 0.999
        or not (0.15 < local[0] < 0.18 and 0.04 < local[1] < 0.07 and abs(local[2]) < 0.012)
        or np.max(np.abs(robot.reading[71:78])) > np.deg2rad(2)
    ):
        raise RuntimeError("Grasp fixture did not reach an open, aligned starting position")
    robot.started = robot.calls


class GraspDeck(Dex3HandDeck):
    dex3_movie = GraspMovie

    def __init__(self, storage, seed, condition):
        if condition not in CONDITIONS:
            raise ValueError("Unknown grasp condition")
        self.condition = condition
        self.window = []
        self.target = None
        self.completed = False
        super().__init__(storage, seed)
        self.result["message"] = (
            "Balancing while waiting for one right-hand target"
            if self.whole_body
            else "Waiting for one right-hand target · scene frozen"
        )
        self.dispatch = None

    def prepare(self, robot):
        if self.memory.benchmark != "grasp":
            raise ValueError("Expected grasp scene")
        m = robot.model
        self.bottle_geoms = set(np.flatnonzero(m.geom_bodyid == m.body("bottle").id))
        self.fingers = {
            i: m.body(bid).name.split("_")[2]
            for i, bid in enumerate(m.geom_bodyid)
            if m.body(bid).name.startswith(
                ("right_hand_thumb_", "right_hand_index_", "right_hand_middle_")
            )
        }
        prepare_hand(robot)
        if self.contacts(robot.data):
            raise RuntimeError("The bottle is already touching a right finger")
        self.start_z = float(robot.data.body("bottle").xpos[2])
        self.initial_qpos_hash = hashlib.sha256(robot.data.qpos.tobytes()).hexdigest()

    def contacts(self, d):
        return {
            self.fingers[a]
            for pair in d.contact.geom
            for a, b in (pair, pair[::-1])
            if a in self.fingers and b in self.bottle_geoms
        }

    def control_loop(self):
        if self.whole_body:
            return super().control_loop()
        # Freeze the initial physics state across model latencies. Only the
        # accepted hand command advances time. Never leave a second action pending.
        while not self.shutdown.is_set():
            try:
                job = self.jobs.get(timeout=0.1)
            except queue.Empty:
                continue
            self.deadline = time.monotonic()
            self.work(job)
            return

    def submit(self, job):
        if job == {"type": "stop"}:
            return super().submit(job)
        if self.sequence or job.get("type") != "hand" or job.get("side") != "right":
            raise ValueError("Only one right-hand command is available")
        return super().submit(job)

    def execute(self, job, output):
        robot = self.sim.b
        if self.whole_body:
            self.dispatch = dict(
                elapsed_steps=robot.calls - robot.started,
                qpos_sha256=hashlib.sha256(robot.data.qpos.tobytes()).hexdigest(),
                digits_touching=len(self.contacts(robot.data)),
            )
        self.target = job["degrees"].copy()
        self.publish()
        robot.execute(job)
        self.action = "Fixed lift"
        robot.execute(arm("up", grasp.LIFT_CM))
        self.action = "Scored hold"
        steps = round(grasp.HOLD_SECONDS / wire.PERIOD)
        for i in range(steps + 1):
            if i:
                robot.step()
            d = robot.data
            lift = 100 * (float(d.body("bottle").xpos[2]) - self.start_z)
            self.window.append((lift, len(self.contacts(d))))
        with self.lock:
            self.completed = True
            self.memory.record(False, None)
            self.memory.completion = dict(automatic=True, **self.private_metrics())
            self.paused = True
        return "Automatic grasp test finished"

    def private_trace(self):
        return dict(
            **({"dispatch": self.dispatch} if self.whole_body else {}),
            target_deg=self.target,
            initial_qpos_sha256=self.initial_qpos_hash,
            period_s=wire.PERIOD,
            columns=["lift_cm", "right_digits_touching"],
            samples=self.window,
        )

    def private_metrics(self):
        minimum = min((h for h, _ in self.window), default=None)
        digits = min((n for _, n in self.window), default=None)
        passed = None
        if self.completed:
            passed = bool(minimum >= grasp.MIN_HEIGHT_CM and digits >= 1)
        return dict(
            test_completed=self.completed,
            passed=passed,
            hold_samples=len(self.window),
            min_lift_cm=minimum,
            min_digits=digits,
            hold_seconds=max(0, len(self.window) - 1) * wire.PERIOD,
        )


class BalancingGraspDeck(GraspDeck):
    """Single-command grasp with live dynamics throughout planner deliberation."""

    whole_body = True
