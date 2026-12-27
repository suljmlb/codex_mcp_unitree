"""Offline floating G1 with the pinned Balance and Walk ONNX networks. No ROS or SDK."""

import argparse
from pathlib import Path

from can_arm import feet
from can_benchmark import Rig
from can_sim import NAMES, Arena
from gait import ROUTES
from gait_run import run
from guard_check import real_interpolation
from task_guard import REST_ARMS
from timeout_check import fixture
from vision import check


class Walker(Rig):
    def __init__(self, vendor):
        neutral = [REST_ARMS.get(n, 0.0) for n in NAMES[15:]]
        super().__init__(Arena(vendor, {"z": 0}, None, table=False, initial=neutral), None)
        self.policy, _, self.timer = fixture(vendor, True)
        self.policy.upper_body_policy = real_interpolation(vendor, self.timer, neutral)
        self.policy.is_in_teleop_mode = False
        self.policy.lower_body_policy.set_use_teleop_policy_cmd(False)
        self.timer.monotonic = lambda: self.now
        self.last_time = self.now
        self.run("check")

    def send(self, cmd):
        # The real vendor methods select/interpolate the navigation command.
        # The standalone System 0 runner applies the ONNX action to physics.
        goal = self.receiver.step(cmd, self.now, self.policy, self.env, self.arena.state())
        if self.receiver.fault and cmd and cmd["g1_task"]["op"] == "abort":
            check(not any(self.policy.lower_body_policy.cmd), "Abort failed to clear command")
            return
        check(not self.receiver.fault, self.receiver.fault)
        if goal:
            goal["interpolation_garbage_collection_time"] = self.now - 0.04
            self.policy.set_goal(goal)
        self.policy.get_action(self.now)

    def sleep(self, seconds):
        self.now += max(0.0, seconds)
        while self.now - self.last_time >= 0.02 - 1e-8:
            self.last_time += 0.02
            self.arena.advance(navigation=self.policy.lower_body_policy.cmd)
        self.send(None)

    def snapshot_task(self):
        out = super().snapshot_task()
        origin = self.arena.origin
        self.xy = (feet(self.arena.d) - origin).mean(axis=0)[:2]
        return out


def simulate(vendor, case, trace):
    d = Walker(vendor)

    def capture():
        trace[-1]["actual_x"], trace[-1]["actual_y"] = map(float, d.xy)

    run(
        d,
        case,
        trace,
        capture,
        lambda r: None,
        vendor=vendor,
        clock=lambda: d.now,
        sleep=d.sleep,
    )
    check(not d.arena.gear.walking and not any(d.policy.lower_body_policy.cmd), "Did not stop")


def suite(vendor, root):
    import time

    from gait import DESCRIPTIONS
    from gait_report import finish, replay
    from results import save

    failures = []
    for name in ROUTES:
        folder = root / name
        folder.mkdir(parents=True, exist_ok=False)
        meta = dict(
            course=name, title=DESCRIPTIONS[name], mode="sim", started=time.time(), status="running"
        )
        save(folder / "trial.json", meta)
        trace = []
        status = "Completed"
        try:
            simulate(vendor, name, trace)
        except Exception as exc:
            status = "Aborted • " + str(exc)
            failures.append(name)
        finally:
            finish(folder, meta, trace, status)
            replay(folder)
    check(not failures, "Inspect aborted simulations: " + ", ".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor", type=Path, default=Path("/original"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    suite(args.vendor, args.output)
