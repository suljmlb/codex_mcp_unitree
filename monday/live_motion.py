"""Small robot-relative movements. This module has no scene inputs or vision model."""

import mujoco as mj
import numpy as np
from can_arm import OFFSET, WRAP, WRIST, Planner, require_park, stance
from gear_ros import bounded
from scipy.spatial.transform import Rotation
from task_guard import ARM, HAND
from transfer import distance, vector
from vision import check

# Each tick is displacement of the hand in the robot's frame. There is no
# target table height, can position, paper geometry or camera calibration.
TICK = 0.005
ROTATION = Rotation.from_euler("z", 12, degrees=True).as_matrix()


def hand_point(data):
    wrist = data.body(WRIST)
    return wrist.xpos + wrist.xmat.reshape(3, 3) @ OFFSET


def loaded(q):
    # Conservative closure discrepancy on thumb and both opposing proximal
    # digits. This is only a veto. A jam could produce the same readings.
    return all(0.045 < (WRAP[i] - q[i]) * sign < 0.46 for i, sign in ((1, 1), (3, -1), (5, -1)))


def retained(q, thumb):
    # An object can slip while all three proximal joints are still short of WRAP.
    # Stop if the thumb closes substantially beyond its loaded starting angle.
    return loaded(q) and q[1] - thumb < 0.10


def delta(values):
    check(
        type(values) is list
        and len(values) == 3
        and all(type(x) is int and abs(x) <= 8 for x in values)
        and 0 < sum(x * x for x in values) <= 64,
        "Choose a nonzero nudge within eight ticks",
    )
    return np.asarray(values) * TICK


class Segment:
    """One rest-to-rest command consumed by the existing 50 Hz client."""

    def __init__(self, driver, base, dest, action, cap, thumb):
        self.start = bounded(base, 28)
        self.end = bounded(dest, 28)
        self.action = action
        self.profile = {"hand_effort_cap": cap}
        self.thumb = thumb
        self.ramp = 0.45
        for n, i, a, b in zip(driver.upper_names, driver.upper, self.start, self.end):
            check(driver.lo[i] <= b <= driver.hi[i], "Outside joint limits")
            finger = n in HAND
            active = HAND if action in ("grasp", "release") else ARM
            check(n in active or a == b, "Unexpected movement")
            check(abs(a - b) <= (1.5 if finger else 0.97), "Joint step too large")
            speed = 0.53 if finger else 0.265
            if n == ARM[3] and b < a:
                speed = 0.15
            self.ramp = max(self.ramp, 1.5 * abs(b - a) / speed)
        self.duration = self.ramp + (0.92 if action in ("grasp", "release") else 0.48)
        check(self.duration < 6.7, "Motion too large. Stop and review.")

    def sample(self, t):
        u = min(1.0, max(0.0, t / self.ramp))
        alpha = u * u * (3 - 2 * u)
        return (
            self.action,
            [a + (b - a) * alpha for a, b in zip(self.start, self.end)],
            t - self.ramp,
        )

    def monitor(self, driver, state, hold):
        q = vector(driver, state["q"], HAND)
        if self.thumb is not None and self.action != "release":
            check(retained(q, self.thumb), "Grip changed. Stop and inspect for slip.")
        if self.action == "grasp" and hold >= 0.70:
            check(loaded(q), "Uncertain finger contact. Operator recovery required.")
        if self.action == "release" and hold >= 0.8:
            check(max(map(abs, q)) < 0.13, "Hand did not reopen")


class Arm:
    def __init__(self, vendor, driver, state, cap):
        check(0 < cap <= 1.4, "Require a lab-approved finger effort limit")
        require_park(driver, state)
        self.cap = cap
        self.d = driver
        self.ik = Planner(vendor, driver, state, measured=False)
        self.reference = [float(state["action"][i]) for i in driver.upper]
        self.ready = self.closed = self.lifted = self.released = False
        self.travel = 0.0
        self.thumb = None

    def stable(self, state):
        d = self.d
        action = bounded(state["action"], 43)
        q = bounded(state["q"], 43)
        check(
            distance([action[i] for i in d.upper], self.reference) < 0.018,
            "Changed upper reference",
        )
        for n, i in zip(d.upper_names, d.upper):
            check(abs(action[i] - q[i]) < (0.48 if n in HAND else 0.15), "Position tracking error")
        check(
            max(map(abs, vector(d, bounded(state["tau_est"], 43), HAND))) < self.cap,
            "Finger effort limit",
        )
        if self.closed:
            check(retained(vector(d, q, HAND), self.thumb), "Possible slip. Check hand.")

    def plan(self, state, action, values):
        """Solve just the selected increment. No stage advances until receipt."""
        self.stable(state)
        d = self.d
        ik = self.ik
        ik.d = stance(ik.m, d.names, state)
        point = hand_point(ik.d)
        base = [float(state["action"][i]) for i in d.upper]
        dest = base.copy()
        goal = None
        check(action == "nudge" or values == [], "Unexpected displacement")
        if action in ("present", "nudge"):
            if action == "present":
                check(not self.ready, "Hand already presented")
                # Rotate the open hand into a side grasp, away from the body.
                goal = point + np.array([0.08, 0, 0.058])
            else:
                check(self.ready, "Present the open hand first")
                step = delta(values)
                if self.closed and not self.lifted:
                    check(
                        values[:2] == [0, 0] and values[2] > 0,
                        "First test the grip with a vertical lift",
                    )
                goal = point + step
                check(self.travel + np.linalg.norm(step) <= 0.92, "Episode travel budget exhausted")
            check(
                np.all(goal >= [0.18, -0.07, 0.755]) and np.all(goal <= [0.455, 0.375, 1.075]),
                "Outside arm workspace",
            )
            prior = np.array(vector(d, state["q"], ARM))
            solution, command = ik.inverse(goal, ROTATION, prior)
            # Robot-only joint and self-contact test. The unseen table and
            # objects are deliberately absent from the kinematic model.
            for u in np.linspace(0.0, 1.0, 15):
                ik.d.qpos[ik.q] = prior + u * (solution - prior)
                mj.mj_forward(ik.m, ik.d)
                check(ik.d.ncon == 0, "Robot self-contact predicted")
            for name, v in zip(ARM, command):
                dest[d.upper_names.index(name)] = float(v)
        else:
            check(action in ("grasp", "release") and self.ready, "Unexpected hand action")
            check(
                (action == "grasp" and not self.closed and not self.released)
                or (action == "release" and self.closed),
                "Unexpected hand state",
            )
            for name, v in zip(HAND, WRAP if action == "grasp" else np.zeros(7)):
                dest[d.upper_names.index(name)] = float(v)
        segment = Segment(d, base, dest, action, self.cap, self.thumb)
        segment.goal = goal
        segment.values = values
        return segment

    def accept(self, segment, state):
        if segment.action == "present":
            self.ready = True
        if segment.action == "grasp":
            self.closed = True
            self.thumb = vector(self.d, state["q"], HAND)[1]
            check(
                any(abs(x) > 0 for x in vector(self.d, state["tau_est"], HAND)),
                "Missing effort response",
            )
        if segment.action == "nudge":
            self.travel += float(np.linalg.norm(delta(segment.values)))
            self.lifted |= self.closed and segment.values[2] > 0
        if segment.action == "release":
            self.closed = False
            self.thumb = None
            self.released = True
        self.reference = segment.end
        self.stable(state)
        if segment.goal is not None:
            actual = hand_point(stance(self.ik.m, self.d.names, state))
            check(
                np.linalg.norm(actual - segment.goal) < 0.025, "Hand missed the requested increment"
            )
