"""Exercise the guarded receiver with hash-checked NVIDIA interpolation and policy logic."""

import argparse
import ast
import hashlib
import numbers
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import scipy.interpolate as si
from stage_guard import HASH, changes
from task_guard import ACTIVE, Receiver
from tasks import packet
from timeout_check import fixture
from transfer import Transfer, walk_reference
from vision import check


def real_interpolation(repo, clock, initial=None):
    key = "policy/interpolation_policy.py"
    data = (repo / "decoupled_wbc/control" / key).read_bytes()
    check(hashlib.sha256(data).hexdigest() == HASH[key], "Unrecognized interpolation source")
    code = ast.parse(data)
    code.body = [node for node in code.body if isinstance(node, ast.ClassDef)]
    env = dict(Policy=object, time_module=clock, np=np, si=si, numbers=numbers)
    exec(compile("from __future__ import annotations\n" + ast.unparse(code), key, "exec"), env)
    return env["InterpolationPolicy"](
        9.0,
        dict(
            navigate_cmd=np.zeros(3),
            target_upper_body_pose=np.zeros(28)
            if initial is None
            else np.array(initial, dtype=float),
            base_height_command=np.array([0.74]),
        ),
        1000.0,
    )


def run(repo, failure=None):
    changes(repo)
    whole, selected, clock = fixture(repo, True)
    whole.upper_body_policy = real_interpolation(repo, clock)
    model = whole.robot_model
    model.joint_names = ["leg"] * 15 + list(ACTIVE) + ["other"] * 14
    model.lower_joint_limits = [-2.0] * 43
    model.upper_joint_limits = [2.0] * 43
    env = SimpleNamespace(
        with_hands=True,
        get_joint_safety_status=lambda: True,
        safety_monitor=SimpleNamespace(startup_complete=True),
    )
    guard = Receiver(model, "sim")
    driver = SimpleNamespace(mode="sim", epoch=guard.epoch)
    obs = dict(q=np.zeros(43), dq=np.zeros(43), floating_base_pose=[0, 0, 0, 1, 0, 0, 0])

    def cycle(t, p):
        clock.monotonic = lambda: t
        goal = guard.step(p, t, whole, env, obs)
        if goal:
            goal["interpolation_garbage_collection_time"] = t - 0.04
            whole.set_goal(goal)
        whole.get_action(t)
        return guard.info(whole, env, t)

    cycle(10.0, packet(driver, "check", "a" * 32, 0, "begin", stamp=10.0))
    for i in range(1, 11):
        status = cycle(10.0 + i * 0.02, None)
    check(status["proof"] == "a" * 32, "Expiry verification failed")
    first_zero = None
    integrated = 0.0
    for idx in range(385):
        t = 11.0 + idx * 0.02
        v, duration = walk_reference("walk", idx * 0.02)
        p = packet(
            driver,
            "walk",
            "b" * 32,
            idx,
            "begin" if not idx else ("tick" if idx * 0.02 < duration else "end"),
            v,
            stamp=t,
        )
        if idx * 0.02 >= duration + 0.02:
            p = None
        if failure == "lost" and 100 <= idx < 125:
            p = None
        if failure == "reordered" and idx == 100:
            p["g1_task"]["seq"] = 99
        if failure == "stale" and idx == 100:
            p["g1_task"]["stamp"] -= 0.2
        status = cycle(t, p)
        if idx == 99:
            check(selected[-1] == "Walk" and status["applied"][0] > 0.09, "Walk was not selected")
        if failure and idx >= 100 and selected[-1] == "Balance" and first_zero is None:
            first_zero = round(t - (11.0 + 99 * 0.02), 3)
        if first_zero is not None:
            check(
                status["applied"] == [0, 0, 0] and selected[-1] == "Balance", "Resumed after fault"
            )
        integrated += 0.02 * status["applied"][0]
    if failure:
        check(status["fault"] and first_zero is not None and first_zero <= 0.141, "No latched stop")
        print(
            failure, "• zero navigation and Balance after", first_zero, "s, later packets ignored"
        )
    else:
        check(
            not status["fault"] and status["done"] == "b" * 32 and abs(integrated - 0.5) < 0.01,
            "Reference failure: " + str(status),
        )
        print("Normal command integral", round(integrated, 4), "m • ended at zero")
        from rehearse_tasks import demo_profile

        driver.session = "synthetic"
        driver.upper = list(range(15, 43))
        driver.upper_names = model.joint_names[15:]
        driver.names = model.joint_names
        driver.lo = model.lower_joint_limits
        driver.hi = model.upper_joint_limits
        path = Transfer(driver, demo_profile(driver), [0.0] * 28)
        peak = 0.0
        for idx in range(int(path.duration * 50) + 2):
            dt = idx * 0.02
            t = 20.0 + dt
            phase, target, hold = path.sample(dt)
            op = "begin" if not idx else ("end" if dt >= path.duration else "tick")
            status = cycle(t, packet(driver, "dry", "c" * 32, idx, op, upper=target, stamp=t))
            check(not status["fault"] and selected[-1] == "Balance", "Arm path fault")
            err = float(np.max(np.abs(whole.last_action["q"][15:] - target)))
            check(err < 0.105, "Arm reference lag in " + phase)
            peak = max(peak, err)
        check(status["done"] == "c" * 32, "Empty path incomplete")
        print(
            "Empty transfer through NVIDIA interpolation • peak target lag", round(peak, 4), "rad"
        )
    return first_zero


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    for failure in (None, "lost", "reordered", "stale"):
        run(args.checkout, failure)
    print("Isolated logic only. Inference and geometry are test doubles. No ROS, SDK or motor I/O.")
