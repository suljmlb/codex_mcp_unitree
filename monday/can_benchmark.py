"""Head RGB -> IK -> guarded stream -> G1 physics, isolated from robot and ROS.

The stored head photo, dimensions and joint feedback are planner inputs.
Only this test harness knows where the test can actually stands.
"""

import argparse
import contextlib
import io
import secrets
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from can_sim import NAMES, Arena
from can_validate import VENDOR, checked_motion, checked_placement, propose
from can_vision import layout
from results import save
from task_guard import PARK, REST_ARMS, ParkPath, Receiver
from tasks import stream
from vision import ROOT, check


class Rig:
    """Clocked, in-memory adapter from the real task client to the real receiver.

    Only local state and simulated feedback. No ROS node, SDK or hardware mode.
    """

    def __init__(self, arena, image, observer=None):
        self.__dict__.update(vars(arena.driver))
        self.arena = arena
        self.image = image
        self.observer = observer
        self.now = 10.0
        self.start = None
        self.receiver = Receiver(
            SimpleNamespace(
                joint_names=self.names,
                lower_joint_limits=self.lo,
                upper_joint_limits=self.hi,
                get_joint_group_indices=lambda _: self.upper,
            ),
            "sim",
            rehearsal=arena.rehearsal,
        )
        self.epoch = self.receiver.epoch
        self.env = SimpleNamespace(
            with_hands=self.with_hands,
            simulated_hand=arena.side if arena.rehearsal else None,
            get_joint_safety_status=lambda: True,
            safety_monitor=SimpleNamespace(startup_complete=True),
        )
        self.policy = SimpleNamespace(
            lower_body_policy=SimpleNamespace(
                cmd=np.zeros(3), use_policy_action=True, set_use_teleop_policy_cmd=lambda _: None
            ),
            upper_body_policy=SimpleNamespace(
                last_action=dict(target_upper_body_pose=arena.ctrl[15:])
            ),
        )
        self.history = []
        self.phase = ""
        self.pause = None
        self.min_lift = 1.0
        self.peak_lift = -1.0
        self.tilt = self.peak = self.palm = 0.0
        self.support = False
        self.digits = 3
        self.gaps = 0

    def check_graph(self, writing):
        check(writing and self.mode == "sim", "Wrong backend")

    def snapshot_task(self):
        g = self.receiver.info(self.policy, self.env, self.now)
        check(not g["fault"], g["fault"])
        return {"head": (self.now, (round(self.now * 1e9), self.image))}, self.arena.state(), g

    def send(self, packet):
        goal = self.receiver.step(packet, self.now, self.policy, self.env, self.arena.state())
        check(not self.receiver.fault, self.receiver.fault)
        if not goal:
            return
        check(not any(goal.get("navigate_cmd", [])), "Unexpected walking")
        if "target_upper_body_pose" not in goal:
            return
        self.arena.advance(goal["target_upper_body_pose"])
        feet, digits, other, support, pressure, palm = self.arena.contacts()
        self.palm = max(self.palm, palm)
        if self.phase == "support":
            self.peak = max(self.peak, float(pressure))
        check(len(feet) == 2 and not other, "Unexpected contact in task stream")
        if self.kind == "pick":
            self.measure(digits, support)
        if self.observer:
            self.observer(self.arena, self.now - self.start, self.phase)

    def measure(self, digits, support):
        bench = self.arena.bench
        can = self.arena.d.body("can")
        lift = float(can.xpos[2] - bench["z"] - bench["height"] / 2)
        self.peak_lift = max(self.peak_lift, lift)
        self.tilt = max(self.tilt, float(np.degrees(np.arccos(np.clip(can.xmat[8], -1.0, 1.0)))))
        if self.phase in ("lift", "carry", "lower", "support"):
            self.digits = min(self.digits, len(digits))
            self.gaps += int("thumb" not in digits or not digits.intersection({"index", "middle"}))
        if self.phase == "carry":
            self.min_lift = min(self.min_lift, lift)
        if self.phase == "support":
            check(support, "Cannot release in air")
            self.support = True

    def sleep(self, seconds):
        self.now += max(0.0, seconds)
        self.send(None)

    def stop(self, phase):
        self.phase = phase
        if phase == "support":
            if self.pause is None:
                self.pause = self.now
            if self.now - self.pause >= 1.5:
                return "release"

    def run(self, kind, path=None):
        self.kind = kind
        self.start = self.now
        self.history = []
        # The shared physical client prints an operator release prompt.
        # Here only the disconnected fixture supplies that signal.
        print("Simulation •", kind, flush=True)
        with contextlib.redirect_stdout(io.StringIO()):
            return stream(
                self,
                kind,
                secrets.token_hex(16),
                self.history,
                path=path,
                reference=path.profile["fixture"] if kind == "pick" else None,
                stop=self.stop,
                clock=lambda: self.now,
                sleep=self.sleep,
            )

    def result(self):
        check(
            self.receiver.done and not self.receiver.fault and self.support, "No supported transfer"
        )
        can = self.arena.d.body("can")
        for _i in range(155):
            self.arena.advance()
            _, digits, other, supported, _, _ = self.arena.contacts()
            check(not digits and supported and not other, "Object not free and stable")
            self.measure(digits, supported)
            if self.observer:
                self.observer(self.arena, self.now - self.start + (_i + 1) * 0.02, "settle")
        r = dict(
            peak_lift_m=self.peak_lift,
            min_carry_m=self.min_lift,
            max_can_tilt_deg=self.tilt,
            peak_support_n=self.peak,
            peak_palm_n=self.palm,
            min_digits=self.digits,
            contact_gaps=self.gaps,
            supported_release=self.support,
            clear_and_stable=True,
            final_xyz=can.xpos.tolist(),
            packets=len(self.history),
            max_yaw_deg=max(abs(x["yaw_change_deg"]) for x in self.history),
        )
        checked_placement(self.arena.bench, r)
        return r


