"""Simulation-only Dex3 joint check and separate controlled bottle trials."""

import math

import numpy as np
import system0 as wire
from g1_demo.robot_functions import RobotFell
from sensor_deck import SensorDeck
from skydive.scoring import Evaluator
from skydive.server import Stopped

from unitree_g1_mcp.hand import CONDITIONS, JOINTS, LIMITS


def check_joints(robot, announce):
    """Pulse one simulated joint at a time, reading back the delayed encoder."""
    for name in wire.DEX3_NAMES:
        side, joint = name.split("_hand_")
        # Flexion signs are mirrored. Thumb roll permits either direction.
        positive = (side == "left") == joint.startswith("thumb")
        target = 15 if positive else -15
        announce(name)
        for degrees in (target, 0):
            robot.execute(dict(type="finger", joint=name, radians=math.radians(degrees)))
            measured = robot.snapshot()["hands"][side]["angles_deg"][joint]
            if abs(measured - degrees) > 2:
                raise ValueError(f"{name} requested {degrees}°, measured {measured:.2f}°")


class Dex3Deck(SensorDeck):
    hands = "dex3"

    def start_check(self):
        """Called only by the operator terminal. Never enqueue a second check."""
        with self.lock:
            if self.busy or self.fault or self.camera_error or self.state["fallen"]:
                return False
            self.interrupt.clear()
            self.busy = True
            self.active = "check"
            self.sequence += 1
            self.result = dict(status="running", message="Checking finger joints", output=[])
            self.jobs.put_nowait({"type": "check"})
            return True

    def submit(self, job):
        if job != {"type": "stop"}:
            raise ValueError("Dex3 preview accepts only Stop")
        return super().submit(job)

    def work(self, job):
        def announce(name):
            if self.interrupt.is_set() or self.shutdown.is_set():
                raise Stopped()
            if self.camera_error or self.memory.movie.status != "recording":
                raise RuntimeError("Recording unavailable")
            self.action = name

        try:
            if job != {"type": "check"}:
                raise ValueError("Unknown diagnostic")
            check_joints(self.sim.b, announce)
            status, message = "ok", "All 14 joints moved and returned within 2° of their targets"
        except Stopped:
            self.sim.hold()
            status, message = "stopped", "Check stopped"
        except RobotFell:
            status, message = "error", "G1 fell"
        except Exception as exc:
            self.sim.hold()
            status, message = "error", str(exc)
        self.publish(final=True)
        with self.lock:
            self.result = dict(status=status, message=message, output=[])
            self.action = self.active = None
            self.busy = False
            self.interrupt.clear()
        print(message, flush=True)


class StandingPreview(Dex3Deck):
    """Head-only joint check, with no planner or scoring."""

    whole_body = True


class Dex3HandDeck(SensorDeck):
    """Coordinate all seven targets in a single interruptible command."""

    hands = "dex3"

    def submit(self, job):
        if self.whole_body and job.get("type") == "travel":
            raise ValueError("Travel unavailable during standing manipulation")
        if job.get("type") != "hand":
            if job.get("type") not in ("stop", "arm", "travel", "jog", "done"):
                raise ValueError("Unsupported command")
            return super().submit(job)
        side = job["side"]
        degrees = job["degrees"]
        if (
            side not in LIMITS
            or set(degrees) != set(JOINTS)
            or any(
                type(degrees[j]) not in (float, int) or not lo <= degrees[j] <= hi
                for j, (lo, hi) in zip(JOINTS, LIMITS[side], strict=True)
            )
        ):
            raise ValueError("Invalid hand targets")
        with self.lock:
            if (
                self.busy
                or self.fault
                or self.paused
                or self.state["fallen"]
                or self.camera_error
                or self.memory.completion
                or self.shutdown.is_set()
            ):
                raise ValueError("Command unavailable")
            self.interrupt.clear()
            self.busy = True
            self.active = "hand"
            self.sequence += 1
            self.result = dict(status="running", message="Moving fingers", output=[])
            self.jobs.put_nowait(job)
            return self.sequence

    def work(self, job):
        if job["type"] != "hand":
            return super().work(job)
        self.action = "set_hand"
        self.memory.history.last_check = self.state["time"]
        try:
            if self.interrupt.is_set():
                raise Stopped()
            message = self.execute(job, lambda line: None)
            status = "ok"
        except Stopped:
            self.sim.hold()
            status, message = "stopped", "Hand stopped"
        except RobotFell:
            status, message = "error", "G1 fell"
        except Exception as exc:
            self.sim.hold()
            status, message = "error", str(exc)[:600]
        self.publish(final=True)
        with self.lock:
            self.result = dict(status=status, message=message, output=[])
            self.action = self.active = None
            self.last_command = "hand"
            self.busy = False
            self.interrupt.clear()


class Dex3TrialDeck(Dex3HandDeck):
    """Opt-in bottle study. Private scoring stays inside the simulator."""

    def __init__(self, storage, seed, condition):
        self.condition = condition
        super().__init__(storage, seed)
        if self.memory.benchmark != "bottle" or condition not in CONDITIONS:
            raise ValueError("Unsupported trial")
        robot = self.sim.b
        m = robot.model
        robot.evaluator = Evaluator("bottle", m)
        self.start_z = float(robot.data.body("bottle").xpos[2])
        self.bottle_geoms = set(np.flatnonzero(m.geom_bodyid == m.body("bottle").id))
        self.digits = {
            i
            for i, bid in enumerate(m.geom_bodyid)
            if m.body(bid).name.startswith(("left_hand_", "right_hand_"))
        }
        self.high_samples = self.longest = 0

    def tick(self):
        d = self.sim.b.data
        high = d.body("bottle").xpos[2] >= self.start_z + 0.05
        if high and any(
            (a in self.bottle_geoms and b in self.digits)
            or (b in self.bottle_geoms and a in self.digits)
            for a, b in d.contact.geom
        ):
            self.high_samples += 1
            self.longest = max(self.longest, self.high_samples)
        else:
            self.high_samples = 0
        super().tick()

    def private_metrics(self):
        robot = self.sim.b
        m, d = robot.model, robot.data
        b, barrel = d.body("bottle"), m.geom("bottle_barrel")
        base = b.xpos - barrel.size[1] * b.xmat.reshape(3, 3)[:, 2]
        mat = m.geom("transfer_mat_geom")
        margin = np.min(mat.size[:2] - np.abs(base[:2] - d.geom(mat.id).xpos[:2]) - barrel.size[0])
        passed = bool(self.memory.completion and self.memory.completion["passed"])
        return dict(
            held_3s=self.longest >= 151,
            longest_hold_s=max(0, self.longest - 1) / 50,
            passed=passed,
            full_base=bool(passed and margin >= 0),
            margin_mm=float(margin * 1000),
        )


class StandingDeck(Dex3TrialDeck):
    """Free pelvis and actively controlled stance, with no commanded travel."""

    whole_body = True

    def execute(self, job, output):
        if job["type"] == "done":
            # A claim cannot freeze a transient placement. Continue for three seconds.
            robot = self.sim.b
            for _ in range(round(3 / wire.PERIOD)):
                robot.step()
        return super().execute(job, output)
