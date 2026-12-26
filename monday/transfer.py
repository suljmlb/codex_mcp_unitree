"""Teach fixed left-hand poses from a commissioned WBC. Never publish while teaching."""

import math
import time
from statistics import median

from gear_ros import bounded
from results import save
from task_guard import ACTIVE, ARM, HAND
from task_vision import features
from vision import check

POSES = (
    (
        "home",
        "Home with the open left hand. Empty red Coca-Cola can in the left fixture, green A4 sheet on the right.",
    ),
    ("approach", "Open approach, clear of table and can."),
    ("reach", "Open hand around the supported can at the pickup position."),
    ("closed", "Supervised light grip around the supported can. No lift."),
    ("lift", "With the object removed by the lab and hand open, teach the lifted wrist pose."),
    ("carry", "Open hand above destination with clearance for the whole object."),
    ("lower", "Open hand at the supported release height over the green paper."),
    ("clear", "Open withdrawal pose, clear of the placed can."),
)


def vector(driver, values, names=ACTIVE):
    return [float(values[driver.names.index(k)]) for k in names]


def distance(a, b):
    check(len(a) == len(b) and len(a) > 0, "Incompatible joint data")
    return max(abs(x - y) for x, y in zip(a, b))


def stable(driver, read):
    rows = []
    for _ in range(16):
        data, s, g = read()
        check(max(map(abs, g["applied"])) < 0.001, "Stop navigation before teaching")
        check(max(map(abs, vector(driver, s["dq"]))) < 0.18, "Wait for the arm and hand to settle")
        action = vector(driver, bounded(s["action"], 43))
        measured = vector(driver, s["q"])
        check(distance(action[:7], measured[:7]) < 0.13, "Excessive arm tracking error")
        rows.append((action, measured, vector(driver, bounded(s["tau_est"], 43), HAND)))
        time.sleep(0.025)
    check(distance(rows[0][0], rows[-1][0]) < 0.025, "Hold one pose throughout capture")
    return dict(
        zip(
            ("goal", "measured", "effort"),
            [list(map(median, zip(*values))) for values in zip(*rows)],
        )
    ), data["head"][1][1]


def teach(driver, read, folder):
    print(
        "READ ONLY. The lab operator uses their existing approved pose controls. No demonstration lift needed."
    )
    print(
        "Use a fixed table fixture and an intact, empty, dry can and a lab-approved grip that will not dent it. Keep people clear under the lab's stop procedure."
    )
    profile = {"epoch": driver.epoch, "camera": driver.session, "poses": {}}
    for name, prompt in POSES:
        print(name.upper(), prompt)
        if input("Type save when stationary, or q to cancel > ").strip() != "save":
            raise RuntimeError("Teaching cancelled")
        row, img = stable(driver, read)
        if name == "home":
            profile["fixture"] = features(img, "pick")
        profile["poses"][name] = row
        check(driver.cv2.imwrite(str(folder / (name + ".jpg")), img), "Cannot save reference photo")
        save(folder / "teaching.json", profile)
    check(
        input(
            "Return to the same home pose and release the teaching publisher. Type home > "
        ).strip()
        == "home",
        "Teaching cancelled",
    )
    driver.check_graph(False)
    final, _ = stable(driver, read)
    check(
        distance(final["goal"], profile["poses"]["home"]["goal"]) < 0.025,
        "Return to the recorded start pose",
    )
    return profile


def sequence(profile):
    poses = profile["poses"]
    for name, _ in POSES:
        for key, n in (("goal", 14), ("measured", 14), ("effort", 7)):
            bounded(poses[name][key], n)
    hand = poses["home"]["goal"][7:]
    closed = poses["closed"]["goal"][7:]
    check(distance(hand, closed) > 0.09, "No distinct grasp target")
    check(
        distance(poses["reach"]["goal"][:7], poses["closed"]["goal"][:7]) < 0.025,
        "Arm moved when teaching grasp",
    )
    check(
        distance(poses["reach"]["goal"][:7], poses["lift"]["goal"][:7]) > 0.035
        and distance(poses["lift"]["goal"][:7], poses["carry"]["goal"][:7]) > 0.035
        and distance(poses["carry"]["goal"][:7], poses["lower"]["goal"][:7]) > 0.035,
        "Missing lift, carry or lowering motion",
    )
    for name, _ in POSES:
        if name != "closed":
            check(distance(poses[name]["goal"][7:], hand) < 0.06, "Use a consistent open hand")
    return [
        (phase, poses[pose]["goal"][:7] + (closed if grip else hand))
        for phase, pose, grip in [
            ("home", "home", False),
            ("approach", "approach", False),
            ("reach", "reach", False),
            ("close", "reach", True),
            ("lift", "lift", True),
            ("carry", "carry", True),
            ("lower", "lower", True),
            ("release", "lower", False),
            ("clear", "clear", False),
            ("return", "home", False),
        ]
    ]