def benchmark(
    vendor,
    points,
    photo=ROOT / "can-example.jpg",
    *,
    bench=None,
    truth=(0.34, 0.17),
    observer=None,
    camera=None,
):
    bench = bench or layout(367, -40, 760)
    for kind, base in (("park", REST_ARMS), ("unpark", PARK)):
        initial = [base.get(n, 0.0) for n in NAMES[15:]]
        arena = Arena(vendor, bench, truth, table=False, initial=initial)
        path = ParkPath(kind, NAMES[15:], initial)
        r, _, _ = arena.replay(path, loaded=False)
        checked_motion(r, 0.5)
        rig = Rig(Arena(vendor, bench, truth, table=False, initial=initial), None)
        rig.run("check")
        rig.run(kind, path)
        print("Fixed", kind, "passed")
    image = cv2.imread(str(photo))
    check(image is not None, "Missing simulated RGB photo")
    pick = Arena(vendor, bench, truth, **(camera or {}))
    driver = pick.driver
    profile = propose(vendor, driver, pick.state(), image, bench, 0.5, points)
    err = float(1000 * np.linalg.norm(np.subtract(profile["scene"]["pick"], truth)))
    print("Head estimate error", round(err, 2), "mm against held-out physics coordinates")
    check(err < 3, "Registration failed")
    for kind, arena in (("dry", Arena(vendor, bench, truth, empty=True)), ("pick", pick)):
        rig = Rig(arena, image, observer if kind == "pick" else None)
        rig.run("check")
        path = arena.path(profile)
        if kind == "dry":
            empty = rig.run(kind, path)
        else:
            path.grip(empty)
            rig.run(kind, path)
    result = rig.result()
    print(
        f"PASS IN SIMULATION • {result['peak_lift_m'] * 1000:.0f} mm lift • {result['green_margin_mm']:.0f} mm green margin • 3 s clear"
    )
    return dict(simulation_only=True, profile=profile, error_mm=err, stream=result)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vendor", type=Path, default=VENDOR)
    ap.add_argument("--points", nargs=4, type=int, default=[247, 559, 513, 595])
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    report = benchmark(args.vendor, [args.points[:2], args.points[2:]])
    if args.output:
        save(args.output, report)
