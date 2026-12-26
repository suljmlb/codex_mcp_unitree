"""A disconnected, accelerated test bench. No ROS, hardware, login or controller required."""

import secrets
from types import SimpleNamespace

import numpy as np
from task_guard import ACTIVE, HAND, Receiver
from task_vision import features
from tasks import stream
from transfer import Transfer
from vision import check


def scene(walk):
    frame = np.zeros((360, 640, 3), np.uint8)
    if walk:
        frame[70:194, 275:361] = (71, 162, 0)
    else:
        frame[190:245, 325:455] = (65, 164, 15)
        frame[140:220, 200:239] = (18, 10, 215)
        frame[172:181, 205:237] = (245, 245, 245)
    return frame


def demo_profile(driver):
    # Synthetic unit-test joint ordering and angles, intentionally no file import path.
    poses = {}
    for key, a, b in [
        ("home", 0.0, 0.0),
        ("approach", 0.12, 0.04),
        ("reach", 0.25, 0.02),
        ("closed", 0.25, 0.02),
        ("lift", 0.25, 0.12),
        ("carry", 0.14, 0.24),
        ("lower", 0.14, 0.12),
        ("clear", 0.05, 0.14),
    ]:
        q = [a, b] + [0.0] * 12
        if key == "closed":
            q[9] = 0.31
            q[10] = -0.32
        measured = q.copy()
        if key == "closed":
            measured[9] = 0.19
            measured[10] = -0.19
        poses[key] = dict(goal=q, measured=measured, effort=[0.0] * 7)
    return dict(
        poses=poses,
        epoch=driver.epoch,
        camera=driver.session,
        hand_effort_cap=0.7,
        fixture=features(scene(False), "pick"),
    )


class Bench:
    """Synthetic sensors and tracking, real task client and receiver."""

    def __init__(self):
        self.mode = "sim"
        self.session = "test-camera"
        self.upper_names = list(reversed(ACTIVE)) + ["other" + str(i) for i in range(14)]
        self.upper = list(range(15, 43))
        self.names = ["lower" + str(i) for i in range(15)] + self.upper_names
        self.lo, self.hi = [-1.0] * 43, [1.0] * 43
        model = SimpleNamespace(
            joint_names=self.names,
            lower_joint_limits=self.lo,
            upper_joint_limits=self.hi,
            get_joint_group_indices=lambda _: self.upper,
        )
        self.receiver = Receiver(model, self.mode)
        self.epoch = self.receiver.epoch
        self.now = 10.0
        self.with_hands = True
        self.env = SimpleNamespace(
            with_hands=True,
            get_joint_safety_status=lambda: True,
            safety_monitor=SimpleNamespace(startup_complete=True),
        )
        lower = SimpleNamespace(
            cmd=np.zeros(3), use_policy_action=True, set_use_teleop_policy_cmd=lambda _: None
        )
        self.ref = dict(target_upper_body_pose=[0.0] * 28)
        self.policy = SimpleNamespace(
            lower_body_policy=lower, upper_body_policy=SimpleNamespace(last_action=self.ref)
        )
        self.state = dict(
            q=[0.0] * 43,
            dq=[0.0] * 43,
            action=[0.0] * 43,
            tau_est=[0.0] * 43,
            floating_base_pose=[0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
        )
        self.picture = scene(True)
        self.load = True
        self.lost = False
        self.fail_grip = False
        self.fail_effort = False

    def clock(self):
        return self.now

    def check_graph(self, writing):
        check(writing, "Missing publisher")

    def snapshot_task(self):
        g = self.receiver.info(self.policy, self.env, self.now)
        check(not g["fault"], g["fault"])
        return {"head": (self.now, (round(self.now * 1e9), self.picture))}, self.state, g

    def send(self, packet):
        if self.lost and packet is not None:
            return
        goal = self.receiver.step(packet, self.now, self.policy, self.env, self.state)
        if goal:
            self.policy.lower_body_policy.cmd[:] = goal.get("navigate_cmd", [0.0] * 3)
            if "target_upper_body_pose" in goal:
                self.ref["target_upper_body_pose"] = list(goal["target_upper_body_pose"])
                self.state["action"][15:] = goal["target_upper_body_pose"]
                self.state["q"] = self.state["action"].copy()
                if self.receiver.kind == "pick" and self.load and not self.fail_grip:
                    for joint in (HAND[2], HAND[3]):
                        j = self.names.index(joint)
                        self.state["q"][j] = max(-0.19, min(0.19, self.state["q"][j]))
                if self.fail_effort:
                    self.state["tau_est"][self.names.index(HAND[0])] = 2.0

    def sleep(self, seconds):
        self.now += max(0.0, seconds)
        self.send(None)

    def execute(self, kind, path=None, stop=None):
        self.log = []
        self.picture = scene(kind in ("short", "walk"))
        return stream(
            self,
            kind,
            secrets.token_hex(16),
            self.log,
            path=path,
            reference=features(self.picture, "walk" if kind in ("short", "walk") else "pick"),
            stop=stop or (lambda phase: "release" if phase == "support" else None),
            clock=self.clock,
            sleep=self.sleep,
        )


def exercise():
    driver = Bench()
    driver.execute("check")
    for kind in ("short", "walk"):
        driver.execute(kind)
        check(
            driver.log[-1]["requested"] == 0 and max(row["requested"] for row in driver.log) > 0.09,
            "Invalid walk",
        )
        print(kind, len(driver.log), "frames")
    path = Transfer(driver, demo_profile(driver), [0.0] * 28)
    empty = driver.execute("dry", path)
    path.grip(empty)
    driver.execute("pick", path)
    phases = list(dict.fromkeys(r["phase"] for r in driver.log))
    check(
        phases
        == [
            "home",
            "approach",
            "reach",
            "close",
            "lift",
            "carry",
            "lower",
            "support",
            "release",
            "clear",
            "return",
        ],
        "Incomplete transfer",
    )
    check(max(map(abs, driver.state["q"])) < 1e-6, "Did not return")
    print(
        "PASS • Both command paths with simulated tracking and release confirmation. No physical or dynamics result."
    )


if __name__ == "__main__":
    exercise()