class Transfer:
    def __init__(self, driver, profile, baseline):
        check(
            profile["epoch"] == driver.epoch and profile["camera"] == driver.session,
            "Calibration belongs to a different session",
        )
        self.profile = profile
        self.slices = []
        self.duration = 0.0
        self.index = [driver.upper_names.index(name) for name in ACTIVE]
        prior = bounded(baseline, 28)
        for phase, values in sequence(profile):
            dest = list(prior)
            for i, v in zip(self.index, values):
                dest[i] = v
            if phase == "home":
                check(distance(prior, dest) < 0.025, "Return to taught home before use")
            for i, v in zip(driver.upper, dest):
                check(driver.lo[i] <= v <= driver.hi[i], "Outside model limits: " + driver.names[i])
            # A smooth, zero-velocity start and end for every segment.
            seconds = max(
                [0.65]
                + [
                    1.5 * abs(prior[i] - dest[i]) / (0.32 if name in ARM else 0.60)
                    for name, i in zip(ACTIVE, self.index)
                ]
            )
            if profile.get("source") == "rgb-simulation":
                # Low elbow stiffness plus the 40 ms interpolation horizon
                # consumes most of the .105 rad following budget on lift.
                elbow = self.index[3]
                wrist = self.index[5]
                if dest[elbow] < prior[elbow]:
                    rate = 0.11 if phase in ("lift", "reach") else 0.18
                    seconds = max(seconds, 1.5 * (prior[elbow] - dest[elbow]) / rate)
                if dest[wrist] < prior[wrist]:
                    seconds = max(seconds, 1.5 * (prior[wrist] - dest[wrist]) / 0.235)
            hold = 1.0 if phase in ("close", "release", "lower") else 0.42
            self.slices.append((phase, self.duration, seconds, hold, prior, dest))
            self.duration += seconds + hold
            prior = dest
        check(self.duration < 44, "Path too long. Check the station geometry.")
        self.contact = None

    def sample(self, t):
        for phase, start, duration, hold, prior, dest in self.slices:
            if t < start + duration + hold:
                u = max(0.0, min((t - start) / duration, 1.0))
                blend = u * u * (3.0 - 2.0 * u)
                return (
                    phase,
                    [a + (b - a) * blend for a, b in zip(prior, dest)],
                    t - start - duration,
                )
        return "return", self.slices[-1][-1], 1.0

    def grip(self, empty):
        # Compare independent empty closure against the supported grasp on opposing fingers.
        loaded = self.profile["poses"]["closed"]["measured"][7:]
        probes = []
        simulated = self.profile.get("source") == "rgb-simulation"
        if simulated:
            reference = self.profile["validation"]["empty"]
            self.late_empty = bounded(empty["lower"], 7)
            empty = bounded(empty["close"], 7)
            check(
                distance(reference["closure_rad"], empty) < 0.04
                and distance(reference["lower_rad"], self.late_empty) < 0.04,
                "Empty hand differs from simulation. Do not lift.",
            )
            for i in (1, 3, 5):
                check(
                    abs(self.late_empty[i] - loaded[i]) >= 0.05
                    and (self.late_empty[i] - loaded[i]) * (empty[i] - loaded[i]) > 0,
                    "Cannot distinguish a loaded grip during lowering",
                )
        else:
            empty = bounded(empty, 7)
        for indices in ([1], [3], [5]) if simulated else (range(3), range(3, 7)):
            i = max(indices, key=lambda j: abs(loaded[j] - empty[j]))
            check(
                abs(loaded[i] - empty[i]) >= 0.05,
                "No separable loaded/empty grip on opposing fingers. Do not lift.",
            )
            probes.append(i)
        self.contact = (loaded, empty, probes)

    def loaded(self, measured, phase="close"):
        check(self.contact is not None, "Verify an empty closure first")
        loaded, empty, probes = self.contact
        if phase in ("lower", "support") and self.profile.get("source") == "rgb-simulation":
            empty = self.late_empty
        for i in probes:
            check(
                abs(measured[i] - loaded[i]) < 0.18
                and abs(measured[i] - loaded[i]) < abs(measured[i] - empty[i]),
                "Grip feedback lost or inconsistent. Apply lab recovery.",
            )


def walk_reference(kind, t):
    check(kind in ("short", "walk") and math.isfinite(t) and t >= 0, "Unknown walking reference")
    # Nominal integrals of the velocity reference, not odometry.
    travel = 0.10 if kind == "short" else 0.50
    ramp = 0.8
    end = travel / 0.10 + ramp
    u = t - 0.65
    return max(0.0, 0.10 * min(1.0, u / ramp, (end - u) / ramp)), end + 1.35
